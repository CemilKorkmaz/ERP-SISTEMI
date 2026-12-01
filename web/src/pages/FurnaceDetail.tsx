import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, type FurnaceDetail as Detail, type SeriesPoint } from "../api";
import { useAuth } from "../auth";
import { useLiveFeed } from "../liveContext";
import {
  formatAge,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatTime,
  formatTimeSeconds,
  kindLabel,
  severityLabel,
  statusLabel,
} from "../lib/format";
import {
  BurnerIcon,
  EmptyState,
  Gauge,
  SectionCard,
  StatusChip,
} from "../components/ui";

const METRICS = [
  { key: "temperature", label: "Sıcaklık", unit: "°C" },
  { key: "gas_flow", label: "Gaz debisi", unit: "m³/h" },
  { key: "gas_total_m3", label: "Gaz sayacı", unit: "m³" },
  { key: "energy_kwh", label: "Enerji", unit: "kWh" },
  { key: "setpoint_deviation", label: "Hedef sapması", unit: "°C" },
];

const RANGES = [
  { minutes: 60, label: "1 saat" },
  { minutes: 360, label: "6 saat" },
  { minutes: 1440, label: "24 saat" },
  { minutes: 4320, label: "3 gün" },
];

const EVENT_LABELS: Record<string, string> = {
  status_change: "Durum değişti",
  burner_change: "Brülör değişti",
  alarm_open: "Alarm açıldı",
  alarm_close: "Alarm kapandı",
  plan_target_change: "Plan hedefi",
};

