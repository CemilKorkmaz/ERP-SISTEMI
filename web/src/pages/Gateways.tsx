import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type Gateway } from "../api";
import { useLiveFeed } from "../liveContext";
import { formatAge, formatDateTime } from "../lib/format";
import { EmptyState, SectionCard } from "../components/ui";

export function GatewaysPage() {
  const { gateways: liveGateways, connection } = useLiveFeed();
  const [rows, setRows] = useState<Gateway[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setRows(await api.gateways());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gateway listesi alınamadı");
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(load, 15000);
    return () => window.clearInterval(timer);
  }, [load]);

  const gateways = useMemo(
    () => rows.map((row) => liveGateways[row.gateway_id] ?? row),
    [rows, liveGateways],
  );

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Saha Gateway'leri</h1>
          <p className="page-sub">
            Fabrika bilgisayarında çalışan ajanların MQTT bağlantısı, PLC sağlığı ve yerel tamponu
          </p>
        </div>
        <div className="page-head-actions">
          <span className={`conn conn-${connection}`}>{connection === "online" ? "canlı" : "bağlantı bekleniyor"}</span>
          <button type="button" className="btn btn-ghost" onClick={() => void load()}>
            Yenile
          </button>
        </div>
      </div>

      {error ? <EmptyState title="Liste alınamadı" hint={error} /> : null}

      {gateways.length === 0 && !error ? (
        <EmptyState
          title="Kayıtlı gateway yok"
          hint="Gateway, erp/v1/<fabrika>/gateway/<id>/status topic'ine retained mesaj yayınladığında burada görünür."
        />
      ) : null}

      <div className="gateway-grid">
        {gateways.map((gateway) => (
          <div key={gateway.gateway_id} className="panel gateway-card">
            <div className="gateway-card-head">
              <div>
                <div className="gateway-name">{gateway.name || gateway.gateway_id}</div>
                <div className="gateway-code">{gateway.gateway_id}</div>
              </div>
              <span className={`chip ${gateway.online ? "chip-ok" : "chip-danger"} chip-sm`}>
                <span className="dot" /> {gateway.online ? "Çevrimiçi" : "Çevrimdışı"}
              </span>
            </div>

            <dl className="kv compact">
              <div><dt>Fabrika</dt><dd>{gateway.factory?.name ?? "—"}</dd></div>
              <div><dt>Yazılım</dt><dd>{gateway.version ? `v${gateway.version}` : "—"}</dd></div>
              <div><dt>PLC durumu</dt><dd>{gateway.plc_ok ? "Bağlı" : "Bağlantı yok"}</dd></div>
              <div><dt>Yerel tampon</dt><dd>{gateway.buffered_samples} kayıt</dd></div>
              <div><dt>Son görülme</dt><dd>{formatAge(gateway.age_seconds)}</dd></div>
              <div><dt>Son mesaj</dt><dd>{formatDateTime(gateway.last_seen)}</dd></div>
            </dl>

            {gateway.buffered_samples > 0 ? (
              <div className="gateway-warning">
                Bağlantı kesildiğinde biriken veriler, bağlantı gelince sırayla gönderilir. Şu an{" "}
                {gateway.buffered_samples} kayıt bekliyor.
              </div>
            ) : (
              <div className="gateway-ok">Tampon boş — tüm veriler buluta ulaştı.</div>
            )}
          </div>
        ))}
      </div>

      <SectionCard title="Nasıl çalışır?" subtitle="Saha tarafı mimarisi">
        <div className="flow">
          <div className="flow-step">
            <span className="flow-icon">⚙</span>
            <strong>PLC</strong>
            <span>OPC UA / Modbus TCP · yalnızca okuma</span>
          </div>
          <div className="flow-arrow">→</div>
          <div className="flow-step">
            <span className="flow-icon">🖥</span>
            <strong>Gateway</strong>
            <span>Yerel SQLite tampon · QoS 1 yayın</span>
          </div>
          <div className="flow-arrow">→</div>
          <div className="flow-step">
            <span className="flow-icon">☁</span>
            <strong>MQTT Broker</strong>
            <span>EMQX / Mosquitto · LWT ile canlılık</span>
          </div>
          <div className="flow-arrow">→</div>
          <div className="flow-step">
            <span className="flow-icon">▤</span>
            <strong>ERP</strong>
            <span>FastAPI + PostgreSQL + WebSocket</span>
          </div>
        </div>
        <p className="safety-note">
          İnternet kesildiğinde gateway PLC'den okumaya devam eder, veriyi diskte biriktirir ve
          bağlantı gelince geçmişi de gönderir. Böylece grafiklerde veri boşluğu oluşmaz.
        </p>
      </SectionCard>
    </div>
  );
}
