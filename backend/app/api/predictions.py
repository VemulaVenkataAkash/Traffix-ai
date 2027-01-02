"""AI-Based Traffic Forecasting REST API."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.deps import record_audit_log, require_permission
from app.db.session import get_db
from app.models.entities import Intersection, PredictionRecord, User
from app.services.prediction import generate_forecasts_for_intersection

router = APIRouter(prefix="/api/predictions", tags=["Predictions"])


@router.get("")
def get_latest_predictions(
    intersection_id: int | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission("view")),
):
    q = db.query(Intersection).filter(Intersection.is_active.is_(True))
    if intersection_id:
        q = q.filter(Intersection.id == intersection_id)
    intersections = q.order_by(Intersection.id.asc()).all()

    results = []
    for inter in intersections:
        # Grab latest prediction batch per horizon (15, 30, 60)
        forecasts = []
        model_info = None
        for horizon in (15, 30, 60):
            rec = (
                db.query(PredictionRecord)
                .filter(
                    PredictionRecord.intersection_id == inter.id,
                    PredictionRecord.horizon_minutes == horizon,
                )
                .order_by(PredictionRecord.generated_at.desc())
                .first()
            )
            if rec:
                model_info = {
                    "model_name": rec.model_name,
                    "mae": rec.model_mae,
                    "rmse": rec.model_rmse,
                    "r2": rec.model_r2,
                    "training_samples": rec.training_samples,
                    "generated_at": rec.generated_at.isoformat(),
                }
                forecasts.append(
                    {
                        "horizon_minutes": rec.horizon_minutes,
                        "target_timestamp": rec.target_timestamp.isoformat(),
                        "predicted_volume": rec.predicted_volume,
                        "lower_bound": rec.lower_bound,
                        "upper_bound": rec.upper_bound,
                        "predicted_congestion_score": rec.predicted_congestion_score,
                        "predicted_congestion_level": rec.predicted_congestion_level,
                        "confidence": rec.confidence,
                    }
                )
        results.append(
            {
                "intersection_id": inter.id,
                "intersection_code": inter.code,
                "intersection_name": inter.name,
                "data_mode": inter.data_mode,
                "model": model_info,
                "forecasts": forecasts,
            }
        )

    return {
        "predictions": results,
        "disclaimer": (
            "Predictions are probabilistic estimates generated from stored historical observations "
            "and do not represent guaranteed future traffic conditions."
        ),
    }


@router.post("/retrain/{intersection_id}")
def retrain_forecast_model(
    intersection_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("analytics")),
):
    res = generate_forecasts_for_intersection(db, intersection_id, persist=True)
    if "error" in res:
        raise HTTPException(status_code=404, detail=res["error"])
    record_audit_log(
        db,
        action="forecast_model_retrained",
        user=user,
        resource_type="intersection",
        resource_id=str(intersection_id),
        ip_address=request.client.host if request.client else "",
        details={"status": res.get("status"), "model_name": res.get("model_name"), "metrics": res.get("metrics")},
    )
    db.commit()
    return res