export function FurnaceDetail() {
  const { code = "" } = useParams();
  const { canManage } = useAuth();
  const { liveByCode, connection, alarmEvents } = useLiveFeed();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [metric, setMetric] = useState("temperature");
  const [range, setRange] = useState(1440);
  const [series, setSeries] = useState<SeriesPoint[]>([]);
  const [seriesUnit, setSeriesUnit] = useState<string | null>(null);
  const [tab, setTab] = useState<"alarms" | "events" | "cycles" | "gateway">("alarms");
  const [error, setError] = useState<string | null>(null);
  const [planTarget, setPlanTarget] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    try {
      const data = await api.furnace(code);
      setDetail(data);
      setPlanTarget(
        data.plan_target_temperature !== null ? String(data.plan_target_temperature) : "",
      );
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fırın bilgisi alınamadı");
    }
  }, [code]);

  const loadSeries = useCallback(async () => {
    try {
      const data = await api.series(code, metric, range);
      setSeries(data.series);
      setSeriesUnit(data.unit);
    } catch {
      setSeries([]);
    }
  }, [code, metric, range]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail, alarmEvents]);

  useEffect(() => {
    const timer = window.setInterval(loadDetail, 60000);
    return () => window.clearInterval(timer);
  }, [loadDetail]);

  useEffect(() => {
    void loadSeries();
  }, [loadSeries]);

  const live = liveByCode[code] ?? detail?.live ?? null;

  useEffect(() => {
    if (metric !== "temperature" || !live?.ts || live.temperature === null) return;
    setSeries((current) => {
      const last = current[current.length - 1];
      if (last && new Date(live.ts as string).getTime() <= new Date(last.ts).getTime()) {
        return current;
      }
      return [
        ...current,
        { ts: live.ts as string, avg: live.temperature as number, min: live.temperature as number, max: live.temperature as number, count: 1 },
      ].slice(-3000);
    });
  }, [live?.ts, live?.temperature, metric]);

  const chartData = useMemo(
    () =>
      series.map((point) => ({
        ts: point.ts,
        label: formatTime(point.ts),
        value: point.avg,
      })),
    [series],
  );

  const activeMetric = METRICS.find((item) => item.key === metric);
  const deviation =
    live && live.temperature !== null && live.target_temperature !== null
      ? live.temperature - live.target_temperature
      : null;

  const saveTarget = async (event: FormEvent) => {
    event.preventDefault();
    if (!planTarget) return;
    setSaving(true);
    setSaveMessage(null);
    try {
      await api.updateFurnace(code, { target_temperature: Number(planTarget) });
      setSaveMessage("Plan hedefi kaydedildi (PLC'ye yazılmadı)");
      await loadDetail();
    } catch (err) {
      setSaveMessage(err instanceof Error ? err.message : "Kaydedilemedi");
    } finally {
      setSaving(false);
    }
  };

  if (error && !detail) {
    return (
      <div className="stack">
        <Link to="/" className="back-link">← Panele dön</Link>
        <EmptyState title="Fırın bulunamadı" hint={error} />
      </div>
    );
  }

  if (!detail || !live) {
    return <div className="skeleton tall" />;
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <Link to="/" className="back-link">← Panele dön</Link>
          <h1>{detail.name}</h1>
          <p className="page-sub">
            {kindLabel(detail.kind)} · {detail.code} · {detail.factory?.name ?? "Fabrika"} ·{" "}
            <span className={`conn conn-${connection}`}>{connection === "online" ? "canlı" : "bağlantı bekleniyor"}</span>
          </p>
        </div>
        <div className="page-head-actions">
          <StatusChip status={live.status} stale={live.stale} />
          {detail.gateway ? (
            <span className="muted-sm">
              Gateway: {detail.gateway.name} ({detail.gateway.online ? "çevrimiçi" : "çevrimdışı"})
            </span>
          ) : null}
        </div>
      </div>

      <div className="detail-top">
        <div className="detail-gauge panel">
          <Gauge value={live.temperature} target={live.target_temperature} unit={detail.unit} stale={live.stale} />
          <div className="detail-gauge-foot">
            <span className={`chip chip-${live.stale ? "danger" : "ok"} chip-sm`}>
              {live.stale ? `Veri gecikti · ${formatAge(live.age_seconds)}` : `Son veri ${formatAge(live.age_seconds)}`}
            </span>
            <span className="muted-sm">Kalite: {live.quality === "good" ? "iyi" : live.quality}</span>
          </div>
          {live.alarm_code ? <div className="detail-alarm-banner">Aktif alarm: {live.alarm_code}</div> : null}
        </div>

        <div className="detail-metrics">
          <MetricTile label="Hedef sıcaklık" value={formatNumber(live.target_temperature, 1)} unit="°C" />
          <MetricTile
            label="Hedef sapması"
            value={deviation === null ? "—" : `${deviation > 0 ? "+" : ""}${formatNumber(deviation, 1)}`}
            unit="°C"
            tone={deviation === null ? "muted" : Math.abs(deviation) <= 5 ? "ok" : Math.abs(deviation) <= 15 ? "warn" : "danger"}
          />
          <MetricTile
            label="Brülör"
            value={live.burner === null ? "—" : live.burner ? "Açık" : "Kapalı"}
            icon={<BurnerIcon on={live.burner} />}
          />
          <MetricTile label="Gaz debisi" value={formatNumber(live.gas_flow, 1)} unit="m³/h" />
          <MetricTile label="Bugünkü gaz" value={formatNumber(detail.today.gas_m3, 0)} unit="m³" />
          <MetricTile label="Bugünkü enerji" value={formatNumber(detail.today.energy_kwh, 0)} unit="kWh" />
          <MetricTile label="Bugün ort. sıcaklık" value={formatNumber(detail.today.avg_temperature, 1)} unit="°C" />
          <MetricTile label="Açık alarm" value={String(detail.active_alarms?.length ?? detail.open_alarm_count)} tone={(detail.open_alarm_count ?? 0) > 0 ? "danger" : "ok"} />
        </div>
      </div>

      <SectionCard
        title="Sıcaklık ve tüketim grafiği"
        subtitle="Geçmiş veriler veritabanından, yeni ölçümler WebSocket ile anlık eklenir."
        actions={
          <div className="chart-controls">
            <select value={metric} onChange={(event) => setMetric(event.target.value)}>
              {METRICS.map((item) => (
                <option key={item.key} value={item.key}>{item.label}</option>
              ))}
            </select>
            <select value={range} onChange={(event) => setRange(Number(event.target.value))}>
              {RANGES.map((item) => (
                <option key={item.minutes} value={item.minutes}>{item.label}</option>
              ))}
            </select>
          </div>
        }
      >
        {chartData.length < 2 ? (
          <EmptyState title="Bu aralıkta veri yok" hint="Gateway bağlandığında grafik dolmaya başlar." />
        ) : (
          <div className="chart-wrap">
            <ResponsiveContainer width="100%" height={320}>
              <AreaChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="tempFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#ff9f43" stopOpacity={0.45} />
                    <stop offset="100%" stopColor="#ff9f43" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#1f2a37" strokeDasharray="3 6" vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={{ fill: "#7f92a8", fontSize: 11 }}
                  axisLine={{ stroke: "#22303f" }}
                  tickLine={false}
                  minTickGap={40}
                />
                <YAxis
                  tick={{ fill: "#7f92a8", fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  width={52}
                  domain={["auto", "auto"]}
                  tickFormatter={(value: number) => formatNumber(value, 0)}
                />
                <Tooltip
                  contentStyle={{
                    background: "#0e141c",
                    border: "1px solid #24313f",
                    borderRadius: 10,
                    color: "#e8eef6",
                    fontSize: 12,
                  }}
                  labelStyle={{ color: "#8fa1b6" }}
                  formatter={(value: number) => [
                    `${formatNumber(value, 1)} ${seriesUnit ?? activeMetric?.unit ?? ""}`,
                    activeMetric?.label ?? metric,
                  ]}
                />
                {metric === "temperature" && live.target_temperature !== null ? (
                  <ReferenceLine
                    y={live.target_temperature}
                    stroke="#4ecdc4"
                    strokeDasharray="6 6"
                    label={{ value: "hedef", fill: "#4ecdc4", fontSize: 11, position: "insideTopRight" }}
                  />
                ) : null}
                <Area
                  type="monotone"
                  dataKey="value"
                  stroke="#ff9f43"
                  strokeWidth={2}
                  fill="url(#tempFill)"
                  isAnimationActive={false}
                  dot={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
        <div className="chart-foot">
          <span className="muted-sm">{series.length} nokta</span>
          <span className="muted-sm">
            {detail.gateway?.version ? `Gateway v${detail.gateway.version}` : ""}
          </span>
        </div>
      </SectionCard>

      <div className="detail-columns">
        <SectionCard
          title="Operasyon kayıtları"
          subtitle="Uyarılar, durum değişimleri ve üretim çevrimleri"
          className="span-2"
          actions={
            <div className="tab-group">
              {(
                [
                  ["alarms", "Alarmlar"],
                  ["events", "Olaylar"],
                  ["cycles", "Çevrimler"],
                  ["gateway", "Gateway"],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={tab === key ? "tab active" : "tab"}
                  onClick={() => setTab(key)}
                >
                  {label}
                </button>
              ))}
            </div>
          }
        >
          {tab === "alarms" ? (
            detail.alarms.length === 0 ? (
              <EmptyState title="Alarm kaydı yok" />
            ) : (
              <div className="list">
                {detail.alarms.map((alarm) => (
                  <div key={alarm.id} className="list-row">
                    <span className={`sev sev-${alarm.severity}`} />
                    <div className="list-main">
                      <div className="list-title">
                        {alarm.code}
                        <span className="list-sub"> · {alarm.message}</span>
                      </div>
                      <div className="list-meta">
                        {formatDateTime(alarm.started_at)}
                        {alarm.ended_at ? ` → ${formatDateTime(alarm.ended_at)}` : " · devam ediyor"}
                        {alarm.acknowledged_by ? ` · onaylayan: ${alarm.acknowledged_by}` : ""}
                      </div>
                    </div>
                    <span className={`chip chip-${alarm.severity === "critical" ? "danger" : "warn"} chip-sm`}>
                      {severityLabel(alarm.severity)}
                    </span>
                  </div>
                ))}
              </div>
            )
          ) : null}

          {tab === "events" ? (
            detail.events.length === 0 ? (
              <EmptyState title="Olay kaydı yok" />
            ) : (
              <div className="list">
                {detail.events.map((event) => (
                  <div key={event.id} className="list-row">
                    <span className="timeline-dot" />
                    <div className="list-main">
                      <div className="list-title">
                        {EVENT_LABELS[event.kind] ?? event.kind}
                        {event.value ? <span className="list-sub"> · {event.value}</span> : null}
                      </div>
                      <div className="list-meta">
                        {formatDateTime(event.ts)} · {event.detail}
                        {event.actor ? ` · ${event.actor}` : ""}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )
          ) : null}

          {tab === "cycles" ? (
            detail.cycles.length === 0 ? (
              <EmptyState title="Çevrim kaydı yok" />
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Çevrim</th>
                    <th>Başlangıç</th>
                    <th>Süre</th>
                    <th>Şarj</th>
                    <th>Ürün</th>
                    <th>Durum</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.cycles.map((cycle) => (
                    <tr key={cycle.id}>
                      <td>#{cycle.cycle_no}</td>
                      <td>{formatDateTime(cycle.started_at)}</td>
                      <td>{formatDuration(cycle.duration_minutes)}</td>
                      <td>{cycle.charge_kg ? `${formatNumber(cycle.charge_kg, 0)} kg` : "—"}</td>
                      <td>{cycle.product ?? "—"}</td>
                      <td>
                        <span className={`chip chip-${cycle.status === "running" ? "ok" : "muted"} chip-sm`}>
                          {cycle.status === "running" ? "Devam ediyor" : "Tamamlandı"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )
          ) : null}

          {tab === "gateway" ? (
            detail.gateway ? (
              <dl className="kv">
                <div><dt>Gateway</dt><dd>{detail.gateway.name} ({detail.gateway.gateway_id})</dd></div>
                <div><dt>Durum</dt><dd>{detail.gateway.online ? "Çevrimiçi" : "Çevrimdışı"}</dd></div>
                <div><dt>PLC</dt><dd>{detail.gateway.plc_ok ? "Bağlı" : "Bağlantı yok"}</dd></div>
                <div><dt>Yazılım</dt><dd>v{detail.gateway.version || "—"}</dd></div>
                <div><dt>Tampon</dt><dd>{detail.gateway.buffered_samples} kayıt</dd></div>
                <div><dt>Son görülme</dt><dd>{formatAge(detail.gateway.age_seconds)}</dd></div>
              </dl>
            ) : (
              <EmptyState title="Gateway bilgisi yok" />
            )
          ) : null}
        </SectionCard>

        <div className="side-stack">
          <SectionCard title="Son ölçüm" subtitle={statusLabel(live.status)}>
            <dl className="kv compact">
              <div><dt>Zaman</dt><dd>{live.ts ? formatTimeSeconds(live.ts) : "—"}</dd></div>
              <div><dt>Gaz sayacı</dt><dd>{formatNumber(live.gas_total_m3, 1)} m³</dd></div>
              <div><dt>Enerji sayacı</dt><dd>{formatNumber(live.energy_kwh, 1)} kWh</dd></div>
              <div><dt>Kalite</dt><dd>{live.quality}</dd></div>
            </dl>
          </SectionCard>

          <SectionCard title="Plan hedefi" subtitle="ERP tarafındaki üretim planı. PLC'ye yazılmaz.">
            {canManage ? (
              <form className="inline-form" onSubmit={saveTarget}>
                <input
                  type="number"
                  step="0.5"
                  min="0"
                  max="1500"
                  value={planTarget}
                  onChange={(event) => setPlanTarget(event.target.value)}
                  placeholder="Örn. 750"
                />
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving ? "Kaydediliyor…" : "Kaydet"}
                </button>
              </form>
            ) : (
              <p className="muted-sm">Hedef düzenleme için müdür veya yönetici yetkisi gerekir.</p>
            )}
            {saveMessage ? <div className="form-hint">{saveMessage}</div> : null}
            <p className="safety-note">
              Hatırlatma: fırın güvenliği (brülör, acil durdurma, aşırı sıcaklık koruması) PLC ve saha
              donanımında kalır. Bu alan yalnızca kayıt/plan amaçlıdır.
            </p>
          </SectionCard>
        </div>
      </div>

      <p className="footer-note">
        Veri akışı: PLC → Gateway → MQTT (QoS 1) → ERP API → PostgreSQL → WebSocket. Fırın {detail.code} ·
        son güncelleme {live.ts ? formatDateTime(live.ts) : "—"}
      </p>
    </div>
  );
}

function MetricTile({
  label,
  value,
  unit,
  tone = "default",
  icon,
}: {
  label: string;
  value: string;
  unit?: string;
  tone?: "default" | "ok" | "warn" | "danger" | "muted";
  icon?: React.ReactNode;
}) {
  return (
    <div className="metric-tile">
      <span className="metric-tile-label">{label}</span>
      <span className={`metric-tile-value tone-${tone}`}>
        {icon}
        {value}
        {unit ? <small>{unit}</small> : null}
      </span>
    </div>
  );
}
