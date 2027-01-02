'use client';

import React, { useEffect, useState } from 'react';
import { Camera, RefreshCw, ShieldAlert, VideoOff } from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';
import type { CameraItem, IntersectionItem } from '@/lib/types';
import { Card, CongestionBadge, ModeBadge, SignalDot } from '@/components/ui/Badges';

export default function LiveSurveillanceView({
  cameras,
  intersections,
}: {
  cameras: CameraItem[];
  intersections: IntersectionItem[];
}) {
  const [selectedIntId, setSelectedIntId] = useState<number | 'all'>('all');
  const [frameTick, setFrameTick] = useState<number>(Date.now());
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    if (paused) return;
    const id = setInterval(() => setFrameTick(Date.now()), 2800);
    return () => clearInterval(id);
  }, [paused]);

  const filtered =
    selectedIntId === 'all'
      ? cameras
      : cameras.filter((c) => c.intersection_id === selectedIntId);

  const getRoadMetrics = (cam: CameraItem) => {
    const inter = intersections.find((i) => i.id === cam.intersection_id);
    const road = inter?.roads.find((r) => r.direction === cam.road_direction);
    return { inter, road };
  };

  return (
    <div className="space-y-5">
      <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => setSelectedIntId('all')}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
              selectedIntId === 'all'
                ? 'bg-[var(--text-primary)] text-[var(--bg-surface)]'
                : 'border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)]'
            }`}
          >
            All Cameras ({cameras.length})
          </button>
          {intersections.map((inter) => (
            <button
              key={inter.id}
              onClick={() => setSelectedIntId(inter.id)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                selectedIntId === inter.id
                  ? 'bg-[var(--text-primary)] text-[var(--bg-surface)]'
                  : 'border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)]'
              }`}
            >
              {inter.name}
            </button>
          ))}
        </div>
        <button
          onClick={() => setPaused((p) => !p)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface-secondary)]"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${!paused ? 'animate-spin' : ''}`} />
          {paused ? 'Resume Previews' : 'Live Refresh On'}
        </button>
      </Card>

      <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-600 dark:text-amber-400 flex items-start gap-2">
        <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
        <span>
          Cameras marked <strong>DEMO SIMULATION</strong> render watermarked synthetic previews from stored database counts.
          Physical RTSP feeds never display fabricated bounding boxes — they require reachable cameras and deployed YOLO weights.
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-2 gap-4">
        {filtered.map((cam) => {
          const { inter, road } = getRoadMetrics(cam);
          const sigColor =
            inter?.controller?.active_road_direction === cam.road_direction
              ? inter.controller.signal_color
              : 'RED';

          return (
            <Card key={cam.id} className="overflow-hidden">
              <div className="relative bg-slate-950 aspect-video flex items-center justify-center">
                {cam.data_mode === 'demo' ? (
                  <img
                    src={`${getApiBaseUrl()}/api/cameras/${cam.id}/snapshot?t=${frameTick}`}
                    alt={cam.name}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <div className="text-center p-6 text-slate-400">
                    <VideoOff className="h-8 w-8 mx-auto mb-2 opacity-60" />
                    <p className="text-xs font-medium text-slate-200">
                      Live RTSP Stream: {cam.connection_status.toUpperCase()}
                    </p>
                    <p className="text-[11px] mt-1 max-w-xs">
                      {cam.last_error || 'Verify camera reachability & deploy YOLO weights to stream live detections.'}
                    </p>
                  </div>
                )}
              </div>

              <div className="p-4 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <Camera className="h-3.5 w-3.5 text-sky-500" />
                      <h4 className="text-sm font-semibold text-[var(--text-primary)]">{cam.name}</h4>
                    </div>
                    <p className="text-[11px] text-[var(--text-muted)] font-mono mt-0.5">
                      {cam.camera_code} · {cam.stream_url_masked}
                    </p>
                  </div>
                  <ModeBadge mode={cam.data_mode} />
                </div>

                <div className="grid grid-cols-4 gap-2 text-center">
                  <div className="rounded-lg bg-[var(--bg-surface-secondary)] p-2">
                    <p className="text-[10px] text-[var(--text-muted)] uppercase">Vehicles</p>
                    <p className="text-sm font-semibold tabular-nums">{road?.total_vehicles ?? 0}</p>
                  </div>
                  <div className="rounded-lg bg-[var(--bg-surface-secondary)] p-2">
                    <p className="text-[10px] text-[var(--text-muted)] uppercase">PCU</p>
                    <p className="text-sm font-semibold tabular-nums">{road?.pcu_total ?? 0}</p>
                  </div>
                  <div className="rounded-lg bg-[var(--bg-surface-secondary)] p-2">
                    <p className="text-[10px] text-[var(--text-muted)] uppercase">Queue</p>
                    <p className="text-sm font-semibold tabular-nums">{road?.queue_length_m ?? 0}m</p>
                  </div>
                  <div className="rounded-lg bg-[var(--bg-surface-secondary)] p-2">
                    <p className="text-[10px] text-[var(--text-muted)] uppercase">Signal</p>
                    <p className="text-xs font-semibold flex items-center justify-center gap-1.5 mt-0.5">
                      <SignalDot color={sigColor} />
                      {sigColor}
                    </p>
                  </div>
                </div>

                <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)]">
                  <CongestionBadge level={road?.congestion_level ?? 'LOW'} />
                  <span>
                    Density: <strong className="tabular-nums">{road?.congestion_score ?? 0}/100</strong> · Conf ≥{' '}
                    {cam.confidence_threshold.toFixed(2)} · {cam.target_fps} FPS
                  </span>
                </div>
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
