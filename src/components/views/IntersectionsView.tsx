'use client';

import React, { useState } from 'react';
import dynamic from 'next/dynamic';
import { MapPin, Plus, Trash2, X } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { useAuth } from '@/components/AuthProvider';
import type { IntersectionItem } from '@/lib/types';
import { Card, CongestionBadge, ModeBadge, SignalDot } from '@/components/ui/Badges';

const IntersectionMap = dynamic(() => import('@/components/IntersectionMap'), { ssr: false });

export default function IntersectionsView({
  intersections,
  onRefresh,
  onSelectForSignals,
}: {
  intersections: IntersectionItem[];
  onRefresh: () => void;
  onSelectForSignals: (id: number) => void;
}) {
  const { hasPermission } = useAuth();
  const canManage = hasPermission('intersections_manage');
  const [selectedId, setSelectedId] = useState<number | null>(intersections[0]?.id ?? null);
  const [showAdd, setShowAdd] = useState(false);
  const [form, setForm] = useState({
    code: '',
    name: '',
    city: 'Bengaluru',
    zone: 'West Corridor',
    latitude: '12.9716',
    longitude: '77.5946',
    junction_type: 'four_way',
    data_mode: 'live',
  });
  const [err, setErr] = useState('');

  const selected = intersections.find((i) => i.id === selectedId) || intersections[0] || null;

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr('');
    try {
      await apiFetch('/api/intersections', {
        method: 'POST',
        body: JSON.stringify({
          ...form,
          latitude: parseFloat(form.latitude),
          longitude: parseFloat(form.longitude),
        }),
      });
      setShowAdd(false);
      setForm({ ...form, code: '', name: '' });
      onRefresh();
    } catch (error: any) {
      setErr(error.message);
    }
  };

  const handleDelete = async (id: number) => {
    if (!confirm('Delete this intersection and its attached cameras & controller config?')) return;
    await apiFetch(`/api/intersections/${id}`, { method: 'DELETE' });
    setSelectedId(null);
    onRefresh();
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            Registered Intersections ({intersections.length})
          </h2>
          <p className="text-xs text-[var(--text-muted)]">
            Geographic overview, connected camera coverage, and approach-level congestion status
          </p>
        </div>
        {canManage && (
          <button
            onClick={() => setShowAdd(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-accent px-3.5 py-2 text-xs font-semibold text-white hover:bg-accent-hover transition-colors"
          >
            <Plus className="h-3.5 w-3.5" />
            Register Intersection
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <Card className="p-4 xl:col-span-2">
          <IntersectionMap
            intersections={intersections}
            selectedId={selected?.id ?? null}
            onSelect={(id) => setSelectedId(id)}
            height="420px"
          />
        </Card>

        {selected && (
          <Card className="p-5 flex flex-col gap-4">
            <div className="flex items-start justify-between gap-2">
              <div>
                <p className="text-[11px] font-mono text-[var(--text-muted)]">{selected.code}</p>
                <h3 className="text-base font-semibold text-[var(--text-primary)]">{selected.name}</h3>
                <p className="text-xs text-[var(--text-secondary)] flex items-center gap-1 mt-0.5">
                  <MapPin className="h-3 w-3" /> {selected.zone}, {selected.city}
                </p>
              </div>
              <CongestionBadge level={selected.congestion_level} />
            </div>

            <div className="flex items-center gap-2">
              <ModeBadge mode={selected.data_mode} />
              <span className="text-[11px] text-[var(--text-muted)]">
                {selected.connected_cameras}/{selected.camera_count} cameras active
              </span>
            </div>

            <div className="space-y-2">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                Road Approaches
              </p>
              {selected.roads.map((r) => (
                <div
                  key={r.direction}
                  className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] p-2.5 flex items-center justify-between text-xs"
                >
                  <div>
                    <span className="font-semibold text-[var(--text-primary)]">
                      {r.direction} · {r.name}
                    </span>
                    <span className="block text-[11px] text-[var(--text-muted)]">
                      {r.total_vehicles} veh · {r.pcu_total} PCU · Q {r.queue_length_m}m
                    </span>
                  </div>
                  <CongestionBadge level={r.congestion_level} />
                </div>
              ))}
            </div>

            {selected.controller && (
              <div className="rounded-xl border border-[var(--border-subtle)] p-3 flex items-center justify-between text-xs">
                <div className="flex items-center gap-2 font-mono">
                  <SignalDot color={selected.controller.signal_color} />
                  <span>
                    {selected.controller.active_phase_code} ({selected.controller.remaining_sec}s)
                  </span>
                </div>
                <button
                  onClick={() => onSelectForSignals(selected.id)}
                  className="font-semibold text-sky-500 hover:underline"
                >
                  Control →
                </button>
              </div>
            )}

            {canManage && (
              <button
                onClick={() => handleDelete(selected.id)}
                className="mt-auto inline-flex items-center justify-center gap-1.5 rounded-xl border border-red-500/30 py-2 text-xs font-medium text-red-500 hover:bg-red-500/10"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Remove Intersection
              </button>
            )}
          </Card>
        )}
      </div>

      {/* Directory Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        {intersections.map((inter) => (
          <Card
            key={inter.id}
            className={`p-4 cursor-pointer transition-all ${
              selected?.id === inter.id ? 'ring-2 ring-sky-500/60' : 'hover:border-[var(--border-strong)]'
            }`}
          >
            <div onClick={() => setSelectedId(inter.id)}>
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-mono text-[var(--text-muted)]">{inter.code}</span>
                <CongestionBadge level={inter.congestion_level} />
              </div>
              <h4 className="mt-1.5 text-sm font-semibold text-[var(--text-primary)]">{inter.name}</h4>
              <p className="text-[11px] text-[var(--text-secondary)]">{inter.zone}</p>
              <div className="mt-3 pt-3 border-t border-[var(--border-subtle)] flex items-center justify-between text-xs">
                <span className="tabular-nums font-medium">{inter.total_vehicles} veh</span>
                <span className="text-[var(--text-muted)]">Avg {inter.avg_congestion_score}/100</span>
              </div>
            </div>
          </Card>
        ))}
      </div>

      {showAdd && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
          <Card className="w-full max-w-md p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-semibold">Register New Intersection</h3>
              <button onClick={() => setShowAdd(false)} className="text-[var(--text-muted)] hover:text-[var(--text-primary)]">
                <X className="h-4 w-4" />
              </button>
            </div>
            {err && <p className="mb-3 rounded-lg bg-red-500/10 p-2 text-xs text-red-500">{err}</p>}
            <form onSubmit={handleCreate} className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="text-[var(--text-muted)]">Code</span>
                  <input
                    required
                    placeholder="BLR-MJT-05"
                    value={form.code}
                    onChange={(e) => setForm({ ...form, code: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  />
                </label>
                <label className="block">
                  <span className="text-[var(--text-muted)]">Data Mode</span>
                  <select
                    value={form.data_mode}
                    onChange={(e) => setForm({ ...form, data_mode: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  >
                    <option value="live">Live Operational</option>
                    <option value="demo">Demo Simulation</option>
                  </select>
                </label>
              </div>
              <label className="block">
                <span className="text-[var(--text-muted)]">Intersection Name</span>
                <input
                  required
                  placeholder="Majestic Circle Junction"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                />
              </label>
              <div className="grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="text-[var(--text-muted)]">City</span>
                  <input
                    value={form.city}
                    onChange={(e) => setForm({ ...form, city: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  />
                </label>
                <label className="block">
                  <span className="text-[var(--text-muted)]">Zone</span>
                  <input
                    value={form.zone}
                    onChange={(e) => setForm({ ...form, zone: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  />
                </label>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="text-[var(--text-muted)]">Latitude</span>
                  <input
                    type="number"
                    step="0.0001"
                    value={form.latitude}
                    onChange={(e) => setForm({ ...form, latitude: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  />
                </label>
                <label className="block">
                  <span className="text-[var(--text-muted)]">Longitude</span>
                  <input
                    type="number"
                    step="0.0001"
                    value={form.longitude}
                    onChange={(e) => setForm({ ...form, longitude: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  />
                </label>
              </div>
              <button
                type="submit"
                className="w-full rounded-xl bg-accent py-2.5 text-xs font-semibold text-white hover:bg-accent-hover mt-2"
              >
                Create Intersection
              </button>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
}
