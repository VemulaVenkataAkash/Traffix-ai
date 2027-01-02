'use client';

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import { Lock, ShieldCheck, TrafficCone } from 'lucide-react';
import { useAuth } from '@/components/AuthProvider';
import { Card } from '@/components/ui/Badges';

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await login(username, password);
      router.replace('/');
    } catch (err: any) {
      setError(err.message || 'Authentication failed');
    } finally {
      setSubmitting(false);
    }
  };

  const quickFill = (u: string, p: string) => {
    setUsername(u);
    setPassword(p);
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-[var(--bg-page)]">
      <div className="w-full max-w-md space-y-5">
        <div className="text-center space-y-2">
          <div className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-accent text-white shadow-elevated">
            <TrafficCone className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-[var(--text-primary)]">
            TRAFFIX AI
          </h1>
          <p className="text-xs text-[var(--text-secondary)]">
            Adaptive Traffic Surveillance & Intelligent Signal Control System
          </p>
        </div>

        <Card className="p-6 space-y-4 shadow-elevated">
          {error && (
            <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-500">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5 text-sm">
            <label className="block">
              <span className="text-xs font-medium text-[var(--text-secondary)]">Username</span>
              <input
                required
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="mt-1 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3.5 py-2.5 text-sm outline-none focus:border-accent"
              />
            </label>
            <label className="block">
              <span className="text-xs font-medium text-[var(--text-secondary)]">Password</span>
              <input
                required
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                className="mt-1 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3.5 py-2.5 text-sm outline-none focus:border-accent"
              />
            </label>
            <button
              type="submit"
              disabled={submitting}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-accent py-2.5 text-sm font-semibold text-white hover:bg-accent-hover disabled:opacity-60 transition-colors"
            >
              <Lock className="h-4 w-4" />
              {submitting ? 'Authenticating…' : 'Sign In to Command Centre'}
            </button>
          </form>

          <div className="border-t border-[var(--border-subtle)] pt-4 space-y-2">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)] text-center">
              Demo Mode Accounts (click to autofill)
            </p>
            <div className="grid grid-cols-2 gap-2 text-[11px]">
              {[
                ['Super Admin', 'admin', 'TraffixAdmin@2026'],
                ['Operator', 'operator', 'TraffixOps@2026'],
                ['Analyst', 'analyst', 'TraffixData@2026'],
                ['Viewer', 'viewer', 'TraffixView@2026'],
              ].map(([label, u, p]) => (
                <button
                  key={u}
                  type="button"
                  onClick={() => quickFill(u, p)}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-2.5 py-1.5 text-left hover:border-accent transition-colors"
                >
                  <span className="font-semibold block text-[var(--text-primary)]">{label}</span>
                  <span className="font-mono text-[10px] text-[var(--text-muted)]">{u}</span>
                </button>
              ))}
            </div>
          </div>
        </Card>

        <p className="text-center text-[11px] text-[var(--text-muted)] flex items-center justify-center gap-1.5">
          <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
          Aggregate analytics only · Physical controllers locked until authority approval
        </p>
      </div>
    </div>
  );
}
