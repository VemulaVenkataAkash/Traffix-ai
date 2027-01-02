export type RoleName = 'super_admin' | 'traffic_operator' | 'analyst' | 'viewer';
export type CongestionLevel = 'LOW' | 'MODERATE' | 'HIGH' | 'SEVERE';

export interface AuthUser {
  id: number;
  username: string;
  email: string;
  full_name: string;
  role: RoleName;
  role_display: string;
  permissions: string[];
  is_active: boolean;
  last_login_at: string | null;
}

export interface SystemMeta {
  app_name: string;
  version: string;
  operation_mode: string;
  physical_controller_enabled: boolean;
}

export interface RoadDensity {
  id: number;
  name: string;
  direction: string;
  effective_width_m: number;
  nominal_lanes: number;
  detection_zone_length_m: number;
  min_green_sec: number;
  max_green_sec: number;
  pixels_per_meter: number | null;
  total_vehicles: number;
  pcu_total: number;
  occupancy_pct: number;
  queue_length_m: number;
  arrival_rate_per_min: number;
  flow_rate_pcu_hr: number;
  avg_speed_kmph: number | null;
  estimated_wait_sec: number;
  congestion_score: number;
  congestion_level: CongestionLevel;
  demand_trend: 'rising' | 'stable' | 'falling';
  category_breakdown: Record<string, number>;
  emergency_vehicle_present: boolean;
}

export interface ControllerState {
  id: number;
  controller_code: string;
  protocol: string;
  endpoint_masked?: string;
  control_mode: string;
  physical_enabled: boolean;
  global_physical_gate?: boolean;
  comm_status: string;
  active_phase_code: string;
  active_road_direction: string;
  signal_color: 'GREEN' | 'YELLOW' | 'ALL_RED';
  remaining_sec: number;
  allocated_green_sec: number;
  recommended_phase_code: string;
  recommended_green_sec: number;
  next_phase_code: string;
  last_command_at: string | null;
  last_ack_at: string | null;
  total_adjustments_today: number;
  fallback_reason: string;
}

export interface IntersectionItem {
  id: number;
  code: string;
  name: string;
  city: string;
  zone: string;
  latitude: number;
  longitude: number;
  junction_type: string;
  is_active: boolean;
  data_mode: string;
  notes: string;
  total_vehicles: number;
  avg_congestion_score: number;
  peak_congestion_score: number;
  congestion_level: CongestionLevel;
  camera_count: number;
  connected_cameras: number;
  controller: ControllerState | null;
  roads: RoadDensity[];
}

export interface CameraItem {
  id: number;
  camera_code: string;
  name: string;
  intersection_id: number;
  intersection_name: string;
  road_direction: string;
  protocol: string;
  stream_url_masked: string;
  has_credentials: boolean;
  onvif_host: string;
  onvif_port: number;
  data_mode: string;
  connection_status: string;
  processing_status: string;
  last_error: string;
  last_frame_at: string | null;
  last_verified_at: string | null;
  avg_confidence: number;
  measured_latency_ms: number | null;
  target_fps: number;
  confidence_threshold: number;
  iou_threshold: number;
  roi_polygon: number[][];
  stop_line: number[][];
  auto_reconnect: boolean;
  is_enabled: boolean;
}

export interface AlertItem {
  id: number;
  alert_code: string;
  intersection_id: number | null;
  intersection_name: string;
  road_direction: string;
  category: string;
  severity: 'info' | 'warning' | 'high' | 'critical';
  title: string;
  description: string;
  status: 'active' | 'acknowledged' | 'resolved';
  acknowledged_by: string | null;
  resolved_by: string | null;
  resolution_notes: string;
  data_mode: string;
  created_at: string;
  resolved_at: string | null;
}

export interface DashboardOverview {
  operation_mode: string;
  physical_controller_enabled: boolean;
  system_status: string;
  ws_clients: number;
  kpis: {
    total_vehicles_today: number;
    active_cameras: number;
    total_cameras: number;
    active_intersections: number;
    congested_roads: number;
    severe_roads: number;
    avg_wait_time_sec: number;
    total_signal_adjustments: number;
    active_alerts: number;
  };
  volume_series: { time: string; vehicles: number; pcu: number; avg_congestion: number }[];
  vehicle_distribution: { category: string; count: number }[];
  road_comparison: { direction: string; vehicles: number; pcu: number; avg_congestion: number }[];
  signal_allocation: {
    intersection_id: number;
    controller_code: string;
    active_road: string;
    allocated_green_sec: number;
    recommended_green_sec: number;
    control_mode: string;
  }[];
  updated_at: string;
}
