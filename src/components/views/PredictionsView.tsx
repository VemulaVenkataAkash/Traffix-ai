'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { Info, RefreshCw, TrendingUp } from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch } from '@/lib/api';
import { useAuth } from '@/components/AuthProvider';
import { Card, CongestionBadge, ModeBadge } from '@/components/ui/Badges';

export default function PredictionsView() {
  const { hasPermission } = useAuth();
  const canRetrain = hasPermission('analytics');
  const [items, setItems] = useState<any[]>([]);
  const [disclaimer, setDisclaimer] = useState('');
  const [retrainingId, setRetrainingId] = useState<number | null>(null);
  const [msg, setMsg] = useState('');

  const loadPredictions = useCallback(async () => {
    try {
      const res = await apiFetch('/api/predictions');
      setItems(res.predictions || []);
      setDisclaimer(res.disclaimer || '');
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadPredictions();
  }, [loadPredictions]);

  const handleRetrain = async (intersectionId: number) => {
    setRetrainingId(intersectionId);
    setMsg('');
    try {
      const res = await apiFetch(`/api/predictions/retrain/${intersectionId}`, { method: 'POST' });
      if (res.status === 'ok') {
        setMsg(`Retrained ${res.model_name} for ${res.intersection_name} (MAE: ${res.metrics.mae}, R²: ${res.metrics.r2}).`);
      } else {
        setMsg(res.message || 'Insufficient historical samples.');
      }
      await loadPredictions();
    } catch (err: any) {
      setMsg(err.message);
    } finally {
      setRetrainingId(null);
    }
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-sky-500/25 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-700 dark:text-sky-300 flex items-start gap-2">
        <Info className="h-4 w-4 shrink-0 mt-0.5" />
        <span>
          {disclaimer ||
            'Forecasts are probabilistic estimates trained on stored historical observations using lag, IST time-of-day, day-of-week, vehicle mix, and weather features.'}
        </span>
      </div>

      {msg && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-600 dark:text-emerald-300">
          {msg}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        {items.map((item) => (
          <Card key={item.intersection_id} className="p-5 space-y-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <TrendingUp className="h-4 w-4 text-indigo-500" />
                  <h3 className="text-sm font-semibold">{item.intersection_name}</h3>
                </div>
                <p className="text-[11px] font-mono text-[var(--text-muted)] mt-0.5">
                  {item.model?.model_name || 'No model trained yet'} · {item.model?.training_samples || 0} samples
                </p>
              </div>
              <div className="flex items-center gap-2">
                <ModeBadge mode={item.data_mode} />
                {canRetrain && (
                  <button
                    onClick={() => handleRetrain(item.intersection_id)}
                    disabled={retrainingId === item.intersection_id}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] font-medium hover:bg-[var(--bg-surface-secondary)] disabled:opacity-50"
                  >
                    <RefreshCw className={`h-3 w-3 ${retrainingId === item.intersection_id ? 'animate-spin' : ''}`} />
                    Retrain
                  </button>
                )}
              </div>
            </div>

            {item.model && (
              <div className="grid grid-cols-3 gap-2 text-center text-xs">
                <div className="rounded-lg bg-[var(--bg-surface-secondary)] p-2">
                  <span className="text-[10px] text-[var(--text-muted)] uppercase">MAE</span>
                  <p className="font-mono font-semibold">{item.model.mae}</p>
                </div>
                <div className="rounded-lg bg-[var(--bg-surface-secondary)] p-2">
                  <span className="text-[10px] text-[var(--text-muted)] uppercase">RMSE</span>
                  <p className="font-mono font-semibold">{item.model.rmse}</p>
                </div>
                <div className="rounded-lg bg-[var(--bg-surface-secondary)] p-2">
                  <span className="text-[10px] text-[var(--text-muted)] uppercase">R² Score</span>
                  <p className="font-mono font-semibold">{item.model.r2}</p>
                </div>
              </div>
            )}

            {item.forecasts?.length > 0 ? (
              <>
                <div className="grid grid-cols-3 gap-2.5">
                  {item.forecasts.map((f: any) => (
                    <div
                      key={f.horizon_minutes}
                      className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] p-3 text-center"
                    >
                      <p className="text-[10px] font-semibold uppercase text-[var(--text-muted)]">
                        +{f.horizon_minutes} min
                      </p>
                      <p className="mt-1 text-lg font-bold tabular-nums">{f.predicted_volume} veh</p>
                      <p className="text-[10px] text-[var(--text-muted)] tabular-nums">
                        [{f.lower_bound} – {f.upper_bound}]
                      </p>
                      <div className="mt-1.5 flex justify-center">
                        <CongestionBadge level={f.predicted_congestion_level} />
                      </div>
                      <p className="mt-1 text-[10px] text-[var(--text-muted)]">
                        Conf {(f.confidence * 100).toFixed(0)}%
                      </p>
                    </div>
                  ))}
                </div>

                <div className="h-[150px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart
                      data={item.forecasts.map((f: any) => ({
                        horizon: `+${f.horizon_minutes}m`,
                        predicted: f.predicted_volume,
                        upper: f.upper_bound,
                        lower: f.lower_bound,
                      }))}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.16)" />
                      <XAxis dataKey="horizon" tick={{ fontSize: 11, fill: '#94a3b8' }} />
                      <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: 10,
                          fontSize: 12,
                          color: '#f8fafc',
                        }}
                      />
                      <Area type="monotone" dataKey="upper" name="Upper Bound" stroke="#818cf8" fill="#818cf8" fillOpacity={0.14} />
                      <Area type="monotone" dataKey="predicted" name="Forecast Volume" stroke="#0071e3" strokeWidth={2} fillOpacity={0} />
                      <Area type="monotone" dataKey="lower" name="Lower Bound" stroke="#94a3b8" fillOpacity={0} strokeDasharray="3 3" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </>
            ) : (
              <p className="text-xs text-[var(--text-muted)] py-6 text-center">
                No forecasts generated yet. Click Retrain once historical observations accumulate.
              </p>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}
