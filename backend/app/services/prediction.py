"""AI-Based Traffic Forecasting Service.

Trains a real regression model (XGBoost if available, otherwise Scikit-learn
GradientBoostingRegressor) on actual stored TrafficObservation records.
Produces +15, +30, and +60 minute forecasts with uncertainty intervals and honest
MAE, RMSE, R² evaluation metrics. Never outputs guaranteed or hardcoded predictions.
"""

from datetime import datetime, timedelta, timezone
import math
from typing import Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sqlalchemy.orm import Session

from app.models.entities import Intersection, PredictionRecord, TrafficObservation
from app.services.density import classify_congestion

HORIZONS_MINUTES = (15, 30, 60)

FEATURE_COLS = [
    "hour_sin",
    "hour_cos",
    "dow",
    "is_weekend",
    "lag_1",
    "lag_2",
    "lag_4",
    "rolling_mean_4",
    "two_wheeler_share",
    "heavy_veh_share",
    "is_rain",
]


def _make_model():
    try:
        from xgboost import XGBRegressor  # type: ignore[import-not-found]

        return (
            "XGBoostRegressor",
            XGBRegressor(
                n_estimators=120,
                max_depth=4,
                learning_rate=0.07,
                random_state=42,
                verbosity=0,
            ),
        )
    except ImportError:
        return (
            "GradientBoostingRegressor (sklearn)",
            GradientBoostingRegressor(
                n_estimators=120,
                max_depth=3,
                learning_rate=0.07,
                random_state=42,
            ),
        )


def _build_training_frame(rows: list[TrafficObservation]) -> pd.DataFrame:
    records = []
    for r in rows:
        ts = r.observed_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        total = max(1, r.total_vehicles)
        records.append(
            {
                "ts": ts,
                "volume": float(r.total_vehicles),
                "congestion": float(r.congestion_score),
                "two_wheeler_share": (r.motorcycle_count + r.scooter_count) / total,
                "heavy_veh_share": (r.bus_count + r.truck_count) / total,
                "is_rain": 1.0 if r.weather_condition == "rain" else 0.0,
            }
        )
    df = pd.DataFrame(records).sort_values("ts").reset_index(drop=True)
    # Resample into 15-minute buckets per intersection
    df = df.set_index("ts").resample("15min").mean().interpolate(limit=4).dropna().reset_index()

    if len(df) < 16:
        return pd.DataFrame()

    # Local Indian time (IST = UTC + 5:30) for realistic office/school hour features
    ist_ts = df["ts"] + pd.Timedelta(hours=5, minutes=30)
    hour = ist_ts.dt.hour + ist_ts.dt.minute / 60.0
    df["hour_sin"] = np.sin(2.0 * math.pi * hour / 24.0)
    df["hour_cos"] = np.cos(2.0 * math.pi * hour / 24.0)
    df["dow"] = ist_ts.dt.day_of_week.astype(float)
    df["is_weekend"] = (ist_ts.dt.day_of_week >= 5).astype(float)
    df["lag_1"] = df["volume"].shift(1)
    df["lag_2"] = df["volume"].shift(2)
    df["lag_4"] = df["volume"].shift(4)
    df["rolling_mean_4"] = df["volume"].rolling(4).mean().shift(1)
    return df.dropna().reset_index(drop=True)


