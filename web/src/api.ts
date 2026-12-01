/** Backend REST istemcisi ve tipler. Tüm istekler aynı origin'e gider. */

export interface User {
  id: number;
  username: string;
  full_name: string;
  role: "admin" | "manager" | "operator";
  is_active: boolean;
}

export interface Factory {
  id: number;
  code: string;
  name: string;
  location?: string | null;
}

export interface LiveState {
  ts: string | null;
  received_at: string | null;
  age_seconds: number | null;
  stale: boolean;
  temperature: number | null;
  target_temperature: number | null;
  gas_flow: number | null;
  gas_total_m3: number | null;
  energy_kwh: number | null;
  burner: boolean | null;
  status: string;
  alarm_code: string | null;
  quality: string;
  gateway_id: string | null;
}

export interface TodayStats {
  gas_m3?: number | null;
  energy_kwh?: number | null;
  avg_temperature?: number | null;
  min_temperature?: number | null;
  max_temperature?: number | null;
  samples?: number;
}

export interface Furnace {
  id: number;
  code: string;
  name: string;
  kind: string;
  unit: string;
  is_active: boolean;
  plan_target_temperature: number | null;
  notes?: string | null;
  factory: Factory | null;
  live: LiveState;
  open_alarm_count: number;
  today: TodayStats;
  active_alarms?: Alarm[];
}

export interface Kpis {
  furnace_total: number;
  running: number;
  stale: number;
  open_alarms: number;
  avg_temperature: number | null;
  today_gas_m3: number;
  today_energy_kwh: number;
  gateways_online: number;
  gateways_total: number;
}

export interface Overview {
  generated_at: string;
  stale_after_seconds: number;
  kpis: Kpis;
  factories: Factory[];
  furnaces: Furnace[];
  gateways: Gateway[];
}

export interface Alarm {
  id: number;
  code: string;
  severity: "info" | "warning" | "critical";
  message: string;
  started_at: string;
  ended_at: string | null;
  is_open: boolean;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  furnace: { id: number; code: string; name: string } | null;
}

export interface Gateway {
  id: number;
  gateway_id: string;
  name: string;
  version: string;
  ip_address: string | null;
  online: boolean;
  plc_ok: boolean;
  buffered_samples: number;
  last_seen: string | null;
  age_seconds: number | null;
  factory: Factory | null;
}

export interface SeriesPoint {
  ts: string;
  avg: number;
  min: number;
  max: number;
  count: number;
}

export interface SeriesResponse {
  furnace: { id: number; code: string; name: string };
  metric: string;
  unit: string | null;
  from: string;
  to: string;
  bucket_seconds: number;
  raw_points: number;
  series: SeriesPoint[];
}

export interface FurnaceEvent {
  id: number;
  ts: string;
  kind: string;
  value: string | null;
  detail: string;
  actor: string | null;
}

export interface Cycle {
  id: number;
  cycle_no: number;
  started_at: string;
  ended_at: string | null;
  charge_kg: number | null;
  product: string | null;
  status: string;
  duration_minutes: number;
}

export interface FurnaceDetail extends Furnace {
  snapshot: LiveState;
  alarms: Alarm[];
  events: FurnaceEvent[];
  cycles: Cycle[];
  gateway: Gateway | null;
}

export interface DailyRow {
  code: string;
  name: string;
  gas_m3: number | null;
  energy_kwh: number | null;
  avg_temperature: number | null;
  max_temperature: number | null;
  avg_gas_flow: number | null;
}

export interface DailyReport {
  from: string;
  to: string;
  furnace_count: number;
  totals: { gas_m3: number; energy_kwh: number; avg_temperature: number };
  days: { date: string; furnaces: DailyRow[] }[];
}

const TOKEN_KEY = "firin-erp-token";
const USER_KEY = "firin-erp-user";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function getStoredUser(): User | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as User;
  } catch {
    return null;
  }
}

export function storeSession(token: string, user: User): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string> | undefined),
  };
  if (token) headers.Authorization = `Bearer ${token}`;

  const response = await fetch(path, { ...init, headers });
  if (response.status === 401) {
    window.dispatchEvent(new Event("auth:expired"));
  }
  if (!response.ok) {
    let detail = `İstek başarısız (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body?.detail) detail = body.detail;
    } catch {
      /* gövde JSON değil */
    }
    throw new ApiError(response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),

  login: (username: string, password: string) =>
    request<{ access_token: string; user: User; expires_in: number }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  overview: () => request<Overview>("/api/overview"),
  furnace: (code: string) => request<FurnaceDetail>(`/api/furnaces/${code}`),
  series: (code: string, metric: string, minutes: number) =>
    request<SeriesResponse>(
      `/api/furnaces/${code}/series?metric=${encodeURIComponent(metric)}&minutes=${minutes}`,
    ),
  updateFurnace: (code: string, body: Record<string, unknown>) =>
    request<Furnace>(`/api/furnaces/${code}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  alarms: (openOnly: boolean) =>
    request<Alarm[]>(`/api/alarms?open=${openOnly ? "true" : "false"}&limit=200`),
  ackAlarm: (id: number) => request<Alarm>(`/api/alarms/${id}/ack`, { method: "POST" }),
  gateways: () => request<Gateway[]>("/api/gateways"),
  report: (days: number) => request<DailyReport>(`/api/reports/daily?days=${days}`),
  users: () => request<User[]>("/api/users"),
  createUser: (body: Record<string, unknown>) => request<User>("/api/users", { method: "POST", body: JSON.stringify(body) }),
  updateUser: (id: number, body: Record<string, unknown>) =>
    request<User>(`/api/users/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
};
