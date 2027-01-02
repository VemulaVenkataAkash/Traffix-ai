'use client';

import React, { useState } from 'react';
import { Bell, CheckCircle2, Eye } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { useAuth } from '@/components/AuthProvider';
import type { AlertItem } from '@/lib/types';
import { Card } from '@/components/ui/Badges';

export default function AlertsView({
  alerts,
  onRefresh,
}: {
  alerts: AlertItem[];
  onRefresh: () => void;
}) {
  const { hasPermission } = useAuth();
  const canManage = hasPermission('alerts_manage');
  const [statusFilter, setStatusFilter] = useState('all');
  const [severityFilter, setSeverityFilter] = useState('all');

  const filtered = alerts.filter((a) => {
    if (statusFilter !== 'all' && a.status !== statusFilter) return false;
    if (severityFilter !== 'all' && a.severity !== severityFilter) return false;
    return true;
  });

  const handleAction = async (id: number, action: 'acknowledge' | 'resolve') => {
    await apiFetch(`/api/alerts/${id}/${action}`, {
      method: 'POST',
      body: JSON.stringify({ notes: action === 'resolve' ? 'Verified and cleared by operator.' : '' }),
    });
    onRefresh();
  };

  const counts = {
    active: alerts.filter((a) => a.status === 'active').length,
    acknowledged: alerts.filter((a) => a.status === 'acknowledged').length,
    resolved: alerts.filter((a) => a.status === 'resolved').length,
  };

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-3 gap-3">
        {[
          ['Active Alerts', counts.active, 'text-red-500'],
          ['Acknowledged', counts.acknowledged, 'text-amber-500'],
          ['Resolved', counts.resolved, 'text-emerald-500'],
        ].map(([label, val, cls]) => (
          <Card key={String(label)} className="p-4">
            <p className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">{label}</p>
            <p className={`mt-1 text-2xl font-semibold tabular-nums ${cls}`}>{val}</p>
          </Card>
        ))}
      </div>

      <Card className="p-4 flex flex-wrap items-center gap-3 text-xs">
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-1.5"
        >
          <option value="all">All Statuses</option>
          <option value="active">Active</option>
          <option value="acknowledged">Acknowledged</option>
          <option value="resolved">Resolved</option>
        </select>
        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-1.5"
        >
          <option value="all">All Severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="warning">Warning</option>
          <option value="info">Info</option>
        </select>
      </Card>

      <div className="space-y-3">
        {filtered.map((a) => (
          <Card key={a.id} className="p-4 flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-1 max-w-2xl">
              <div className="flex flex-wrap items-center gap-2">
                <Bell className="h-3.5 w-3.5 text-orange-500" />
                <span className="font-mono text-[11px] text-[var(--text-muted)]">{a.alert_code}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                    a.severity === 'critical'
                      ? 'bg-red-500/15 text-red-500'
                      : a.severity === 'high'
                      ? 'bg-orange-500/15 text-orange-500'
                      : 'bg-amber-500/15 text-amber-500'
                  }`}
                >
                  {a.severity}
                </span>
                <span className="rounded-md bg-[var(--bg-surface-secondary)] border border-[var(--border-subtle)] px-2 py-0.5 text-[10px] font-mono">
                  {a.category}
                </span>
                <span className="text-[11px] text-[var(--text-muted)]">
                  {a.intersection_name} · {a.road_direction}
                </span>
              </div>
              <h4 className="text-sm font-semibold text-[var(--text-primary)]">{a.title}</h4>
              <p className="text-xs text-[var(--text-secondary)]">{a.description}</p>
              <p className="text-[11px] text-[var(--text-muted)]">
                Created {new Date(a.created_at).toLocaleString()} · Status:{' '}
                <strong className="uppercase">{a.status}</strong>
                {a.acknowledged_by ? ` · Ack by ${a.acknowledged_by}` : ''}
                {a.resolved_by ? ` · Resolved by ${a.resolved_by}` : ''}
              </p>
            </div>

            {canManage && a.status !== 'resolved' && (
              <div className="flex items-center gap-2">
                {a.status === 'active' && (
                  <button
                    onClick={() => handleAction(a.id, 'acknowledge')}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium hover:bg-[var(--bg-surface-secondary)]"
                  >
                    <Eye className="h-3.5 w-3.5" /> Acknowledge
                  </button>
                )}
                <button
                  onClick={() => handleAction(a.id, 'resolve')}
                  className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" /> Resolve
                </button>
              </div>
            )}
          </Card>
        ))}
        {filtered.length === 0 && (
          <Card className="p-10 text-center text-xs text-[var(--text-muted)]">
            No alerts match the current filter.
          </Card>
        )}
      </div>
    </div>
  );
}
