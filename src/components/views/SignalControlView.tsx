'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertOctagon,
  BarChart3,
  CheckCircle2,
  Play,
  ShieldAlert,
  ShieldCheck,
  Siren,
  Zap,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch } from '@/lib/api';
import { useAuth } from '@/components/AuthProvider';
import type { IntersectionItem } from '@/lib/types';
import { Card, ModeBadge, SignalDot } from '@/components/ui/Badges';

export default function SignalControlView({
  intersections,
  selectedIntersectionId,
  onSelectIntersection,
  onRefreshGlobal,
}: {
  intersections: IntersectionItem[];
  selectedIntersectionId: number | null;
  onSelectIntersection: (id: number) => void;
  onRefreshGlobal: () => void;
}) {
  const { hasPermission } = useAuth();
  const canControl = hasPermission('signal_control');
  const activeId = selectedIntersectionId || intersections[0]?.id || null;

  const [detail, setDetail] = useState<any>(null);
  const [logs, setLogs] = useState<any[]>([]);
  const [benchmark, setBenchmark] = useState<any>(null);
  const [benchScenario, setBenchScenario] = useState('indian_asymmetric_peak');
  const [benchLoading, setBenchLoading] = useState(false);

  const [overridePhase, setOverridePhase] = useState('N_GREEN');
  const [overrideGreen, setOverrideGreen] = useState(30);
  const [overrideReason, setOverrideReason] = useState('Peak corridor relief');
  const [statusMsg, setStatusMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const loadData = useCallback(async () => {
    if (!activeId) return;
    try {
      const [sigRes, logRes] = await Promise.all([
        apiFetch(`/api/signals/intersection/${activeId}`),
        apiFetch(`/api/signals/logs?intersection_id=${activeId}&limit=20`),
      ]);
      setDetail(sigRes);
      setLogs(logRes.logs || []);
    } catch {
      // handled silently on poll
    }
  }, [activeId]);

  useEffect(() => {
    loadData();
    const id = setInterval(loadData, 3000);
    return () => clearInterval(id);
  }, [loadData]);

  const handleOverride = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeId) return;
    setStatusMsg(null);
    try {
      const res = await apiFetch(`/api/signals/intersection/${activeId}/override`, {
        method: 'POST',
        body: JSON.stringify({
          phase_code: overridePhase,
          green_sec: Number(overrideGreen),
          reason: overrideReason,
        }),
      });
      const warn = res.warnings?.length ? ` (${res.warnings.join(' ')})` : '';
      setStatusMsg({
        type: 'ok',
        text: `[${res.action_classification.toUpperCase()}] ${res.ack.message}${warn}`,
      });
      loadData();
      onRefreshGlobal();
    } catch (err: any) {
      setStatusMsg({ type: 'err', text: err.message });
    }
  };

  const handleModeSwitch = async (mode: 'adaptive' | 'fixed_fallback') => {
    if (!activeId) return;
    setStatusMsg(null);
    try {
      await apiFetch(`/api/signals/intersection/${activeId}/mode`, {
        method: 'POST',
        body: JSON.stringify({
          control_mode: mode,
          reason: mode === 'fixed_fallback' ? 'Operator requested safe fixed-time fallback.' : 'Restoring adaptive optimization.',
        }),
      });
      setStatusMsg({ type: 'ok', text: `Controller switched to ${mode.replace('_', ' ').toUpperCase()}.` });
      loadData();
    } catch (err: any) {
      setStatusMsg({ type: 'err', text: err.message });
    }
  };

  const handleEmergency = async (dir: string) => {
    if (!activeId) return;
    try {
      await apiFetch(`/api/signals/intersection/${activeId}/emergency`, {
        method: 'POST',
        body: JSON.stringify({ road_direction: dir, reason: `Priority preemption flagged for ${dir} approach.` }),
      });
      setStatusMsg({ type: 'ok', text: `Emergency vehicle priority flagged for ${dir} approach (next safe transition).` });
      loadData();
    } catch (err: any) {
      setStatusMsg({ type: 'err', text: err.message });
    }
  };

  const handleFaultTest = async () => {
    if (!activeId) return;
    try {
      const res = await apiFetch(`/api/signals/intersection/${activeId}/simulate-fault`, { method: 'POST' });
      setStatusMsg({ type: 'err', text: `${res.message} — Reverted automatically to safe fixed-time fallback.` });
      loadData();
      onRefreshGlobal();
    } catch (err: any) {
      setStatusMsg({ type: 'err', text: err.message });
    }
  };

  const runSimBenchmark = async () => {
    setBenchLoading(true);
    try {
      const res = await apiFetch(`/api/signals/benchmark?scenario=${benchScenario}&duration_sec=1200&seed=42`);
      setBenchmark(res);
    } catch (err: any) {
      setStatusMsg({ type: 'err', text: err.message });
    } finally {
      setBenchLoading(false);
    }
  };

  const ctrl = detail?.controller;
  const opt = detail?.optimization;

  const getDirColor = (dir: string) => {
    if (!ctrl) return 'RED';
    if (ctrl.active_road_direction === dir) return ctrl.signal_color;
    return 'RED';
  };

  return (
    <div className="space-y-5">
      {/* Intersection selector */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {intersections.map((inter) => (
            <button
              key={inter.id}
              onClick={() => onSelectIntersection(inter.id)}
              className={`rounded-xl px-3.5 py-2 text-xs font-medium transition-colors ${
                activeId === inter.id
                  ? 'bg-accent text-white'
                  : 'border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)]'
              }`}
            >
              {inter.name}
            </button>
          ))}
        </div>
        <ModeBadge mode={ctrl?.protocol === 'simulated' ? 'simulated' : 'live'} />
      </div>

      {/* Safety Banner */}
      <div className="rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
        <ShieldCheck className="h-4 w-4 shrink-0" />
        <span>
          <strong>Safety Supervisor Active:</strong> Conflict matrix, min/max green, pedestrian clearance, and mandatory
          4s Yellow + 2s All-Red intergreen transitions enforced on every command. Physical hardware output is{' '}
          <strong>{ctrl?.global_physical_gate ? 'ENABLED' : 'LOCKED (simulation only)'}</strong>.
        </span>
      </div>

      {statusMsg && (
        <div
          className={`rounded-xl border px-4 py-2.5 text-xs ${
            statusMsg.type === 'ok'
              ? 'border-sky-500/30 bg-sky-500/10 text-sky-600 dark:text-sky-300'
              : 'border-red-500/30 bg-red-500/10 text-red-600 dark:text-red-300'
          }`}
        >
          {statusMsg.text}
        </div>
      )}

      {/* 4-Way Visual Intersection + Demand Breakdown + Manual Control */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        {/* Visual 4-Way Signal State */}
        <Card className="p-5 flex flex-col items-center justify-between">
          <div className="w-full flex items-center justify-between mb-2">
            <div>
              <h3 className="text-sm font-semibold">Live 4-Way Phase View</h3>
              <p className="text-[11px] font-mono text-[var(--text-muted)]">
                {ctrl?.controller_code ?? '—'} · {ctrl?.comm_status ?? '—'}
              </p>
            </div>
            <span className="rounded-md bg-[var(--bg-surface-secondary)] border border-[var(--border-subtle)] px-2 py-0.5 text-[10px] font-semibold uppercase">
              {ctrl?.control_mode?.replace('_', ' ') ?? '—'}
            </span>
          </div>

          <div className="relative h-60 w-60 rounded-2xl bg-[var(--bg-surface-secondary)] border border-[var(--border-subtle)] my-2 flex items-center justify-center overflow-hidden">
            {/* Cross roads */}
            <div className="absolute inset-y-0 w-16 bg-slate-700/30 dark:bg-slate-800/80" />
            <div className="absolute inset-x-0 h-16 bg-slate-700/30 dark:bg-slate-800/80" />
            {/* Center countdown box */}
            <div className="relative z-10 h-20 w-20 rounded-xl bg-[var(--bg-surface)] border border-[var(--border-strong)] flex flex-col items-center justify-center shadow-sm">
              <span className="text-[10px] text-[var(--text-muted)] font-semibold uppercase">
                {ctrl?.active_road_direction ?? '-'} {ctrl?.signal_color ?? ''}
              </span>
              <span className="text-2xl font-bold font-mono tabular-nums text-[var(--text-primary)]">
                {ctrl?.remaining_sec ?? 0}s
              </span>
              <span className="text-[9px] text-[var(--text-muted)]">
                of {ctrl?.allocated_green_sec ?? 0}s
              </span>
            </div>

            {/* Direction signal pills */}
            {[
              { dir: 'N', cls: 'top-3 left-1/2 -translate-x-1/2' },
              { dir: 'S', cls: 'bottom-3 left-1/2 -translate-x-1/2' },
              { dir: 'E', cls: 'right-3 top-1/2 -translate-y-1/2' },
              { dir: 'W', cls: 'left-3 top-1/2 -translate-y-1/2' },
            ].map(({ dir, cls }) => (
              <div
                key={dir}
                className={`absolute ${cls} flex items-center gap-1.5 rounded-full bg-[var(--bg-surface)] border border-[var(--border-subtle)] px-2.5 py-1 shadow-sm text-[11px] font-mono font-semibold`}
              >
                <SignalDot color={getDirColor(dir)} />
                {dir}
              </div>
            ))}
          </div>

          <div className="w-full grid grid-cols-2 gap-2 text-xs mt-2">
            <div className="rounded-lg bg-[var(--bg-surface-secondary)] p-2.5">
              <p className="text-[10px] text-[var(--text-muted)] uppercase">Next Scheduled</p>
              <p className="font-mono font-semibold mt-0.5">{ctrl?.next_phase_code ?? '—'}</p>
            </div>
            <div className="rounded-lg bg-[var(--bg-surface-secondary)] p-2.5">
              <p className="text-[10px] text-[var(--text-muted)] uppercase">Recommended</p>
              <p className="font-mono font-semibold mt-0.5">
                {opt ? `${opt.selected_road_direction} · ${opt.recommended_green_sec}s` : '—'}
              </p>
            </div>
          </div>
        </Card>

        {/* Optimizer Demand Breakdown */}
        <Card className="p-5 flex flex-col gap-3">
          <div>
            <h3 className="text-sm font-semibold flex items-center gap-1.5">
              <Zap className="h-4 w-4 text-amber-500" />
              Adaptive Demand Scoring
            </h3>
            <p className="text-xs text-[var(--text-muted)]">
              Combines PCU load, queue depth, arrival rate, waiting fairness & pedestrians
            </p>
          </div>
          <div className="space-y-2.5 flex-1">
            {(opt?.recommendations || []).map((r: any) => (
              <div
                key={r.phase_code}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] p-3"
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold flex items-center gap-1.5">
                    <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-mono text-sky-500">
                      #{r.priority_rank}
                    </span>
                    {r.phase_code}
                    {r.emergency_override && (
                      <span className="rounded bg-red-500/20 px-1.5 py-0.5 text-[10px] text-red-500 font-semibold">
                        EMERGENCY
                      </span>
                    )}
                  </span>
                  <span className="font-mono font-semibold tabular-nums">
                    {r.recommended_green_sec}s · score {r.demand_score}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-[var(--text-secondary)]">{r.reason}</p>
                <div className="mt-2 h-1.5 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-sky-500 transition-all"
                    style={{ width: `${Math.min(100, r.demand_score)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
          {opt?.rationale && (
            <p className="text-[11px] text-[var(--text-muted)] border-t border-[var(--border-subtle)] pt-2">
              {opt.rationale}
            </p>
          )}
        </Card>

        {/* Manual Override & Safety Controls */}
        <Card className="p-5 space-y-4">
          <div>
            <h3 className="text-sm font-semibold">Operator Control Panel</h3>
            <p className="text-xs text-[var(--text-muted)]">
              All manual commands pass through safety validation & immutable audit logging
            </p>
          </div>

          {canControl ? (
            <>
              <form onSubmit={handleOverride} className="space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-2.5">
                  <label className="block">
                    <span className="text-[var(--text-muted)]">Target Phase</span>
                    <select
                      value={overridePhase}
                      onChange={(e) => setOverridePhase(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-2.5 py-2"
                    >
                      {(detail?.phases || []).map((p: any) => (
                        <option key={p.phase_code} value={p.phase_code}>
                          {p.phase_code}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block">
                    <span className="text-[var(--text-muted)]">Green (sec)</span>
                    <input
                      type="number"
                      min={5}
                      max={180}
                      value={overrideGreen}
                      onChange={(e) => setOverrideGreen(Number(e.target.value))}
                      className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-2.5 py-2"
                    />
                  </label>
                </div>
                <label className="block">
                  <span className="text-[var(--text-muted)]">Audit Reason</span>
                  <input
                    required
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-2.5 py-2"
                  />
                </label>
                <button
                  type="submit"
                  className="w-full rounded-xl bg-accent py-2 font-semibold text-white hover:bg-accent-hover transition-colors"
                >
                  Send Supervised Override (Simulated)
                </button>
              </form>

              <div className="border-t border-[var(--border-subtle)] pt-3 space-y-2">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Emergency Preemption Priority
                </p>
                <div className="grid grid-cols-4 gap-2">
                  {['N', 'S', 'E', 'W'].map((d) => (
                    <button
                      key={d}
                      onClick={() => handleEmergency(d)}
                      className="inline-flex items-center justify-center gap-1 rounded-lg border border-red-500/30 bg-red-500/10 py-1.5 text-xs font-semibold text-red-500 hover:bg-red-500/20"
                    >
                      <Siren className="h-3 w-3" /> {d}
                    </button>
                  ))}
                </div>
              </div>

              <div className="border-t border-[var(--border-subtle)] pt-3 grid grid-cols-2 gap-2">
                <button
                  onClick={() =>
                    handleModeSwitch(ctrl?.control_mode === 'fixed_fallback' ? 'adaptive' : 'fixed_fallback')
                  }
                  className="rounded-lg border border-[var(--border-subtle)] py-1.5 text-[11px] font-medium hover:bg-[var(--bg-surface-secondary)]"
                >
                  {ctrl?.control_mode === 'fixed_fallback' ? 'Restore Adaptive' : 'Fixed Fallback'}
                </button>
                <button
                  onClick={handleFaultTest}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-amber-500/30 bg-amber-500/10 py-1.5 text-[11px] font-medium text-amber-600 dark:text-amber-400 hover:bg-amber-500/20"
                >
                  <AlertOctagon className="h-3 w-3" /> Test Fault Fallback
                </button>
              </div>
            </>
          ) : (
            <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] p-4 text-xs text-[var(--text-muted)] flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 shrink-0" />
              Read-only role. Operator or Super Admin permissions required for signal commands.
            </div>
          )}
        </Card>
      </div>

      {/* Adaptive vs Fixed-Time Baseline Simulation Benchmark */}
      <Card className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="text-sm font-semibold flex items-center gap-1.5">
              <BarChart3 className="h-4 w-4 text-sky-500" />
              Adaptive vs Fixed-Time Baseline Simulation Benchmark
            </h3>
            <p className="text-xs text-[var(--text-muted)]">
              Measured results on identical 20-minute arrival streams (compare before SUMO field validation)
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={benchScenario}
              onChange={(e) => setBenchScenario(e.target.value)}
              className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-1.5 text-xs"
            >
              <option value="indian_asymmetric_peak">Indian Asymmetric Peak</option>
              <option value="school_surge">School Corridor Surge</option>
              <option value="balanced_offpeak">Balanced Off-Peak</option>
            </select>
            <button
              onClick={runSimBenchmark}
              disabled={benchLoading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--text-primary)] px-3 py-1.5 text-xs font-semibold text-[var(--bg-surface)] disabled:opacity-50"
            >
              <Play className="h-3 w-3" />
              {benchLoading ? 'Simulating…' : 'Run Benchmark'}
            </button>
          </div>
        </div>

        {benchmark ? (
          <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
            <div className="h-[220px] xl:col-span-2">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={[
                    {
                      metric: 'Avg Wait (s)',
                      Fixed: benchmark.fixed_time.avg_wait_time_sec,
                      Adaptive: benchmark.adaptive.avg_wait_time_sec,
                    },
                    {
                      metric: 'Avg Travel (s)',
                      Fixed: benchmark.fixed_time.avg_travel_time_sec,
                      Adaptive: benchmark.adaptive.avg_travel_time_sec,
                    },
                    {
                      metric: 'Avg Queue (veh)',
                      Fixed: benchmark.fixed_time.avg_queue_length_veh,
                      Adaptive: benchmark.adaptive.avg_queue_length_veh,
                    },
                    {
                      metric: 'Congestion (%)',
                      Fixed: benchmark.fixed_time.congestion_duration_pct,
                      Adaptive: benchmark.adaptive.congestion_duration_pct,
                    },
                  ]}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.16)" />
                  <XAxis dataKey="metric" tick={{ fontSize: 11, fill: '#94a3b8' }} />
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
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="Fixed" fill="#64748b" radius={[6, 6, 0, 0]} />
                  <Bar dataKey="Adaptive" fill="#10b981" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="grid grid-cols-2 gap-2.5 text-xs">
              {[
                ['Wait Reduction', `${benchmark.improvements.wait_time_reduction_pct}%`],
                ['Queue Reduction', `${benchmark.improvements.queue_length_reduction_pct}%`],
                ['Throughput Δ', `${benchmark.improvements.throughput_change_pct}%`],
                ['Congestion Δ', `-${benchmark.improvements.congestion_reduction_pct}%`],
                ['Fixed Served', benchmark.fixed_time.total_throughput],
                ['Adaptive Served', benchmark.adaptive.total_throughput],
              ].map(([k, v]) => (
                <div key={String(k)} className="rounded-xl bg-[var(--bg-surface-secondary)] p-3 border border-[var(--border-subtle)]">
                  <p className="text-[10px] uppercase text-[var(--text-muted)]">{k}</p>
                  <p className="text-lg font-semibold font-mono tabular-nums mt-0.5 text-[var(--text-primary)]">{v}</p>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <p className="text-xs text-[var(--text-muted)] py-6 text-center">
            Click <strong>Run Benchmark</strong> to measure wait time, queue length, throughput, and congestion duration
            under identical arrival streams.
          </p>
        )}
      </Card>

      {/* Immutable Command Audit Log */}
      <Card className="p-5 overflow-hidden">
        <h3 className="text-sm font-semibold mb-3">Signal Command & Safety Verification Log</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                <th className="py-2 pr-3">Time</th>
                <th className="py-2 pr-3">Actor</th>
                <th className="py-2 pr-3">Command</th>
                <th className="py-2 pr-3">Requested</th>
                <th className="py-2 pr-3">Mode</th>
                <th className="py-2 pr-3">ACK</th>
                <th className="py-2">Safety Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {logs.map((l) => (
                <tr key={l.id}>
                  <td className="py-2.5 pr-3 font-mono text-[11px] text-[var(--text-muted)] whitespace-nowrap">
                    {new Date(l.requested_at).toLocaleTimeString()}
                  </td>
                  <td className="py-2.5 pr-3 font-medium">{l.actor_identity}</td>
                  <td className="py-2.5 pr-3 font-mono text-[11px]">{l.command_type}</td>
                  <td className="py-2.5 pr-3 font-mono text-[11px]">
                    {l.requested_state?.phase_code || l.requested_state?.control_mode}
                    {l.requested_state?.green_sec ? ` (${l.requested_state.green_sec}s)` : ''}
                  </td>
                  <td className="py-2.5 pr-3 uppercase text-[10px] font-semibold">{l.action_classification}</td>
                  <td className="py-2.5 pr-3">
                    <span className={`inline-flex items-center gap-1 ${l.controller_ack ? 'text-emerald-500' : 'text-red-500'}`}>
                      <CheckCircle2 className="h-3 w-3" />
                      {l.ack_status}
                    </span>
                  </td>
                  <td className="py-2.5 text-[11px] text-[var(--text-secondary)] max-w-xs truncate">
                    {l.safety_notes || l.reason}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
