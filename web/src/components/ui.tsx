/** Küçük, yeniden kullanılabilir arayüz parçaları. */

import type { ReactNode } from "react";
import { formatNumber, statusLabel } from "../lib/format";
import type { ConnectionState } from "../live";

const STATUS_TONE: Record<string, string> = {
  heating: "warm",
  holding: "ok",
  melting: "warm",
  soaking: "ok",
  tapping: "cool",
  idle: "muted",
  stopped: "muted",
  fault: "danger",
  maintenance: "muted",
  unknown: "muted",
};

export function StatusChip({
  status,
  stale = false,
  small = false,
}: {
  status: string;
  stale?: boolean;
  small?: boolean;
}) {
  if (stale) {
    return (
      <span className={`chip chip-danger ${small ? "chip-sm" : ""}`}>
        <span className="dot" /> Veri gecikti
      </span>
    );
  }
  return (
    <span className={`chip chip-${STATUS_TONE[status] ?? "muted"} ${small ? "chip-sm" : ""}`}>
      <span className="dot" /> {statusLabel(status)}
    </span>
  );
}

export function ConnectionPill({ state }: { state: ConnectionState }) {
  const label =
    state === "online" ? "Canlı" : state === "connecting" ? "Bağlanıyor…" : "Bağlantı yok";
  return (
    <span className={`conn conn-${state}`} title="WebSocket canlı veri bağlantısı">
      <span className="conn-pulse" />
      {label}
    </span>
  );
}

export function KpiCard({
  label,
  value,
  unit,
  hint,
  tone = "default",
  icon,
}: {
  label: string;
  value: string;
  unit?: string;
  hint?: string;
  tone?: "default" | "warm" | "ok" | "danger";
  icon?: ReactNode;
}) {
  return (
    <div className={`kpi kpi-${tone}`}>
      <div className="kpi-head">
        <span className="kpi-label">{label}</span>
        {icon ? <span className="kpi-icon">{icon}</span> : null}
      </div>
      <div className="kpi-value">
        {value}
        {unit ? <span className="kpi-unit">{unit}</span> : null}
      </div>
      {hint ? <div className="kpi-hint">{hint}</div> : null}
    </div>
  );
}

export function Gauge({
  value,
  target,
  unit,
  stale,
}: {
  value: number | null;
  target: number | null;
  unit: string;
  stale: boolean;
}) {
  const max = Math.max((target ?? 800) * 1.12, (value ?? 0) * 1.05, 200);
  const ratio = value === null ? 0 : Math.min(Math.max(value / max, 0), 1);
  const sweep = 250;
  const radius = 62;
  const circumference = (sweep / 360) * 2 * Math.PI * radius;
  const filled = circumference * ratio;
  const targetRatio = target === null ? 0 : Math.min(Math.max(target / max, 0), 1);

  return (
    <div className={`gauge ${stale ? "is-stale" : ""}`}>
      <svg viewBox="0 0 160 160" aria-hidden="true">
        <defs>
          <linearGradient id="gaugeGradient" x1="0" y1="1" x2="1" y2="0">
            <stop offset="0%" stopColor="#ffd166" />
            <stop offset="55%" stopColor="#ff9f43" />
            <stop offset="100%" stopColor="#ff5d5d" />
          </linearGradient>
        </defs>
        <circle
          className="gauge-track"
          cx="80"
          cy="80"
          r={radius}
          strokeDasharray={`${circumference} 999`}
          transform="rotate(145 80 80)"
        />
        <circle
          className="gauge-value"
          cx="80"
          cy="80"
          r={radius}
          stroke="url(#gaugeGradient)"
          strokeDasharray={`${filled} 999`}
          transform="rotate(145 80 80)"
        />
        {target !== null ? (
          <circle
            className="gauge-target"
            cx="80"
            cy="80"
            r={radius + 9}
            strokeDasharray={`2 999`}
            strokeDashoffset={-circumference * targetRatio - 2}
            transform="rotate(145 80 80)"
          />
        ) : null}
      </svg>
      <div className="gauge-center">
        <span className="gauge-value-text">{formatNumber(value, 1)}</span>
        <span className="gauge-unit">{unit}</span>
        {target !== null ? (
          <span className="gauge-target-text">hedef {formatNumber(target, 0)}°</span>
        ) : null}
      </div>
    </div>
  );
}

export function Sparkline({ values, tone = "warm" }: { values: number[]; tone?: "warm" | "cool" }) {
  if (values.length < 2) return <div className="sparkline sparkline-empty" />;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = Math.max(max - min, 1);
  const points = values
    .map((value, index) => {
      const x = (index / (values.length - 1)) * 100;
      const y = 28 - ((value - min) / span) * 24 - 2;
      return `${x.toFixed(2)},${y.toFixed(2)}`;
    })
    .join(" ");
  return (
    <svg className={`sparkline sparkline-${tone}`} viewBox="0 0 100 28" preserveAspectRatio="none">
      <polyline points={points} fill="none" strokeWidth="1.8" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="empty">
      <div className="empty-icon">◌</div>
      <div className="empty-title">{title}</div>
      {hint ? <div className="empty-hint">{hint}</div> : null}
    </div>
  );
}

export function BurnerIcon({ on }: { on: boolean | null }) {
  return (
    <span className={`burner ${on ? "burner-on" : ""}`} title={on ? "Brülör açık" : "Brülör kapalı"}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M12 2c3.2 4.2 6 5.6 6 10a6 6 0 1 1-12 0c0-2.6 1.4-4.1 2.8-6.3.9 2.6 2.1 3 2.6 1.2.4-1.6.4-3.6.6-4.9Z" />
      </svg>
    </span>
  );
}

export function SectionCard({
  title,
  subtitle,
  actions,
  children,
  className = "",
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      <header className="panel-head">
        <div>
          <h2>{title}</h2>
          {subtitle ? <p>{subtitle}</p> : null}
        </div>
        {actions ? <div className="panel-actions">{actions}</div> : null}
      </header>
      <div className="panel-body">{children}</div>
    </section>
  );
}
