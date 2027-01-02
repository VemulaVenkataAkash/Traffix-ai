'use client';

import React from 'react';
import dynamic from 'next/dynamic';
import {
  Activity,
  AlertTriangle,
  Camera,
  Car,
  Clock,
  GitBranch,
  MapPin,
  ShieldCheck,
} from 'lucide-react';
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
import type { AlertItem, DashboardOverview, IntersectionItem } from '@/lib/types';
import {
  CATEGORY_COLORS,
  Card,
  CongestionBadge,
  ModeBadge,
  SignalDot,
  StatCard,
  formatCategory,
} from '@/components/ui/Badges';

const IntersectionMap = dynamic(() => import('@/components/IntersectionMap'), { ssr: false });

export default function OverviewView({
  overview,
  intersections,
  alerts,
  onNavigate,
  onSelectIntersection,
}: {
  overview: DashboardOverview | null;
  intersections: IntersectionItem[];
  alerts: AlertItem[];
  onNavigate: (tab: string) => void;
  onSelectIntersection: (id: number) => void;
}) {
  if (!overview) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 animate-pulse">
        {[1, 2, 3, 4].map((i) => (
          <Card key={i} className="h-24 p-4" />
        ))}
      </div>
    );
  }

  const { kpis } = overview;

  return (
    <div className="space-y-6">
      {/* Top KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <StatCard
          label="Vehicles Detected Today"
          value={kpis.total_vehicles_today.toLocaleString('en-IN')}
          sublabel={overview.operation_mode === 'demo' ? 'From demo DB observations' : 'From live YOLO inference'}
          icon={Car}
          accentClass="text-sky-500"
        />
        <StatCard
          label="Active Cameras"
          value={`${kpis.active_cameras} / ${kpis.total_cameras}`}
          sublabel={`${kpis.active_intersections} monitored intersections`}
          icon={Camera}
          accentClass="text-emerald-500"
        />
        <StatCard
          label="Congested Roads"
          value={kpis.congested_roads}
          sublabel={`${kpis.severe_roads} severe · ${kpis.active_alerts} active alerts`}
          icon={AlertTriangle}
          accentClass={kpis.severe_roads > 0 ? 'text-red-500' : 'text-amber-500'}
        />
        <StatCard
          label="Avg Estimated Wait"
          value={`${kpis.avg_wait_time_sec}s`}
          sublabel={`${kpis.total_signal_adjustments.toLocaleString()} adaptive adjustments`}
          icon={Clock}
          accentClass="text-indigo-500"
        />
      </div>

      {/* Volume Trend + Indian Vehicle Mix */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <Card className="p-5 xl:col-span-2">
          <div className="flex items-center justify-between gap-2 mb-4">
            <div>
              <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                Real-Time Traffic Volume & Congestion (Last 6h)
              </h3>
              <p className="text-xs text-[var(--text-muted)]">
                15-minute buckets aggregated from backend observations (IST)
              </p>
            </div>
            <ModeBadge mode={overview.operation_mode} />
          </div>
          <div className="h-[260px]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={overview.volume_series}>
                <defs>
                  <linearGradient id="volGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#0071e3" stopOpacity={0.32} />
                    <stop offset="95%" stopColor="#0071e3" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.16)" />
                <XAxis dataKey="time" tick={{ fontSize: 11, fill: '#94a3b8' }} />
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
                <Area
                  type="monotone"
                  dataKey="vehicles"
                  name="Vehicles"
                  stroke="#0071e3"
                  strokeWidth={2}
                  fill="url(#volGrad)"
                />
                <Area
                  type="monotone"
                  dataKey="avg_congestion"
                  name="Congestion (0-100)"
                  stroke="#f97316"
                  strokeWidth={1.6}
                  fillOpacity={0}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="p-5">
          <h3 className="text-sm font-semibold text-[var(--text-primary)]">
            Indian Traffic Vehicle Mix
          </h3>
          <p className="text-xs text-[var(--text-muted)] mb-2">
            Mixed 2-wheeler, auto, car & heavy vehicle share
          </p>
          <div className="h-[190px]">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={overview.vehicle_distribution.filter((d) => d.count > 0)}
                  dataKey="count"
                  nameKey="category"
                  innerRadius={52}
                  outerRadius={78}
                  paddingAngle={2}
                >
                  {overview.vehicle_distribution
                    .filter((d) => d.count > 0)
                    .map((entry) => (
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
          <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 mt-2">
            {overview.vehicle_distribution.slice(0, 6).map((item) => (
              <div key={item.category} className="flex items-center justify-between text-xs">
                <span className="flex items-center gap-1.5 text-[var(--text-secondary)] truncate">
                  <span
                    className="h-2 w-2 rounded-full shrink-0"
                    style={{ backgroundColor: CATEGORY_COLORS[item.category] || '#94a3b8' }}
                  />
                  {formatCategory(item.category)}
                </span>
                <span className="font-medium tabular-nums text-[var(--text-primary)]">
                  {item.count}
                </span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {/* Interactive Network Map + Road-Wise Comparison */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <Card className="p-5 xl:col-span-2">
          <div className="flex items-center justify-between mb-3">
            <div>
              <h3 className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-1.5">
                <MapPin className="h-4 w-4 text-sky-500" />
                Live Intersection Network Map
              </h3>
              <p className="text-xs text-[var(--text-muted)]">
                Click any junction marker to open detailed adaptive signal & approach analytics
              </p>
            </div>
            <button
              onClick={() => onNavigate('intersections')}
              className="text-xs font-medium text-sky-500 hover:underline"
            >
              Manage all →
            </button>
          </div>
          <IntersectionMap
            intersections={intersections}
            onSelect={(id) => {
              onSelectIntersection(id);
              onNavigate('signals');
            }}
            height="270px"
          />
        </Card>

        <Card className="p-5">
          <h3 className="text-sm font-semibold text-[var(--text-primary)]">
            Road Approach Load (PCU)
          </h3>
          <p className="text-xs text-[var(--text-muted)] mb-3">
            Aggregate live demand across N / S / E / W corridors
          </p>
          <div className="h-[250px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={overview.road_comparison}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.16)" />
                <XAxis dataKey="direction" tick={{ fontSize: 11, fill: '#94a3b8' }} />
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
                <Bar dataKey="vehicles" name="Vehicles" fill="#0071e3" radius={[6, 6, 0, 0]} />
                <Bar dataKey="pcu" name="PCU Load" fill="#10b981" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Bottom Row: Signal Status Table + Recent Alerts */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <Card className="p-5 xl:col-span-2 overflow-hidden">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-1.5">
              <GitBranch className="h-4 w-4 text-emerald-500" />
              Active Junction Signal Status
            </h3>
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--text-muted)]">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
              Safety Interlocks Active · Physical Control Locked
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[var(--text-muted)] uppercase tracking-wider text-[10px]">
                  <th className="py-2 pr-3">Intersection</th>
                  <th className="py-2 pr-3">Density</th>
                  <th className="py-2 pr-3">Vehicles</th>
                  <th className="py-2 pr-3">Active Phase</th>
                  <th className="py-2 pr-3">Remaining</th>
                  <th className="py-2">Controller</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {intersections.map((inter) => (
                  <tr
                    key={inter.id}
                    onClick={() => {
                      onSelectIntersection(inter.id);
                      onNavigate('signals');
                    }}
                    className="cursor-pointer hover:bg-[var(--bg-surface-secondary)] transition-colors"
                  >
                    <td className="py-3 pr-3 font-medium text-[var(--text-primary)]">
                      {inter.name}
                      <span className="block text-[10px] text-[var(--text-muted)] font-mono">{inter.code}</span>
                    </td>
                    <td className="py-3 pr-3">
                      <CongestionBadge level={inter.congestion_level} />
                    </td>
                    <td className="py-3 pr-3 tabular-nums font-medium">{inter.total_vehicles}</td>
                    <td className="py-3 pr-3">
                      {inter.controller ? (
                        <span className="inline-flex items-center gap-2 font-mono">
                          <SignalDot color={inter.controller.signal_color} />
                          {inter.controller.active_road_direction} · {inter.controller.signal_color}
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="py-3 pr-3 font-mono tabular-nums">
                      {inter.controller ? `${inter.controller.remaining_sec}s / ${inter.controller.allocated_green_sec}s` : '—'}
                    </td>
                    <td className="py-3">
                      <span className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-2 py-0.5 text-[10px] font-medium uppercase">
                        {inter.controller?.control_mode.replace('_', ' ') ?? 'offline'} · SIM
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-1.5">
              <Activity className="h-4 w-4 text-orange-500" />
              Recent Alerts
            </h3>
            <button onClick={() => onNavigate('alerts')} className="text-xs text-sky-500 hover:underline">
              View all →
            </button>
          </div>
          <div className="space-y-2.5">
            {alerts.slice(0, 4).map((a) => (
              <div
                key={a.id}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] p-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-[var(--text-primary)] truncate">
                    {a.title}
                  </span>
                  <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      a.severity === 'critical'
                        ? 'bg-red-500/15 text-red-500'
                        : a.severity === 'high'
                        ? 'bg-orange-500/15 text-orange-500'
                        : 'bg-amber-500/15 text-amber-500'
                    }`}
                  >
                    {a.severity}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-[var(--text-secondary)] line-clamp-2">{a.description}</p>
              </div>
            ))}
            {alerts.length === 0 && (
              <p className="text-xs text-[var(--text-muted)] py-6 text-center">No active alerts.</p>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
