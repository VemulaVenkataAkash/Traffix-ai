'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { Download, FileSpreadsheet, FileText } from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch, downloadReportFile } from '@/lib/api';
import { useAuth } from '@/components/AuthProvider';
import type { IntersectionItem } from '@/lib/types';
import { CATEGORY_COLORS, Card, ModeBadge, formatCategory } from '@/components/ui/Badges';

export default function AnalyticsReportsView({
  intersections,
  defaultMode = 'analytics',
}: {
  intersections: IntersectionItem[];
  defaultMode?: 'analytics' | 'reports';
}) {
  const { hasPermission } = useAuth();
  const canExport = hasPermission('reports_export');

  const [reportType, setReportType] = useState<'weekly' | 'monthly'>('weekly');
  const [preset, setPreset] = useState<string>('last_7_days');
  const [intersectionId, setIntersectionId] = useState<string>('');
  const [vehicleCategory, setVehicleCategory] = useState<string>('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [report, setReport] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [exportErr, setExportErr] = useState('');

  const buildQuery = useCallback(() => {
    const p = new URLSearchParams();
    p.set('preset', preset);
    p.set('report_type', reportType);
    if (intersectionId) p.set('intersection_id', intersectionId);
    if (vehicleCategory) p.set('vehicle_category', vehicleCategory);
    if (preset === 'custom' && startDate && endDate) {
      p.set('start_date', startDate);
      p.set('end_date', endDate);
    }
    return p.toString();
  }, [preset, reportType, intersectionId, vehicleCategory, startDate, endDate]);

  const loadReport = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch(`/api/analytics/report?${buildQuery()}`);
      setReport(res);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [buildQuery]);

  useEffect(() => {
    loadReport();
  }, [loadReport]);

  const handleExport = async (fmt: 'pdf' | 'csv' | 'xlsx') => {
    setExportErr('');
    try {
      await downloadReportFile(
        `/api/analytics/report/export?fmt=${fmt}&${buildQuery()}`,
        `traffix_ai_${reportType}_report.${fmt}`
      );
    } catch (err: any) {
      setExportErr(err.message);
    }
  };

  // Build 7x24 heatmap lookup
  const heatmapLookup: Record<string, number> = {};
  (report?.heatmap || []).forEach((cell: any) => {
    heatmapLookup[`${cell.day_idx}-${cell.hour}`] = cell.avg_congestion;
  });
  const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

  const heatColor = (score: number) => {
    if (score >= 75) return 'bg-red-500/85';
    if (score >= 55) return 'bg-orange-500/75';
    if (score >= 35) return 'bg-amber-400/70';
    if (score >= 15) return 'bg-emerald-500/55';
    return 'bg-slate-200 dark:bg-slate-800/70';
  };

  return (
    <div className="space-y-5">
      {/* Filter Toolbar */}
      <Card className="p-4 flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-wrap items-end gap-3 text-xs">
          {defaultMode === 'reports' && (
            <div className="flex rounded-lg border border-[var(--border-subtle)] p-0.5 bg-[var(--bg-surface-secondary)]">
              <button
                onClick={() => {
                  setReportType('weekly');
                  setPreset('last_7_days');
                }}
                className={`rounded-md px-3 py-1.5 font-semibold ${
                  reportType === 'weekly' ? 'bg-[var(--bg-surface)] shadow-sm text-[var(--text-primary)]' : 'text-[var(--text-muted)]'
                }`}
              >
                Weekly Report
              </button>
              <button
                onClick={() => {
                  setReportType('monthly');
                  setPreset('last_30_days');
                }}
                className={`rounded-md px-3 py-1.5 font-semibold ${
                  reportType === 'monthly' ? 'bg-[var(--bg-surface)] shadow-sm text-[var(--text-primary)]' : 'text-[var(--text-muted)]'
                }`}
              >
                Monthly Report
              </button>
            </div>
          )}

          <label className="block">
            <span className="text-[10px] uppercase text-[var(--text-muted)]">Date Range</span>
            <select
              value={preset}
              onChange={(e) => setPreset(e.target.value)}
              className="mt-1 block rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-1.5"
            >
              <option value="today">Today</option>
              <option value="yesterday">Yesterday</option>
              <option value="last_7_days">Last 7 days</option>
              <option value="last_30_days">Last 30 days</option>
              <option value="this_week">This week</option>
              <option value="this_month">This month</option>
              <option value="custom">Custom range</option>
            </select>
          </label>

          {preset === 'custom' && (
            <>
              <label className="block">
                <span className="text-[10px] uppercase text-[var(--text-muted)]">Start</span>
                <input
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="mt-1 block rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-2.5 py-1.5"
                />
              </label>
              <label className="block">
                <span className="text-[10px] uppercase text-[var(--text-muted)]">End</span>
                <input
                  type="date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="mt-1 block rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-2.5 py-1.5"
                />
              </label>
            </>
          )}

          <label className="block">
            <span className="text-[10px] uppercase text-[var(--text-muted)]">Intersection</span>
            <select
              value={intersectionId}
              onChange={(e) => setIntersectionId(e.target.value)}
              className="mt-1 block rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-1.5"
            >
              <option value="">All Intersections</option>
              {intersections.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="text-[10px] uppercase text-[var(--text-muted)]">Vehicle Category</span>
            <select
              value={vehicleCategory}
              onChange={(e) => setVehicleCategory(e.target.value)}
              className="mt-1 block rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-1.5"
            >
              <option value="">All Categories</option>
              {Object.keys(CATEGORY_COLORS).map((k) => (
                <option key={k} value={k}>
                  {formatCategory(k)}
                </option>
              ))}
            </select>
          </label>
        </div>

        {canExport && (
          <div className="flex items-center gap-2">
            <button
              onClick={() => handleExport('pdf')}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium hover:bg-[var(--bg-surface-secondary)]"
            >
              <FileText className="h-3.5 w-3.5 text-red-500" /> PDF
            </button>
            <button
              onClick={() => handleExport('xlsx')}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium hover:bg-[var(--bg-surface-secondary)]"
            >
              <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-500" /> Excel
            </button>
            <button
              onClick={() => handleExport('csv')}
              className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white hover:bg-accent-hover"
            >
              <Download className="h-3.5 w-3.5" /> CSV
            </button>
          </div>
        )}
      </Card>

      {exportErr && <p className="text-xs text-red-500">{exportErr}</p>}

      {loading && !report ? (
        <Card className="p-10 text-center text-xs text-[var(--text-muted)]">Aggregating database observations…</Card>
      ) : report ? (
        <>
          {/* Summary KPI Grid */}
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            {[
              ['Total Vehicles', report.summary.total_vehicles.toLocaleString('en-IN')],
              ['Avg Congestion', `${report.summary.avg_congestion_score}/100`],
              ['Avg Wait Time', `${report.summary.avg_wait_time_sec}s`],
              ['Signal Adjustments', report.summary.signal_adjustments.toLocaleString()],
              ['Growth Trend', `${report.summary.traffic_growth_pct >= 0 ? '+' : ''}${report.summary.traffic_growth_pct}%`],
            ].map(([label, val]) => (
              <Card key={String(label)} className="p-4">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">{label}</p>
                <p className="mt-1 text-xl font-semibold tabular-nums">{val}</p>
              </Card>
            ))}
          </div>

          <div className="flex flex-wrap items-center justify-between text-xs text-[var(--text-muted)] px-1">
            <span>
              Peak Hours: <strong className="text-[var(--text-primary)]">{report.summary.peak_hours.join(', ') || '—'}</strong> ·
              Least Congested: <strong className="text-[var(--text-primary)]">{report.summary.least_congested_hours.join(', ') || '—'}</strong> ·
              Most Congested: <strong className="text-[var(--text-primary)]">{report.summary.most_congested_intersection}</strong>
            </span>
            <ModeBadge mode={report.data_modes_present?.includes('demo') ? 'demo' : 'live'} />
          </div>

          {/* Daily Trend + Weekly Comparison */}
          <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
            <Card className="p-5 xl:col-span-2">
              <h3 className="text-sm font-semibold mb-1">Daily Traffic Volume & Average Wait Time</h3>
              <p className="text-xs text-[var(--text-muted)] mb-3">
                Aggregated from {report.observation_count.toLocaleString()} stored observations
              </p>
              <div className="h-[260px]">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={report.daily_series}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.16)" />
                    <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#94a3b8' }} />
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
                    <Area type="monotone" dataKey="vehicles" name="Vehicles" stroke="#0071e3" fill="#0071e3" fillOpacity={0.18} />
                    <Area type="monotone" dataKey="avg_congestion" name="Avg Congestion" stroke="#f97316" fillOpacity={0} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="p-5">
              <h3 className="text-sm font-semibold mb-1">Vehicle Category Distribution</h3>
              <p className="text-xs text-[var(--text-muted)] mb-2">Total count by Indian vehicle class</p>
              <div className="h-[220px]">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={report.category_distribution.filter((c: any) => c.count > 0)}
                      dataKey="count"
                      nameKey="category"
                      innerRadius={48}
                      outerRadius={76}
                    >
                      {report.category_distribution
                        .filter((c: any) => c.count > 0)
                        .map((entry: any) => (
                          <Cell key={entry.category} fill={CATEGORY_COLORS[entry.category] || '#94a3b8'} />
                        ))}
                    </Pie>
                    <Tooltip
                      formatter={(val: any, name: any) => [Number(val).toLocaleString(), formatCategory(String(name))]}
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        border: '1px solid #334155',
                        borderRadius: 10,
                        fontSize: 12,
                        color: '#f8fafc',
                      }}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          {/* Hourly Profile + Intersection Comparison */}
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <Card className="p-5">
              <h3 className="text-sm font-semibold mb-3">Average Hourly Traffic Profile (IST)</h3>
              <div className="h-[220px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={report.hourly_profile}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.16)" />
                    <XAxis dataKey="hour" tick={{ fontSize: 10, fill: '#94a3b8' }} interval={2} />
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
                    <Bar dataKey="avg_vehicles" name="Avg Vehicles" fill="#10b981" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="p-5">
              <h3 className="text-sm font-semibold mb-3">Week-by-Week / Intersection Comparison</h3>
              <div className="h-[220px]">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={reportType === 'monthly' && report.weekly_comparison?.length ? report.weekly_comparison : report.intersection_stats}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.16)" />
                    <XAxis dataKey={reportType === 'monthly' && report.weekly_comparison?.length ? 'week' : 'name'} tick={{ fontSize: 10, fill: '#94a3b8' }} />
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
                    <Bar dataKey="avg_congestion" name="Avg Congestion" fill="#f97316" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="avg_wait_sec" name="Avg Wait (s)" fill="#0071e3" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          {/* 7x24 Congestion Heatmap */}
          <Card className="p-5 overflow-x-auto">
            <h3 className="text-sm font-semibold mb-1">Congestion Heatmap (Day × Hour IST)</h3>
            <p className="text-xs text-[var(--text-muted)] mb-3">
              Darker red/orange cells highlight recurring office-hour and school-corridor bottlenecks
            </p>
            <div className="min-w-[680px] space-y-1.5">
              <div className="grid grid-cols-[44px_repeat(24,minmax(0,1fr))] gap-1 text-[9px] text-[var(--text-muted)] text-center">
                <div />
                {Array.from({ length: 24 }, (_, h) => (
                  <div key={h}>{h}</div>
                ))}
              </div>
              {days.map((day, dIdx) => (
                <div key={day} className="grid grid-cols-[44px_repeat(24,minmax(0,1fr))] gap-1 items-center">
                  <span className="text-[11px] font-medium text-[var(--text-secondary)]">{day}</span>
                  {Array.from({ length: 24 }, (_, h) => {
                    const score = heatmapLookup[`${dIdx}-${h}`] || 0;
                    return (
                      <div
                        key={h}
                        title={`${day} ${h}:00 — Avg congestion ${score}/100`}
                        className={`h-6 rounded-md transition-opacity hover:opacity-80 ${heatColor(score)}`}
                      />
                    );
                  })}
                </div>
              ))}
            </div>
          </Card>
        </>
      ) : null}
    </div>
  );
}
