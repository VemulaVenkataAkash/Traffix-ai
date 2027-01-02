'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  BarChart3,
  Bell,
  Camera,
  FileText,
  GitBranch,
  LayoutDashboard,
  LogOut,
  MapPin,
  Menu,
  Moon,
  Radio,
  Settings,
  Sun,
  TrafficCone,
  TrendingUp,
  Users,
  Video,
  X,
} from 'lucide-react';
import { apiFetch, getWsUrl, isWebSocketSupported } from '@/lib/api';
import { useAuth } from '@/components/AuthProvider';
import { useTheme } from '@/components/ThemeProvider';
import type { AlertItem, CameraItem, DashboardOverview, IntersectionItem } from '@/lib/types';
import { ModeBadge } from '@/components/ui/Badges';

import OverviewView from '@/components/views/OverviewView';
import LiveSurveillanceView from '@/components/views/LiveSurveillanceView';
import IntersectionsView from '@/components/views/IntersectionsView';
import SignalControlView from '@/components/views/SignalControlView';
import AnalyticsReportsView from '@/components/views/AnalyticsReportsView';
import PredictionsView from '@/components/views/PredictionsView';
import AlertsView from '@/components/views/AlertsView';
import CameraManagementView from '@/components/views/CameraManagementView';
import UserManagementView from '@/components/views/UserManagementView';
import SystemSettingsView from '@/components/views/SystemSettingsView';

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'surveillance', label: 'Live Surveillance', icon: Video },
  { id: 'intersections', label: 'Intersections', icon: MapPin },
  { id: 'signals', label: 'Signal Control', icon: GitBranch },
  { id: 'analytics', label: 'Traffic Analytics', icon: BarChart3 },
  { id: 'predictions', label: 'Predictions', icon: TrendingUp },
  { id: 'alerts', label: 'Alerts', icon: Bell },
  { id: 'reports', label: 'Reports', icon: FileText },
  { id: 'cameras', label: 'Camera Management', icon: Camera },
  { id: 'users', label: 'User Management', icon: Users },
  { id: 'settings', label: 'System Settings', icon: Settings },
];

