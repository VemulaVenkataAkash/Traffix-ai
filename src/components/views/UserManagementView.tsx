'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { Shield, UserPlus, X } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { useAuth } from '@/components/AuthProvider';
import { Card } from '@/components/ui/Badges';

export default function UserManagementView() {
  const { hasPermission } = useAuth();
  const canManage = hasPermission('users_manage');

  const [users, setUsers] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [showAdd, setShowAdd] = useState(false);
  const [err, setErr] = useState('');
  const [form, setForm] = useState({
    username: '',
    email: '',
    full_name: '',
    password: '',
    role_name: 'traffic_operator',
  });

  const loadData = useCallback(async () => {
    if (!canManage) return;
    try {
      const [uRes, aRes] = await Promise.all([
        apiFetch('/api/admin/users'),
        apiFetch('/api/admin/audit-logs?limit=40'),
      ]);
      setUsers(uRes.users || []);
      setAuditLogs(aRes.logs || []);
    } catch {
      // ignore
    }
  }, [canManage]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  if (!canManage) {
    return (
      <Card className="p-10 text-center space-y-2">
        <Shield className="h-8 w-8 mx-auto text-[var(--text-muted)]" />
        <p className="text-sm font-semibold">Super Admin Access Required</p>
        <p className="text-xs text-[var(--text-muted)]">
          User management, RBAC permissions, and platform audit logs are restricted to Super Admins.
        </p>
      </Card>
    );
  }

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr('');
    try {
      await apiFetch('/api/admin/users', { method: 'POST', body: JSON.stringify(form) });
      setShowAdd(false);
      setForm({ username: '', email: '', full_name: '', password: '', role_name: 'traffic_operator' });
      loadData();
    } catch (error: any) {
      setErr(error.message);
    }
  };

  const toggleActive = async (u: any) => {
    try {
      await apiFetch(`/api/admin/users/${u.id}`, {
        method: 'PUT',
        body: JSON.stringify({ is_active: !u.is_active }),
      });
      loadData();
    } catch (error: any) {
      alert(error.message);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold">Users & Role-Based Access Control</h2>
          <p className="text-xs text-[var(--text-muted)]">
            Super Admin · Traffic Operator · Analyst · Viewer
          </p>
        </div>
        <button
          onClick={() => setShowAdd(true)}
          className="inline-flex items-center gap-1.5 rounded-xl bg-accent px-3.5 py-2 text-xs font-semibold text-white hover:bg-accent-hover"
        >
          <UserPlus className="h-3.5 w-3.5" /> Add User
        </button>
      </div>

      <Card className="overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                <th className="py-3 px-4">User</th>
                <th className="py-3 px-3">Email</th>
                <th className="py-3 px-3">Role</th>
                <th className="py-3 px-3">Status</th>
                <th className="py-3 px-3">Last Login</th>
                <th className="py-3 px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="py-3 px-4">
                    <p className="font-semibold">{u.full_name}</p>
                    <p className="text-[10px] font-mono text-[var(--text-muted)]">@{u.username}</p>
                  </td>
                  <td className="py-3 px-3 text-[var(--text-secondary)]">{u.email}</td>
                  <td className="py-3 px-3">
                    <span className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-2 py-0.5 text-[10px] font-semibold uppercase">
                      {u.role_display}
                    </span>
                  </td>
                  <td className="py-3 px-3">
                    <span className={u.is_active ? 'text-emerald-500 font-semibold' : 'text-red-500'}>
                      {u.is_active ? 'Active' : 'Disabled'}
                    </span>
                  </td>
                  <td className="py-3 px-3 text-[11px] text-[var(--text-muted)]">
                    {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : 'Never'}
                  </td>
                  <td className="py-3 px-4 text-right">
                    <button
                      onClick={() => toggleActive(u)}
                      className="rounded-lg border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] hover:bg-[var(--bg-surface-secondary)]"
                    >
                      {u.is_active ? 'Disable' : 'Enable'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card className="p-5 overflow-hidden">
        <h3 className="text-sm font-semibold mb-3">Platform Security & Action Audit Log</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-[var(--border-subtle)] text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                <th className="py-2 pr-3">Timestamp</th>
                <th className="py-2 pr-3">User</th>
                <th className="py-2 pr-3">Role</th>
                <th className="py-2 pr-3">Action</th>
                <th className="py-2 pr-3">Resource</th>
                <th className="py-2">IP</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {auditLogs.map((l) => (
                <tr key={l.id}>
                  <td className="py-2 pr-3 font-mono text-[11px] text-[var(--text-muted)] whitespace-nowrap">
                    {new Date(l.occurred_at).toLocaleString()}
                  </td>
                  <td className="py-2 pr-3 font-medium">{l.username}</td>
                  <td className="py-2 pr-3 text-[11px]">{l.role_name}</td>
                  <td className="py-2 pr-3 font-mono text-[11px]">{l.action}</td>
                  <td className="py-2 pr-3 font-mono text-[11px]">
                    {l.resource_type} {l.resource_id}
                  </td>
                  <td className="py-2 font-mono text-[11px] text-[var(--text-muted)]">{l.ip_address || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {showAdd && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
          <Card className="w-full max-w-md p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-semibold">Create Platform User</h3>
              <button onClick={() => setShowAdd(false)}>
                <X className="h-4 w-4 text-[var(--text-muted)]" />
              </button>
            </div>
            {err && <p className="mb-3 rounded-lg bg-red-500/10 p-2 text-xs text-red-500">{err}</p>}
            <form onSubmit={handleCreate} className="space-y-3 text-xs">
              <input
                required
                placeholder="Username"
                value={form.username}
                onChange={(e) => setForm({ ...form, username: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
              />
              <input
                required
                placeholder="Full Name"
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
              />
              <input
                required
                type="email"
                placeholder="Email Address"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
              />
              <input
                required
                type="password"
                minLength={8}
                placeholder="Password (min 8 chars)"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
              />
              <select
                value={form.role_name}
                onChange={(e) => setForm({ ...form, role_name: e.target.value })}
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] px-3 py-2"
              >
                <option value="super_admin">Super Admin</option>
                <option value="traffic_operator">Traffic Operator</option>
                <option value="analyst">Analyst</option>
                <option value="viewer">Viewer</option>
              </select>
              <button
                type="submit"
                className="w-full rounded-xl bg-accent py-2.5 font-semibold text-white hover:bg-accent-hover"
              >
                Create User
              </button>
            </form>
          </Card>
        </div>
      )}
    </div>
  );
}
