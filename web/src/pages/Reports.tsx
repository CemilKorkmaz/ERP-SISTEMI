import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, type DailyReport } from "../api";
import { formatDate, formatNumber } from "../lib/format";
import { EmptyState, KpiCard, SectionCard } from "../components/ui";

const COLORS = ["#ff9f43", "#4ecdc4", "#8b7bff", "#ffd166"];

export function ReportsPage() {
  const [days, setDays] = useState(7);
  const [report, setReport] = useState<DailyReport | null>(null);
  const [metric, setMetric] = useState<"gas_m3" | "energy_kwh">("gas_m3");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .report(days)
      .then((data) => {
        if (!cancelled) {
          setReport(data);
          setError(null);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Rapor alınamadı");
      });
    return () => {
      cancelled = true;
    };
  }, [days]);

  const furnaces = useMemo(() => report?.days.at(-1)?.furnaces.map((row) => row.code) ?? [], [report]);

  const chartData = useMemo(() => {
    if (!report) return [];
    return report.days.map((day) => {
      const row: Record<string, string | number> = { date: formatDate(day.date) };
      for (const furnace of day.furnaces) {
        row[furnace.code] = furnace[metric] ?? 0;
      }
      return row;
    });
  }, [report, metric]);

  const label = metric === "gas_m3" ? "Doğal gaz (m³)" : "Enerji (kWh)";

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Raporlar</h1>
          <p className="page-sub">Günlük tüketim ve sıcaklık özetleri · yerel saat (Europe/Istanbul)</p>
        </div>
        <div className="page-head-actions">
          <select value={days} onChange={(event) => setDays(Number(event.target.value))}>
            <option value={7}>Son 7 gün</option>
            <option value={14}>Son 14 gün</option>
            <option value={30}>Son 30 gün</option>
          </select>
        </div>
      </div>

      {error ? <EmptyState title="Rapor alınamadı" hint={error} /> : null}

      {report ? (
        <div className="kpi-grid">
          <KpiCard
            label={`Toplam gaz (${days} gün)`}
            value={formatNumber(report.totals.gas_m3, 0)}
            unit="m³"
            tone="warm"
          />
          <KpiCard
            label="Toplam enerji"
            value={formatNumber(report.totals.energy_kwh, 0)}
            unit="kWh"
          />
          <KpiCard
            label="Ortalama sıcaklık"
            value={formatNumber(report.totals.avg_temperature, 1)}
            unit="°C"
            hint="Fırın ortalamalarının ortalaması"
          />
          <KpiCard label="Fırın sayısı" value={String(report.furnace_count)} hint="Rapora dahil" />
        </div>
      ) : null}

      <SectionCard
        title="Günlük tüketim"
        subtitle="Sayaç farklarından hesaplanır; sayaç sıfırlanması veriyi bozmaz."
        actions={
          <div className="tab-group">
            <button
              type="button"
              className={metric === "gas_m3" ? "tab active" : "tab"}
              onClick={() => setMetric("gas_m3")}
            >
              Gaz
            </button>
            <button
              type="button"
              className={metric === "energy_kwh" ? "tab active" : "tab"}
              onClick={() => setMetric("energy_kwh")}
            >
              Enerji
            </button>
          </div>
        }
      >
        {chartData.length === 0 ? (
          <EmptyState title="Rapor verisi yok" />
        ) : (
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="#1f2a37" strokeDasharray="3 6" vertical={false} />
              <XAxis dataKey="date" tick={{ fill: "#7f92a8", fontSize: 11 }} axisLine={{ stroke: "#22303f" }} tickLine={false} />
              <YAxis
                tick={{ fill: "#7f92a8", fontSize: 11 }}
                axisLine={false}
                tickLine={false}
                width={56}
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
                formatter={(value: number, name: string) => [
                  `${formatNumber(value, 1)} ${metric === "gas_m3" ? "m³" : "kWh"}`,
                  name,
                ]}
              />
              <Legend wrapperStyle={{ fontSize: 12, color: "#8fa1b6" }} />
              {furnaces.map((code, index) => (
                <Bar
                  key={code}
                  dataKey={code}
                  name={code}
                  stackId="a"
                  fill={COLORS[index % COLORS.length]}
                  radius={index === furnaces.length - 1 ? [6, 6, 0, 0] : [0, 0, 0, 0]}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        )}
      </SectionCard>

      <SectionCard title="Günlük tablo" subtitle={label}>
        {!report || report.days.length === 0 ? (
          <EmptyState title="Kayıt yok" />
        ) : (
          <div className="table-scroll">
            <table className="table">
              <thead>
                <tr>
                  <th>Tarih</th>
                  {furnaces.map((code) => (
                    <th key={code}>{code} gaz (m³)</th>
                  ))}
                  {furnaces.map((code) => (
                    <th key={`${code}-temp`}>{code} ort. °C</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[...report.days].reverse().map((day) => (
                  <tr key={day.date}>
                    <td>{formatDate(day.date)}</td>
                    {day.furnaces.map((row) => (
                      <td key={`${day.date}-${row.code}-gas`}>{formatNumber(row.gas_m3, 1)}</td>
                    ))}
                    {day.furnaces.map((row) => (
                      <td key={`${day.date}-${row.code}-temp`}>{formatNumber(row.avg_temperature, 1)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
    </div>
  );
}