export default function CommandCentrePage() {
  const { user, system, token, loading, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const router = useRouter();

  const [activeTab, setActiveTab] = useState('overview');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);

  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [intersections, setIntersections] = useState<IntersectionItem[]>([]);
  const [cameras, setCameras] = useState<CameraItem[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [selectedIntId, setSelectedIntId] = useState<number | null>(null);

  useEffect(() => {
    if (!loading && !user) {
      router.replace('/login');
    }
  }, [loading, user, router]);

  const fetchAll = useCallback(async () => {
    if (!user) return;
    try {
      const [ov, ints, cams, al] = await Promise.all([
        apiFetch<DashboardOverview>('/api/dashboard/overview'),
        apiFetch<{ intersections: IntersectionItem[] }>('/api/intersections'),
        apiFetch<{ cameras: CameraItem[] }>('/api/cameras'),
        apiFetch<{ alerts: AlertItem[] }>('/api/alerts?limit=60'),
      ]);
      setOverview(ov);
      setIntersections(ints.intersections);
      setCameras(cams.cameras);
      setAlerts(al.alerts);
      setSelectedIntId((prev) => prev ?? ints.intersections[0]?.id ?? null);
    } catch {
      // handled gracefully
    }
  }, [user]);

  useEffect(() => {
    if (!user) return;
    fetchAll();
    const poll = setInterval(fetchAll, 15000);
    return () => clearInterval(poll);
  }, [user, fetchAll]);

  // Real-time WebSocket live telemetry updates (falls back gracefully to polling on serverless hosts)
  useEffect(() => {
    if (!user || !isWebSocketSupported()) {
      setWsConnected(false);
      return;
    }
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let unmounted = false;

    const connect = () => {
      if (unmounted) return;
      ws = new WebSocket(getWsUrl(token));
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => {
        setWsConnected(false);
        if (!unmounted) {
          reconnectTimer = setTimeout(connect, 4000);
        }
      };
      ws.onerror = () => {
        setWsConnected(false);
      };
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === 'telemetry_update' && msg.data?.intersections) {
            const updates = msg.data.intersections as any[];
            setIntersections((prev) =>
              prev.map((inter) => {
                const u = updates.find((x) => x.id === inter.id);
                if (!u) return inter;
                const roadMap = new Map<string, any>(u.roads.map((r: any) => [r.direction, r]));
                const updatedRoads = inter.roads.map((r) => {
                  const ur = roadMap.get(r.direction);
                  return ur ? { ...r, ...ur } : r;
                });
                const totalVeh = updatedRoads.reduce((s, r) => s + r.total_vehicles, 0);
                const avgScore =
                  Math.round(
                    (updatedRoads.reduce((s, r) => s + r.congestion_score, 0) /
                      Math.max(1, updatedRoads.length)) *
                      10
                  ) / 10;
                const peak = Math.max(...updatedRoads.map((r) => r.congestion_score), 0);
                const level =
                  peak >= 80 ? 'SEVERE' : peak >= 58 ? 'HIGH' : peak >= 30 ? 'MODERATE' : 'LOW';
                return {
                  ...inter,
                  total_vehicles: totalVeh,
                  avg_congestion_score: avgScore,
                  peak_congestion_score: peak,
                  congestion_level: level,
                  roads: updatedRoads,
                  controller: inter.controller ? { ...inter.controller, ...u.signal } : null,
                };
              })
            );
          }
        } catch {
          // ignore malformed payload
        }
      };
    };

    connect();
    return () => {
      unmounted = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [user, token]);

  if (loading || !user) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--bg-page)] text-xs text-[var(--text-muted)]">
        Loading TRAFFIX AI Command Centre…
      </div>
    );
  }

  const activeAlertsCount = alerts.filter((a) => a.status === 'active').length;
  const activeNav = NAV_ITEMS.find((n) => n.id === activeTab) || NAV_ITEMS[0];

  const handleLogout = async () => {
    await logout();
    router.replace('/login');
  };

  return (
    <div className="min-h-screen flex bg-[var(--bg-page)] text-[var(--text-primary)]">
      {/* Mobile Backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 shrink-0 border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] flex flex-col transition-transform lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="h-16 px-5 border-b border-[var(--border-subtle)] flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="h-8 w-8 rounded-xl bg-accent flex items-center justify-center text-white">
              <TrafficCone className="h-4 w-4" />
            </div>
            <div>
              <span className="font-bold text-sm tracking-tight block leading-none">TRAFFIX AI</span>
              <span className="text-[10px] text-[var(--text-muted)] font-mono">INDIA URBAN OPS</span>
            </div>
          </div>
          <button className="lg:hidden" onClick={() => setSidebarOpen(false)}>
            <X className="h-4 w-4 text-[var(--text-muted)]" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto p-3 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  setActiveTab(item.id);
                  setSidebarOpen(false);
                }}
                className={`w-full flex items-center justify-between gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition-colors ${
                  active
                    ? 'bg-accent text-white shadow-sm'
                    : 'text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 shrink-0" />
                  {item.label}
                </span>
                {item.id === 'alerts' && activeAlertsCount > 0 && (
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                      active ? 'bg-white/25 text-white' : 'bg-red-500/15 text-red-500'
                    }`}
                  >
                    {activeAlertsCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="p-3 border-t border-[var(--border-subtle)] space-y-2">
          <div className="rounded-xl bg-[var(--bg-surface-secondary)] p-2.5 text-xs">
            <p className="font-semibold truncate">{user.full_name}</p>
            <p className="text-[10px] text-[var(--text-muted)] uppercase tracking-wide">{user.role_display}</p>
          </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center justify-center gap-2 rounded-xl border border-[var(--border-subtle)] py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)]"
          >
            <LogOut className="h-3.5 w-3.5" /> Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 h-16 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/90 backdrop-blur-md px-4 lg:px-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button
              className="lg:hidden rounded-lg border border-[var(--border-subtle)] p-1.5"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <h1 className="text-base font-semibold tracking-tight truncate">{activeNav.label}</h1>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-[var(--border-subtle)] px-2.5 py-0.5 text-[11px] text-[var(--text-secondary)]">
              <Radio className={`h-3 w-3 ${wsConnected ? 'text-emerald-500 animate-pulse' : 'text-sky-500'}`} />
              {wsConnected ? 'Live Stream' : isWebSocketSupported() ? 'Reconnecting' : 'Live Sync (15s)'}
            </span>
            <ModeBadge mode={system?.operation_mode || overview?.operation_mode || 'demo'} />
            <button
              onClick={toggleTheme}
              title="Toggle light/dark theme"
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface-secondary)] p-2 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
          {activeTab === 'overview' && (
            <OverviewView
              overview={overview}
              intersections={intersections}
              alerts={alerts}
              onNavigate={setActiveTab}
              onSelectIntersection={(id) => setSelectedIntId(id)}
            />
          )}
          {activeTab === 'surveillance' && (
            <LiveSurveillanceView cameras={cameras} intersections={intersections} />
          )}
          {activeTab === 'intersections' && (
            <IntersectionsView
              intersections={intersections}
              onRefresh={fetchAll}
              onSelectForSignals={(id) => {
                setSelectedIntId(id);
                setActiveTab('signals');
              }}
            />
          )}
          {activeTab === 'signals' && (
            <SignalControlView
              intersections={intersections}
              selectedIntersectionId={selectedIntId}
              onSelectIntersection={(id) => setSelectedIntId(id)}
              onRefreshGlobal={fetchAll}
            />
          )}
          {activeTab === 'analytics' && (
            <AnalyticsReportsView key="analytics" intersections={intersections} defaultMode="analytics" />
          )}
          {activeTab === 'predictions' && <PredictionsView />}
          {activeTab === 'alerts' && <AlertsView alerts={alerts} onRefresh={fetchAll} />}
          {activeTab === 'reports' && (
            <AnalyticsReportsView key="reports" intersections={intersections} defaultMode="reports" />
          )}
          {activeTab === 'cameras' && (
            <CameraManagementView cameras={cameras} intersections={intersections} onRefresh={fetchAll} />
          )}
          {activeTab === 'users' && <UserManagementView />}
          {activeTab === 'settings' && <SystemSettingsView />}
        </main>
      </div>
    </div>
  );
}
