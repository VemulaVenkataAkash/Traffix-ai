'use client';

import React from 'react';
import { clsx } from 'clsx';
import type { CongestionLevel } from '@/lib/types';

export function Card({
  children,
  className,
}: {
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={clsx(
        'rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] shadow-card transition-colors',
        className
      )}
    >
      {children}
    </div>
  );
}

export function StatCard({
  label,
  value,
  sublabel,
  icon: Icon,
  accentClass = 'text-sky-500',
}: {
  label: string;
  value: string | number;
  sublabel?: string;
  icon: React.ComponentType<{ className?: string }>;
  accentClass?: string;
}) {
  return (
    <Card className="p-4 flex items-start justify-between gap-3">
      <div className="min-w-0">
        <p className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
          {label}
        </p>
        <p className="mt-1.5 text-2xl font-semibold tracking-tight text-[var(--text-primary)] tabular-nums">
          {value}
        </p>
        {sublabel && (
          <p className="mt-1 text-xs text-[var(--text-secondary)] truncate">{sublabel}</p>
        )}
      </div>
      <div className="shrink-0 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] p-2.5">
        <Icon className={clsx('h-4 w-4', accentClass)} />
      </div>
    </Card>
  );
}

const CONG_STYLES: Record<CongestionLevel, string> = {
  LOW: 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/25',
  MODERATE: 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/25',
  HIGH: 'bg-orange-500/10 text-orange-600 dark:text-orange-400 border-orange-500/25',
  SEVERE: 'bg-red-500/10 text-red-600 dark:text-red-400 border-red-500/25',
};

export function CongestionBadge({ level }: { level: CongestionLevel | string }) {
  const key = (level as CongestionLevel) in CONG_STYLES ? (level as CongestionLevel) : 'LOW';
  const dotColor =
    key === 'LOW'
      ? 'bg-emerald-500'
      : key === 'MODERATE'
      ? 'bg-amber-500'
      : key === 'HIGH'
      ? 'bg-orange-500'
      : 'bg-red-500';
  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide',
        CONG_STYLES[key]
      )}
    >
      <span className={clsx('h-1.5 w-1.5 rounded-full', dotColor)} />
      {key}
    </span>
  );
}

export function ModeBadge({ mode }: { mode: string }) {
  const isDemo = mode === 'demo' || mode === 'simulated';
  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide',
        isDemo
          ? 'border-amber-500/30 bg-amber-500/10 text-amber-600 dark:text-amber-400'
          : 'border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
      )}
    >
      <span
        className={clsx('h-1.5 w-1.5 rounded-full', isDemo ? 'bg-amber-500' : 'bg-emerald-500 animate-pulse')}
      />
      {isDemo ? 'DEMO SIMULATION' : 'LIVE OPERATIONAL'}
    </span>
  );
}

export function SignalDot({ color }: { color: string }) {
  const c =
    color === 'GREEN'
      ? 'bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.65)]'
      : color === 'YELLOW'
      ? 'bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.65)]'
      : 'bg-red-500 shadow-[0_0_8px_rgba(239,68,68,0.65)]';
  return <span className={clsx('inline-block h-2.5 w-2.5 rounded-full', c)} />;
}

export const CATEGORY_LABELS: Record<string, string> = {
  motorcycle: 'Motorcycles',
  scooter: 'Scooters',
  car: 'Cars / SUVs',
  auto_rickshaw: 'Auto-Rickshaws',
  bus: 'City Buses',
  truck: 'Trucks / HCV',
  bicycle: 'Bicycles',
  pedestrian: 'Pedestrians',
};

export const CATEGORY_COLORS: Record<string, string> = {
  motorcycle: '#38bdf8',
  scooter: '#818cf8',
  car: '#10b981',
  auto_rickshaw: '#f59e0b',
  bus: '#f97316',
  truck: '#ef4444',
  bicycle: '#84cc16',
  pedestrian: '#ec4899',
};

export function formatCategory(key: string): string {
  return CATEGORY_LABELS[key] || key.replace(/_/g, ' ');
}
