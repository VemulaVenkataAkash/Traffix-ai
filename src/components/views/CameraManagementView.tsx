'use client';

import React, { useState } from 'react';
import { Camera, Lock, Plus, RefreshCw, Trash2, X } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { useAuth } from '@/components/AuthProvider';
import type { CameraItem, IntersectionItem } from '@/lib/types';
import { Card, ModeBadge } from '@/components/ui/Badges';

export default function CameraManagementView({
  cameras,
  intersections,
  onRefresh,
}: {
  cameras: CameraItem[];
  intersections: IntersectionItem[];
  onRefresh: () => void;
}) {
  const { hasPermission } = useAuth();
  const canManage = hasPermission('cameras_manage');

  const [showAdd, setShowAdd] = useState(false);
  const [testingId, setTestingId] = useState<number | null>(null);
  const [probeMsg, setProbeMsg] = useState<Record<number, { ok: boolean; text: string }>>({});
  const [err, setErr] = useState('');
  const [form, setForm] = useState({
    camera_code: '',
    name: '',
    intersection_id: intersections[0]?.id ? String(intersections[0].id) : '',
    road_direction: 'N',
    protocol: 'rtsp',
    stream_url: '',
    username: '',
    password: '',
    target_fps: '5',
    confidence_threshold: '0.35',
  });

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr('');
    try {
      await apiFetch('/api/cameras', {
        method: 'POST',
        body: JSON.stringify({
          ...form,
          intersection_id: Number(form.intersection_id || intersections[0]?.id),
          target_fps: parseFloat(form.target_fps),
          confidence_threshold: parseFloat(form.confidence_threshold),
        }),
      });
      setShowAdd(false);
      setForm({ ...form, camera_code: '', name: '', stream_url: '', username: '', password: '' });
      onRefresh();
    } catch (error: any) {
      setErr(error.message);
    }
  };

  const handleTest = async (camId: number) => {
    setTestingId(camId);
    try {
      const res = await apiFetch(`/api/cameras/${camId}/test`, { method: 'POST' });
      setProbeMsg((prev) => ({
        ...prev,
        [camId]: { ok: res.reachable, text: `${res.status.toUpperCase()}: ${res.message}` },
      }));
      onRefresh();
    } catch (error: any) {
      setProbeMsg((prev) => ({ ...prev, [camId]: { ok: false, text: error.message } }));
    } finally {
      setTestingId(null);
    }
  };

  const handleDelete = async (camId: number) => {
    if (!confirm('Remove this camera configuration?')) return;
    await apiFetch(`/api/cameras/${camId}`, { method: 'DELETE' });
    onRefresh();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold">Camera Management & RTSP Health</h2>
          <p className="text-xs text-[var(--text-muted)]">
            Credentials encrypted at rest with Fernet AES. Connection status is verified by real TCP/RTSP probes.
          </p>
        </div>
        {canManage && (
          <button
            onClick={() => setShowAdd(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-accent px-3.5 py-2 text-xs font-semibold text-white hover:bg-accent-hover"
          >
            <Plus className="h-3.5 w-3.5" /> Register Camera
          </button>
        )}
      </div>

      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                <th className="py-3 px-4">Camera</th>
                <th className="py-3 px-3">Intersection / Dir</th>
                <th className="py-3 px-3">Masked Stream URL</th>
                <th className="py-3 px-3">Mode</th>
                <th className="py-3 px-3">Connection</th>
                <th className="py-3 px-3">Latency</th>
                <th className="py-3 px-3">Conf / FPS</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {cameras.map((cam) => {
                const probe = probeMsg[cam.id];
                return (
                  <React.Fragment key={cam.id}>
                    <tr className="hover:bg-[var(--bg-surface-secondary)]/50">
                      <td className="py-3 px-4">
                        <div className="flex items-center gap-2">
                          <Camera className="h-3.5 w-3.5 text-sky-500 shrink-0" />
                          <div>
                            <p className="font-semibold text-[var(--text-primary)]">{cam.name}</p>
                            <p className="text-[10px] font-mono text-[var(--text-muted)]">{cam.camera_code}</p>
                          </div>
                        </div>
                      </td>
                      <td className="py-3 px-3">
                        <p>{cam.intersection_name}</p>
                        <p className="text-[10px] text-[var(--text-muted)]">Approach: {cam.road_direction}</p>
                      </td>
                      <td className="py-3 px-3 font-mono text-[11px] max-w-[220px] truncate">
                        <span className="inline-flex items-center gap-1">
                          {cam.has_credentials && <Lock className="h-3 w-3 text-emerald-500 shrink-0" />}
                          {cam.stream_url_masked}
                        </span>
                      </td>
                      <td className="py-3 px-3">
                        <ModeBadge mode={cam.data_mode} />
                      </td>
                      <td className="py-3 px-3">
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                            cam.connection_status === 'connected' || cam.connection_status === 'demo_active'
                              ? 'bg-emerald-500/15 text-emerald-500'
                              : cam.connection_status === 'unverified'
                              ? 'bg-amber-500/15 text-amber-500'
                              : 'bg-red-500/15 text-red-500'
                          }`}
                        >
                          {cam.connection_status}
                        </span>
                      </td>
                      <td className="py-3 px-3 font-mono tabular-nums">
                        {cam.measured_latency_ms ? `${cam.measured_latency_ms} ms` : '—'}
                      </td>
                      <td className="py-3 px-3 font-mono tabular-nums">
                        {cam.confidence_threshold.toFixed(2)} / {cam.target_fps}
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap space-x-1.5">
                        {canManage && (
                          <>
                            <button
                              onClick={() => handleTest(cam.id)}
                              disabled={testingId === cam.id}
                              className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] font-medium hover:bg-[var(--bg-surface-secondary)] disabled:opacity-50"
                            >
                              <RefreshCw className={`h-3 w-3 ${testingId === cam.id ? 'animate-spin' : ''}`} />
                              Test
                            </button>
                            <button
                              onClick={() => handleDelete(cam.id)}
                              className="inline-flex items-center rounded-lg border border-red-500/30 p-1 text-red-500 hover:bg-red-500/10"
                              title="Remove camera"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </>
                        )}
                      </td>
                    </tr>
                    {probe && (
                      <tr>
                        <td
                          colSpan={8}
                          className={`px-4 py-2 text-[11px] ${
                            probe.ok
                              ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-300'
                              : 'bg-red-500/10 text-red-600 dark:text-red-300'
                          }`}
                        >
                          {probe.text}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {showAdd && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
          <Card className="w-full max-w-md p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-semibold">Register Roadside Camera</h3>
              <button onClick={() => setShowAdd(false)}>
                <X className="h-4 w-4 text-[var(--text-muted)]" />
              </button>
            </div>
            {err && <p className="mb-3 rounded-lg bg-red-500/10 p-2 text-xs text-red-500">{err}</p>}
            <form onSubmit={handleAdd} className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="text-[var(--text-muted)]">Camera Code</span>
                  <input
                    required
                    placeholder="CAM-05-N"
                    value={form.camera_code}
                    onChange={(e) => setForm({ ...form, camera_code: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  />
                </label>
                <label className="block">
                  <span className="text-[var(--text-muted)]">Protocol</span>
                  <select
                    value={form.protocol}
                    onChange={(e) => setForm({ ...form, protocol: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  >
                    <option value="rtsp">RTSP</option>
                    <option value="onvif">ONVIF</option>
                    <option value="http">HTTP</option>
                    <option value="demo">Demo Synthetic</option>
                  </select>
                </label>
              </div>
              <label className="block">
                <span className="text-[var(--text-muted)]">Camera Name</span>
                <input
                  required
                  placeholder="Silk Board North Gantry"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                />
              </label>
              <div className="grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="text-[var(--text-muted)]">Intersection</span>
                  <select
                    value={form.intersection_id}
                    onChange={(e) => setForm({ ...form, intersection_id: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  >
                    {intersections.map((i) => (
                      <option key={i.id} value={i.id}>
                        {i.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span className="text-[var(--text-muted)]">Road Direction</span>
                  <select
                    value={form.road_direction}
                    onChange={(e) => setForm({ ...form, road_direction: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  >
                    {['N', 'S', 'E', 'W'].map((d) => (
                      <option key={d} value={d}>
                        {d}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label className="block">
                <span className="text-[var(--text-muted)]">Stream URL (encrypted at rest)</span>
                <input
                  required
                  placeholder="rtsp://10.0.10.21:554/stream1"
                  value={form.stream_url}
                  onChange={(e) => setForm({ ...form, stream_url: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2 font-mono"
                />
              </label>
              <div className="grid grid-cols-2 gap-3">
                <label className="block">
                  <span className="text-[var(--text-muted)]">Username (optional)</span>
                  <input
                    value={form.username}
                    onChange={(e) => setForm({ ...form, username: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  />
                </label>
                <label className="block">
                  <span className="text-[var(--text-muted)]">Password (encrypted)</span>
                  <input
                    type="password"
                    value={form.password}
                    onChange={(e) => setForm({ ...form, password: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
                  />
                </label>
              </div>
              <p className="text-[10px] text-[var(--text-muted)]">
                Status starts as <strong>unverified</strong> until you run the real connectivity test.
              </p>
              <button
                type="submit"
                className="w-full rounded-xl bg-accent py-2.5 text-xs font-semibold text-white hover:bg-accent-hover"
              >
                Save Camera (Unverified)
              </button>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
}
