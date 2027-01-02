'use client';

import React, { useEffect, useState } from 'react';
import { Cpu, Database, Lock, ShieldCheck } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { Card, ModeBadge } from '@/components/ui/Badges';

export default function SystemSettingsView() {
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch('/api/admin/settings')
      .then(setData)
      .catch(() => {});
  }, []);

  if (!data) {
    return <Card className="p-8 text-xs text-[var(--text-muted)]">Loading system diagnostics…</Card>;
  }

  const { runtime, settings } = data;
  const cv = runtime.cv_diagnostics;

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        <Card className="p-4 space-y-2">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Operational Mode</span>
            <ShieldCheck className="h-4 w-4 text-emerald-500" />
          </div>
          <ModeBadge mode={runtime.operation_mode} />
          <p className="text-[11px] text-[var(--text-secondary)]">
            Version {runtime.version} ({runtime.environment})
          </p>
        </Card>

        <Card className="p-4 space-y-2">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Physical Controller Gate</span>
            <Lock className="h-4 w-4 text-amber-500" />
          </div>
          <p className="text-sm font-semibold">
            {runtime.physical_controller_enabled ? 'UNLOCKED (Live Hardware)' : 'SAFETY LOCKED (Simulated)'}
          </p>
          <p className="text-[11px] text-[var(--text-secondary)]">
            Requires authority sign-off & ENV override
          </p>
        </Card>

        <Card className="p-4 space-y-2">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>Database & Cache</span>
            <Database className="h-4 w-4 text-sky-500" />
          </div>
          <p className="text-sm font-semibold">{runtime.database_backend}</p>
          <p className="text-[11px] text-[var(--text-secondary)]">
            Redis: {runtime.redis_configured ? 'Connected' : 'In-process fallback'}
          </p>
        </Card>

        <Card className="p-4 space-y-2">
          <div className="flex items-center justify-between text-xs text-[var(--text-muted)]">
            <span>CV Inference Engine</span>
            <Cpu className="h-4 w-4 text-indigo-500" />
          </div>
          <p className="text-sm font-semibold uppercase">{cv.status.replace('_', ' ')}</p>
          <p className="text-[11px] text-[var(--text-secondary)]">
            OpenCV: {cv.opencv_installed ? 'Yes' : 'No'} · YOLO: {cv.ultralytics_installed ? 'Yes' : 'No'}
          </p>
        </Card>
      </div>

      <Card className="p-5 space-y-2 text-xs">
        <h3 className="text-sm font-semibold">Computer Vision Diagnostics</h3>
        <p className="text-[var(--text-secondary)]">{cv.message}</p>
        <p className="text-[var(--text-muted)]">{cv.note}</p>
        <p className="font-mono text-[11px] text-[var(--text-muted)]">
          Model path: {cv.model_path} · Weights present: {String(cv.weights_present)}
        </p>
      </Card>

      <Card className="p-5 space-y-2 text-xs">
        <h3 className="text-sm font-semibold">Security & Indian Privacy Compliance</h3>
        <p className="text-[var(--text-secondary)]">
          <strong>Credential Encryption:</strong> {runtime.credential_encryption}
        </p>
        <p className="text-[var(--text-secondary)]">
          <strong>Privacy Policy:</strong> {runtime.privacy_policy}
        </p>
      </Card>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {settings.map((s: any) => (
          <Card key={s.key} className="p-5 space-y-2">
            <h4 className="text-sm font-semibold font-mono">{s.key}</h4>
            <p className="text-xs text-[var(--text-muted)]">{s.description}</p>
            <pre className="rounded-xl bg-[var(--bg-surface-secondary)] border border-[var(--border-subtle)] p-3 text-[11px] font-mono overflow-x-auto">
              {JSON.stringify(s.value, null, 2)}
            </pre>
          </Card>
        ))}
      </div>
    </div>
  );
}
