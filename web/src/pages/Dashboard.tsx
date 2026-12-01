import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Furnace, type Overview } from "../api";
import { useLiveFeed } from "../liveContext";
import {
  formatAge,
  formatNumber,
  formatTime,
  kindLabel,
} from "../lib/format";
import {
  BurnerIcon,
  ConnectionPill,
  EmptyState,
  Gauge,
  KpiCard,
  SectionCard,
  Sparkline,
  StatusChip,
} from "../components/ui";

const RUNNING = new Set(["heating", "holding", "melting", "soaking", "tapping"]);

export function Dashboard() {
  const { liveByCode, alarms, gateways: liveGateways, connection } = useLiveFeed();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [sparklines, setSparklines] = useState<Record<string, number[]>>({});
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api.overview();
      setOverview(data);
      setUpdatedAt(new Date());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Veriler alınamadı");
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 60000);
    return () => window.clearInterval(timer);
  }, [load]);

  useEffect(() => {
    if (!overview) return;
    let cancelled = false;
    const fetchSparklines = async () => {
      const entries = await Promise.all(
        overview.furnaces.map(async (furnace) => {
          try {
            const series = await api.series(furnace.code, "temperature", 30);
            return [furnace.code, series.series.map((point) => point.avg)] as const;
          } catch {
            return [furnace.code, [] as number[]] as const;
          }
        }),
      );
      if (!cancelled) setSparklines(Object.fromEntries(entries));
    };
    void fetchSparklines();
    return () => {
      cancelled = true;
    };
  }, [overview?.furnaces.length]);

  const furnaces = useMemo<Furnace[]>(() => {
    if (!overview) return [];
    return overview.furnaces.map((furnace) => ({
      ...furnace,
      live: liveByCode[furnace.code] ?? furnace.live,
    }));
  }, [overview, liveByCode]);

  const gateways = useMemo(() => {
    if (!overview) return [];
    return overview.gateways.map((gateway) => liveGateways[gateway.gateway_id] ?? gateway);
  }, [overview, liveGateways]);

  const kpis = useMemo(() => {
    if (!overview) return null;
    const fresh = furnaces.filter((furnace) => !furnace.live.stale);
    const running = fresh.filter((furnace) => RUNNING.has(furnace.live.status)).length;
    const temps = fresh
      .map((furnace) => furnace.live.temperature)
      .filter((value): value is number => value !== null);
    const openAlarms = alarms.length
      ? alarms.filter((alarm) => alarm.is_open).length
      : overview.kpis.open_alarms;
    return {
      ...overview.kpis,
      running,
      open_alarms: openAlarms,
      avg_temperature: temps.length
        ? temps.reduce((sum, value) => sum + value, 0) / temps.length
        : null,
      stale: furnaces.length - Math.min(fresh.length, furnaces.length),
      gateways_online: gateways.filter((gateway) => gateway.online).length,
      gateways_total: gateways.length,
    };
  }, [overview, furnaces, alarms, gateways]);

  if (error && !overview) {
    return <EmptyState title="Sunucuya ulaşılamadı" hint={error} />;
  }

  if (!overview || !kpis) {
    return <div className="skeleton-grid">{[0, 1, 2, 3].map((key) => <div key={key} className="skeleton" />)}</div>;
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Kontrol Paneli</h1>
          <p className="page-sub">
            {overview.factories[0]?.name ?? "Fabrika"} · {furnaces.length} fırın · canlı telemetri
          </p>
        </div>
        <div className="page-head-actions">
          <ConnectionPill state={connection} />
          <span className="muted-sm">
            {updatedAt ? `Güncellendi ${formatTime(updatedAt.toISOString())}` : ""}
          </span>
          <button type="button" className="btn btn-ghost" onClick={() => void load()}>
            Yenile
          </button>
        </div>
      </div>

      <div className="kpi-grid">
        <KpiCard
          label="Çalışan fırın"
          value={`${kpis.running}/${kpis.furnace_total}`}
          hint={kpis.stale > 0 ? `${kpis.stale} fırından veri gecikiyor` : "Tüm fırınlar canlı"}
          tone="ok"
        />
        <KpiCard
          label="Ortalama sıcaklık"
          value={formatNumber(kpis.avg_temperature, 1)}
          unit="°C"
          hint="Canlı ölçüm ortalaması"
          tone="warm"
        />
        <KpiCard
          label="Açık alarm"
          value={String(kpis.open_alarms)}
          hint={kpis.open_alarms > 0 ? "Müdahale gerekiyor" : "Alarm yok"}
          tone={kpis.open_alarms > 0 ? "danger" : "ok"}
        />
        <KpiCard
          label="Bugünkü gaz"
          value={formatNumber(kpis.today_gas_m3, 0)}
          unit="m³"
          hint={`${formatNumber(kpis.today_energy_kwh, 0)} kWh enerji`}
        />
        <KpiCard
          label="Saha bağlantısı"
          value={`${kpis.gateways_online}/${kpis.gateways_total}`}
          hint="Gateway çevrimiçi"
          tone={kpis.gateways_online === kpis.gateways_total ? "ok" : "danger"}
        />
      </div>

      <SectionCard
        title="Fırınlar"
        subtitle="Karta tıklayarak sıcaklık grafiği, alarm geçmişi ve üretim çevrimlerini görün."
      >
        {furnaces.length === 0 ? (
          <EmptyState title="Henüz fırın tanımlı değil" hint="Gateway bağlandığında otomatik görünür." />
        ) : (
          <div className="furnace-grid">
            {furnaces.map((furnace) => (
              <FurnaceCard key={furnace.code} furnace={furnace} spark={sparklines[furnace.code]} />
            ))}
          </div>
        )}
      </SectionCard>

      <SectionCard
        title="Saha gateway'leri"
        subtitle="Fabrika bilgisayarının bulut bağlantısı ve yerel tampon durumu."
      >
        <div className="gateway-strip">
          {gateways.length === 0 ? (
            <EmptyState title="Gateway kaydı yok" hint="Gateway status topic'ine mesaj yayınladığında oluşur." />
          ) : (
            gateways.map((gateway) => (
              <div key={gateway.gateway_id} className="gateway-row">
                <span className={`status-dot ${gateway.online ? "on" : "off"}`} />
                <div className="gateway-main">
                  <div className="gateway-name">{gateway.name || gateway.gateway_id}</div>
                  <div className="gateway-meta">
                    {gateway.online ? "Çevrimiçi" : "Çevrimdışı"} · son görülme{" "}
                    {formatAge(gateway.age_seconds)} · tampon {gateway.buffered_samples}
                  </div>
                </div>
                <Link to="/gateway" className="btn btn-ghost btn-sm">
                  Detay
                </Link>
              </div>
            ))
          )}
        </div>
      </SectionCard>
    </div>
  );
}

