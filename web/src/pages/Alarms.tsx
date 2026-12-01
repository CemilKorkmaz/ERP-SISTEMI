import { useCallback, useEffect, useState } from "react";
import { api, type Alarm } from "../api";
import { useAuth } from "../auth";
import { useLiveFeed } from "../liveContext";
import { formatDateTime, severityLabel } from "../lib/format";
import { EmptyState, SectionCard } from "../components/ui";

export function AlarmsPage() {
  const { alarmEvents, alarms: liveAlarms } = useLiveFeed();
  const { user } = useAuth();
  const [openOnly, setOpenOnly] = useState(true);
  const [alarms, setAlarms] = useState<Alarm[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api.alarms(openOnly);
      setAlarms(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Alarmlar alınamadı");
    }
  }, [openOnly]);

  useEffect(() => {
    void load();
  }, [load, alarmEvents]);

  useEffect(() => {
    const timer = window.setInterval(load, 30000);
    return () => window.clearInterval(timer);
  }, [load]);

  const acknowledge = async (id: number) => {
    setBusyId(id);
    try {
      await api.ackAlarm(id);
      await load();
    } finally {
      setBusyId(null);
    }
  };

  const openCount = liveAlarms.filter((alarm) => alarm.is_open).length;

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Alarmlar</h1>
          <p className="page-sub">
            {openCount > 0 ? `${openCount} açık alarm var` : "Şu anda açık alarm yok"} · son 200 kayıt
          </p>
        </div>
        <div className="page-head-actions">
          <div className="tab-group">
            <button type="button" className={openOnly ? "tab active" : "tab"} onClick={() => setOpenOnly(true)}>
              Açık
            </button>
            <button type="button" className={!openOnly ? "tab active" : "tab"} onClick={() => setOpenOnly(false)}>
              Tümü
            </button>
          </div>
          <button type="button" className="btn btn-ghost" onClick={() => void load()}>
            Yenile
          </button>
        </div>
      </div>

      <SectionCard title="Alarm kayıtları" subtitle="Gateway'in bildirdiği aktif alarmlar otomatik kapanır.">
        {error ? <EmptyState title="Liste alınamadı" hint={error} /> : null}
        {!error && alarms.length === 0 ? (
          <EmptyState title={openOnly ? "Açık alarm yok" : "Alarm kaydı yok"} hint="Fırınlar normal aralıkta çalışıyor." />
        ) : null}
        {alarms.length > 0 ? (
          <table className="table">
            <thead>
              <tr>
                <th>Önem</th>
                <th>Fırın</th>
                <th>Kod</th>
                <th>Açıklama</th>
                <th>Başlangıç</th>
                <th>Durum</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {alarms.map((alarm) => (
                <tr key={alarm.id}>
                  <td>
                    <span className={`chip chip-${alarm.severity === "critical" ? "danger" : alarm.severity === "warning" ? "warn" : "muted"} chip-sm`}>
                      {severityLabel(alarm.severity)}
                    </span>
                  </td>
                  <td>{alarm.furnace?.code ?? "—"}</td>
                  <td><code>{alarm.code}</code></td>
                  <td className="cell-wrap">{alarm.message}</td>
                  <td>{formatDateTime(alarm.started_at)}</td>
                  <td>
                    {alarm.is_open ? (
                      <span className="chip chip-danger chip-sm">Açık</span>
                    ) : (
                      <span className="chip chip-muted chip-sm">Kapandı</span>
                    )}
                  </td>
                  <td className="cell-right">
                    {alarm.is_open && !alarm.acknowledged_at && user ? (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        disabled={busyId === alarm.id}
                        onClick={() => void acknowledge(alarm.id)}
                      >
                        {busyId === alarm.id ? "…" : "Onayla"}
                      </button>
                    ) : alarm.acknowledged_by ? (
                      <span className="muted-sm">{alarm.acknowledged_by}</span>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </SectionCard>
    </div>
  );
}