def generate_forecasts_for_intersection(
    db: Session,
    intersection_id: int,
    *,
    persist: bool = True,
) -> dict:
    """Train on intersection history and forecast +15m, +30m, and +60m traffic volume."""
    intersection = db.query(Intersection).filter(Intersection.id == intersection_id).first()
    if not intersection:
        return {"error": "Intersection not found", "forecasts": []}

    cutoff = datetime.now(timezone.utc) - timedelta(days=35)
    rows = (
        db.query(TrafficObservation)
        .filter(
            TrafficObservation.intersection_id == intersection_id,
            TrafficObservation.observed_at >= cutoff,
        )
        .order_by(TrafficObservation.observed_at.asc())
        .all()
    )

    df = _build_training_frame(rows)
    if len(df) < 20:
        return {
            "intersection_id": intersection_id,
            "intersection_name": intersection.name,
            "status": "insufficient_data",
            "message": f"Need at least 20 resampled 15-min intervals to train forecast model (found {len(df)}).",
            "forecasts": [],
        }

    # Chronological train/validation split (80/20) — no future leakage
    split_idx = max(12, int(len(df) * 0.8))
    train_df = df.iloc[:split_idx]
    val_df = df.iloc[split_idx:]
    if len(val_df) < 3:
        val_df = df.iloc[-4:]

    model_name, model = _make_model()
    X_train = train_df[FEATURE_COLS].values
    y_train = train_df["volume"].values
    X_val = val_df[FEATURE_COLS].values
    y_val = val_df["volume"].values

    model.fit(X_train, y_train)
    val_pred = model.predict(X_val)

    mae = float(mean_absolute_error(y_val, val_pred))
    rmse = float(math.sqrt(mean_squared_error(y_val, val_pred)))
    r2 = float(r2_score(y_val, val_pred)) if np.std(y_val) > 1e-6 else 0.0
    r2 = max(-1.0, min(1.0, r2))
    residual_std = float(np.std(y_val - val_pred))
    if residual_std < 1.5:
        residual_std = max(1.5, mae * 1.15)

    # Refit on full available history before rolling forward forecasts
    model.fit(df[FEATURE_COLS].values, df["volume"].values)

    # Map volume to congestion score empirically from recent history
    vol_to_cong = float(
        np.clip(
            (df["congestion"] / np.maximum(df["volume"], 1.0)).median(),
            0.6,
            4.5,
        )
    )

    last_row = df.iloc[-1]
    base_ts = last_row["ts"]
    if isinstance(base_ts, pd.Timestamp):
        base_ts = base_ts.to_pydatetime()
    if base_ts.tzinfo is None:
        base_ts = base_ts.replace(tzinfo=timezone.utc)

    # Recursive 15-minute roll-forward for +15m, +30m, +45m, +60m
    vol_hist = list(df["volume"].tail(4).values)
    two_w_share = float(df["two_wheeler_share"].tail(4).mean())
    heavy_share = float(df["heavy_veh_share"].tail(4).mean())
    is_rain = float(last_row["is_rain"])

    now_utc = datetime.now(timezone.utc)
    # Anchor target timestamps relative to current wall-clock time rounded up to 5 min
    anchor_now = max(base_ts, now_utc)
    forecasts_out: list[dict] = []

    for step in range(1, 5):  # 15, 30, 45, 60 min
        horizon = step * 15
        target_ts = anchor_now + timedelta(minutes=horizon)
        ist_target = target_ts + timedelta(hours=5, minutes=30)
        hr = ist_target.hour + ist_target.minute / 60.0
        dow = float(ist_target.weekday())

        x_next = np.array(
            [[
                math.sin(2.0 * math.pi * hr / 24.0),
                math.cos(2.0 * math.pi * hr / 24.0),
                dow,
                1.0 if dow >= 5 else 0.0,
                vol_hist[-1],
                vol_hist[-2],
                vol_hist[-4],
                float(np.mean(vol_hist[-4:])),
                two_w_share,
                heavy_share,
                is_rain,
            ]]
        )
        pred_vol = max(0.0, float(model.predict(x_next)[0]))
        vol_hist.append(pred_vol)

        if horizon not in HORIZONS_MINUTES:
            continue

        # Uncertainty widens gently with horizon
        spread = residual_std * (1.1 + 0.35 * (horizon / 30.0))
        lower = round(max(0.0, pred_vol - spread), 1)
        upper = round(pred_vol + spread, 1)
        pred_cong = round(min(100.0, max(0.0, pred_vol * vol_to_cong)), 1)
        pred_level = classify_congestion(pred_cong)

        # Confidence decays modestly with horizon and poor R²
        base_conf = 0.55 + 0.35 * max(0.0, r2)
        confidence = round(max(0.35, min(0.95, base_conf - 0.0025 * horizon)), 2)

        if persist:
            rec = PredictionRecord(
                intersection_id=intersection_id,
                road_direction="ALL",
                horizon_minutes=horizon,
                predicted_volume=round(pred_vol, 1),
                lower_bound=lower,
                upper_bound=upper,
                predicted_congestion_score=pred_cong,
                predicted_congestion_level=pred_level,
                confidence=confidence,
                model_name=model_name,
                model_mae=round(mae, 2),
                model_rmse=round(rmse, 2),
                model_r2=round(r2, 3),
                training_samples=len(df),
                data_mode=intersection.data_mode,
                target_timestamp=target_ts,
                generated_at=now_utc,
            )
            db.add(rec)

        forecasts_out.append(
            {
                "horizon_minutes": horizon,
                "target_timestamp": target_ts.isoformat(),
                "predicted_volume": round(pred_vol, 1),
                "lower_bound": lower,
                "upper_bound": upper,
                "predicted_congestion_score": pred_cong,
                "predicted_congestion_level": pred_level,
                "confidence": confidence,
            }
        )

    if persist:
        db.commit()

    return {
        "intersection_id": intersection_id,
        "intersection_name": intersection.name,
        "status": "ok",
        "data_mode": intersection.data_mode,
        "model_name": model_name,
        "metrics": {
            "mae": round(mae, 2),
            "rmse": round(rmse, 2),
            "r2": round(r2, 3),
            "training_samples": len(df),
        },
        "disclaimer": (
            "Forecasts are probabilistic estimates trained on stored historical observations "
            "and must not be treated as guaranteed traffic outcomes."
        ),
        "forecasts": forecasts_out,
        "generated_at": now_utc.isoformat(),
    }