function FurnaceCard({ furnace, spark }: { furnace: Furnace; spark?: number[] }) {
  const { live } = furnace;
  const deviation =
    live.temperature !== null && live.target_temperature !== null
      ? live.temperature - live.target_temperature
      : null;
  const deviationTone =
    deviation === null ? "muted" : Math.abs(deviation) <= 5 ? "ok" : Math.abs(deviation) <= 15 ? "warn" : "danger";

  return (
    <Link to={`/firin/${furnace.code}`} className={`furnace-card ${live.stale ? "stale" : ""}`}>
      <div className="furnace-head">
        <div>
          <div className="furnace-name">{furnace.name}</div>
          <div className="furnace-code">
            {kindLabel(furnace.kind)} · {furnace.code}
          </div>
        </div>
        <StatusChip status={live.status} stale={live.stale} small />
      </div>

      <div className="furnace-body">
        <Gauge value={live.temperature} target={live.target_temperature} unit={furnace.unit} stale={live.stale} />
        <div className="furnace-metrics">
          <div className="metric-line">
            <span className="metric-label">Hedef</span>
            <span className="metric-value">{formatNumber(live.target_temperature, 0)} °C</span>
          </div>
          <div className="metric-line">
            <span className="metric-label">Sapma</span>
            <span className={`metric-value tone-${deviationTone}`}>
              {deviation === null ? "—" : `${deviation > 0 ? "+" : ""}${formatNumber(deviation, 1)} °C`}
            </span>
          </div>
          <div className="metric-line">
            <span className="metric-label">Brülör</span>
            <span className="metric-value metric-inline">
              <BurnerIcon on={live.burner} />
              {live.burner === null ? "—" : live.burner ? "Açık" : "Kapalı"}
            </span>
          </div>
          <div className="metric-line">
            <span className="metric-label">Gaz debisi</span>
            <span className="metric-value">{formatNumber(live.gas_flow, 1)} m³/h</span>
          </div>
          <div className="metric-line">
            <span className="metric-label">Bugün</span>
            <span className="metric-value">{formatNumber(furnace.today.gas_m3, 0)} m³</span>
          </div>
        </div>
      </div>

      <div className="furnace-spark">
        <Sparkline values={spark ?? []} tone="warm" />
        <span className="spark-label">son 30 dk</span>
      </div>

      <div className="furnace-foot">
        <span className="muted-sm">
          {live.stale ? `Son veri ${formatAge(live.age_seconds)}` : "Canlı"}
        </span>
        {furnace.open_alarm_count > 0 ? (
          <span className="chip chip-danger chip-sm">{furnace.open_alarm_count} alarm</span>
        ) : null}
        <span className="link-hint">Detay →</span>
      </div>
    </Link>
  );
}
