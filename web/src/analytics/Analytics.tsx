/* eslint-disable @typescript-eslint/no-explicit-any */
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { FileDown, FileSpreadsheet, Printer } from "lucide-react";
import { API_BASE, api, authHeaders, fmtDate } from "../api";
import { AreaFilter, useAreaParams, type Area } from "../components/AreaFilter";
import { useAsync, usePageTitle } from "../components/Bits";
import { PageState, TableRegion } from "../components/PageState";
import { Segmented } from "../components/Segmented";
import "./analytics.css";

type Row = {
  period: string; start: string; satellite: number; citizen: number; new_incidents: number; confirmed: number; dismissed: number;
  reports: number; median_days: number | null; looks: number; clear: number; clear_look_pct: number | null;
};
type Data = {
  granularity: "week" | "month"; from: string; to: string; scope: string; filters: Record<string, string>;
  totals: { new_incidents: number; satellite: number; citizen: number; confirmed: number; dismissed: number; reports: number; median_days: number | null; clear_look_pct: number | null; open_now: number };
  series: Row[]; by_district: { name: string; n: number }[]; by_change: { name: string; n: number }[]; by_state: { name: string; n: number }[];
  by_channel: { name: string; n: number }[]; top_locations: { id: number; name: string; district: string; n: number }[];
};
type Series = { key: keyof Row; label: string; colour: string };

const iso = (d: Date) => d.toISOString().slice(0, 10);
const RANGES = { "13w": { g: "week", weeks: 13 }, "26w": { g: "week", weeks: 26 }, "6m": { g: "month", months: 6 }, "12m": { g: "month", months: 12 } } as const;
type RangeKey = keyof typeof RANGES | "custom";

function rangeDates(key: Exclude<RangeKey, "custom">): { start: string; end: string } {
  const end = new Date();
  const r = RANGES[key];
  const start = new Date(end);
  if ("weeks" in r) start.setUTCDate(start.getUTCDate() - 7 * (r.weeks - 1));
  else { start.setUTCDate(1); start.setUTCMonth(start.getUTCMonth() - (r.months - 1)); }
  return { start: iso(start), end: iso(end) };
}

/** Stacked or single columns, one per week or month, on one axis; hover or focus a column for its values. */
function ColumnChart({ title, rows, series, unit, testId, measure = false }: { title: string; rows: Row[]; series: Series[]; unit?: string; testId: string; measure?: boolean }) {
  const { t } = useTranslation();
  const [table, setTable] = useState(false);
  const [hover, setHover] = useState<number | null>(null);
  const W = 640, H = 220, L = 36, R = 8, T = 16, B = 26;
  const value = (r: Row, k: keyof Row) => (typeof r[k] === "number" ? (r[k] as number) : 0);
  const totals = rows.map((r) => series.reduce((a, s) => a + value(r, s.key), 0));
  const raw = Math.max(1, ...totals);
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].find((s) => s * 4 >= raw) ?? Math.ceil(raw / 4);
  const ymax = step * 4;
  const pw = W - L - R, ph = H - T - B;
  const slot = pw / Math.max(1, rows.length);
  const bw = Math.max(4, Math.min(26, slot * 0.6));
  const y = (v: number) => T + ph - (ph * v) / ymax;
  const every = Math.max(1, Math.ceil(rows.length / 10));
  // A count of 0 is "nothing happened"; a measured 0 (a median of 0 days) is data.
  const anyData = rows.some((r) => series.some((s) => typeof r[s.key] === "number" && ((r[s.key] as number) > 0 || measure)));
  const fmt = (v: number | null) => (v == null ? "–" : `${v}${unit ?? ""}`);
  return (
    <section className="panel chart-card" data-testid={testId}>
      <div className="chart-head">
        <h2 className="title-s">{title}</h2>
        <button type="button" className="btn quiet sm" aria-expanded={table} onClick={() => setTable((v) => !v)}>{table ? t("analytics.as_chart") : t("analytics.as_table")}</button>
      </div>
      {series.length > 1 && (
        <div className="chart-legend">{series.map((s) => <span key={String(s.key)}><i style={{ background: s.colour }} />{s.label}</span>)}</div>
      )}
      {table ? (
        <TableRegion label={title}>
          <table className="grid compact">
            <thead><tr><th>{t("analytics.period")}</th>{series.map((s) => <th key={String(s.key)} className="num">{s.label}</th>)}</tr></thead>
            <tbody>{rows.map((r) => <tr key={r.period}><td className="mono">{r.period}</td>{series.map((s) => <td key={String(s.key)} className="num">{fmt(r[s.key] as number | null)}</td>)}</tr>)}</tbody>
          </table>
        </TableRegion>
      ) : !anyData ? (
        <p className="chart-empty">{t("analytics.nothing")}</p>
      ) : (
        <div className="chart-wrap" onMouseLeave={() => setHover(null)}>
          <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}: ${rows.map((r, i) => `${r.period} ${totals[i]}`).join(", ")}`}>
            {[0, 1, 2, 3, 4].map((i) => (
              <g key={i}>
                <line className={i === 0 ? "chart-axis-line" : "chart-grid-line"} x1={L} x2={W - R} y1={y(step * i)} y2={y(step * i)} />
                <text className="chart-tick" x={L - 6} y={y(step * i) + 3} textAnchor="end">{(step * i).toLocaleString("en-IN")}</text>
              </g>
            ))}
            {rows.map((r, i) => {
              const x = L + i * slot + (slot - bw) / 2;
              let base = 0;
              const parts = series.map((s) => ({ s, v: value(r, s.key) })).filter((p) => p.v > 0);
              return (
                <g key={r.period}>
                  {parts.map((p, j) => {
                    const y1 = y(base + p.v), y0 = y(base);
                    base += p.v;
                    const h = Math.max(0, y0 - y1 - (j === 0 ? 0 : 2)); // a 2px surface gap between stacked parts
                    const last = j === parts.length - 1;
                    const rr = last ? Math.min(4, bw / 2, h / 2) : 0;
                    const d = `M${x},${y1 + h} V${y1 + rr} Q${x},${y1} ${x + rr},${y1} H${x + bw - rr} Q${x + bw},${y1} ${x + bw},${y1 + rr} V${y1 + h} Z`;
                    return <path key={String(p.s.key)} d={d} fill={p.s.colour} opacity={hover === null || hover === i ? 1 : 0.45} />;
                  })}
                  {(totals[i] > 0 || (measure && typeof r[series[0].key] === "number")) && (rows.length <= 16 || hover === i) && <text className="chart-value" x={x + bw / 2} y={y(totals[i]) - 4} textAnchor="middle">{totals[i]}</text>}
                  {i % every === 0 && <text className="chart-tick" x={L + i * slot + slot / 2} y={H - 8} textAnchor="middle">{r.period.replace(/^\d{4}-/, "")}</text>}
                  <rect className="chart-hit" x={L + i * slot} y={T} width={slot} height={ph} tabIndex={0} aria-label={`${r.period}: ${series.map((s) => `${s.label} ${fmt(r[s.key] as number | null)}`).join(", ")}`}
                    onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} />
                </g>
              );
            })}
          </svg>
          {hover !== null && (
            <div className="chart-tip" style={{ left: `${((L + hover * slot + slot / 2) / W) * 100}%`, top: `${(Math.max(T, y(totals[hover])) / H) * 100}%` }} role="status">
              <b>{rows[hover].period}</b>
              {series.map((s) => (
                <div key={String(s.key)}><i style={{ background: s.colour }} /><span>{s.label}</span><strong>{fmt(rows[hover][s.key] as number | null)}</strong></div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

/** A sorted list of single-series bars, the value at each tip. */
function BarList({ title, rows, label, testId }: { title: string; rows: { name: string; n: number }[]; label: (n: string) => string; testId: string }) {
  const { t } = useTranslation();
  const max = Math.max(1, ...rows.map((r) => r.n));
  return (
    <section className="panel chart-card" data-testid={testId}>
      <h2 className="title-s">{title}</h2>
      {rows.length === 0 ? <p className="chart-empty">{t("analytics.nothing")}</p> : (
        <ol className="bar-list">
          {rows.map((r) => (
            <li key={r.name}>
              <span className="bar-name" title={label(r.name)}>{label(r.name)}</span>
              <span className="bar-track"><span className="bar-fill" style={{ width: `${(100 * r.n) / max}%` }} /><b>{r.n}</b></span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

/** Analysis and reports (D-075): weekly or monthly figures, filtered, with charts, tables and downloadable reports. */
export function Analytics() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  usePageTitle(t("analytics.title"));
  const [params, setParams] = useSearchParams();
  const [area, setArea] = useAreaParams();
  const range = (params.get("range") as RangeKey) || "13w";
  const preset = range !== "custom" ? rangeDates(range in RANGES ? (range as Exclude<RangeKey, "custom">) : "13w") : null;
  const granularity = (params.get("g") === "month" ? "month" : params.get("g") === "week" ? "week" : range in RANGES ? RANGES[range as keyof typeof RANGES].g : "week") as "week" | "month";
  const start = preset?.start ?? params.get("start") ?? rangeDates("13w").start;
  const end = preset?.end ?? params.get("end") ?? iso(new Date());
  const land = params.get("land") === "lakes" || params.get("land") === "lands" ? params.get("land")! : "";
  const set = (changes: Record<string, string | null>) =>
    setParams((prev) => {
      const q = new URLSearchParams(prev);
      Object.entries(changes).forEach(([k, v]) => (v ? q.set(k, v) : q.delete(k)));
      return q;
    }, { replace: true });

  const query = useMemo(() => {
    const q = new URLSearchParams({ granularity, start, end });
    (["district", "mandal", "village"] as const).forEach((k) => area[k] && q.set(k, area[k]));
    if (land) q.set("land", land);
    return q.toString();
  }, [granularity, start, end, area.district, area.mandal, area.village, land]); // eslint-disable-line react-hooks/exhaustive-deps
  const { data, error, status, loading, reload } = useAsync(() => api<Data>(`/analytics?${query}`), [query]);
  const assets = useAsync(() => api<{ features: any[] }>("/assets"), []);
  const places = useMemo(() => (assets.data?.features ?? []).map((f) => f.properties), [assets.data]);
  const [busy, setBusy] = useState<string | null>(null);

  const download = async (fmt: "pdf" | "csv") => {
    setBusy(fmt);
    try {
      const res = await fetch(`${API_BASE}/analytics/report.${fmt}?${query}`, { headers: authHeaders() });
      if (!res.ok) throw new Error(await res.text());
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url;
      if (fmt === "csv") a.download = `geoguard-report-${start}-to-${end}-${granularity}.csv`;
      else a.target = "_blank";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } finally {
      setBusy(null);
    }
  };

  const colour = (v: string) => `var(--series-${v})`;
  const incidentSeries: Series[] = [
    { key: "satellite", label: t("analytics.s.satellite"), colour: colour("satellite") },
    { key: "citizen", label: t("analytics.s.citizen"), colour: colour("citizen") },
  ];
  const decisionSeries: Series[] = [
    { key: "confirmed", label: t("analytics.s.confirmed"), colour: colour("confirmed") },
    { key: "dismissed", label: t("analytics.s.dismissed"), colour: colour("dismissed") },
  ];
  const tot = data?.totals;
  const by = t(`analytics.by_${granularity}`);

  return (
    <div className="page analytics" data-testid="analytics">
      <div className="page-head">
        <div>
          <h1>{t("analytics.title")}</h1>
          <p className="muted">{t("analytics.lede")}</p>
        </div>
        <div className="analytics-actions">
          <button className="btn" disabled={!data || busy !== null} onClick={() => void download("pdf")} data-testid="report-pdf"><FileDown aria-hidden="true" />{t("analytics.pdf")}</button>
          <button className="btn secondary" disabled={!data || busy !== null} onClick={() => void download("csv")} data-testid="report-csv"><FileSpreadsheet aria-hidden="true" />{t("analytics.csv")}</button>
          <button className="btn secondary" onClick={() => window.print()}><Printer aria-hidden="true" />{t("analytics.print")}</button>
        </div>
      </div>

      <div className="analytics-filters" role="search" aria-label={t("analytics.filters")}>
        <label className="field">{t("analytics.range")}
          <select value={range} onChange={(e) => {
            const v = e.target.value as RangeKey;
            set(v === "custom" ? { range: "custom", start, end } : { range: v, start: null, end: null, g: null });
          }} data-testid="analytics-range">
            {(["13w", "26w", "6m", "12m", "custom"] as const).map((k) => <option key={k} value={k}>{t(`analytics.ranges.${k}`)}</option>)}
          </select>
        </label>
        {range === "custom" && (
          <>
            <label className="field">{t("analytics.from")}<input type="date" value={start} max={end} onChange={(e) => set({ start: e.target.value })} /></label>
            <label className="field">{t("analytics.to")}<input type="date" value={end} min={start} max={iso(new Date())} onChange={(e) => set({ end: e.target.value })} /></label>
          </>
        )}
        <Segmented label={t("analytics.granularity")} value={granularity} onChange={(g) => set({ g })}
          options={[{ value: "week", label: t("analytics.weekly"), testId: "analytics-week" }, { value: "month", label: t("analytics.monthly"), testId: "analytics-month" }]} />
        <AreaFilter places={places} value={area} onChange={(a: Area) => setArea(a)} testId="analytics-area" />
        <Segmented label={t("analytics.land")} value={land || "all"} onChange={(v) => set({ land: v === "all" ? null : v })}
          options={(["all", "lakes", "lands"] as const).map((k) => ({ value: k, label: t(k === "all" ? "group.all" : `assets.tab.${k}`) }))} />
      </div>

      <PageState loading={loading && !data} error={error} status={status} onRetry={reload} />
      {data && tot && (
        <>
          <p className="analytics-scope" data-testid="analytics-scope">
            {data.scope === "Telangana" ? t("monthly.scope_state") : t("monthly.scope_areas", { areas: data.scope })} · {fmtDate(data.from, lang)} – {fmtDate(data.to, lang)}
          </p>
          <div className="stat-row" data-testid="analytics-totals">
            <div className="stat"><b>{tot.new_incidents}</b><span>{t("analytics.t.new")}</span><small>{t("analytics.t.new_split", { s: tot.satellite, c: tot.citizen })}</small></div>
            <div className="stat"><b>{tot.confirmed}</b><span>{t("analytics.t.confirmed")}</span></div>
            <div className="stat"><b>{tot.dismissed}</b><span>{t("analytics.t.dismissed")}</span></div>
            <div className="stat"><b>{tot.open_now}</b><span>{t("analytics.t.open")}</span><small>{t("analytics.t.open_help")}</small></div>
            <div className="stat"><b>{tot.median_days ?? "–"}</b><span>{t("analytics.t.days")}</span></div>
            <div className="stat"><b>{tot.clear_look_pct == null ? "–" : `${Math.round(tot.clear_look_pct)}%`}</b><span>{t("analytics.t.clear")}</span><small>{t("analytics.t.reports", { n: tot.reports })}</small></div>
          </div>
          <div className="chart-grid">
            <ColumnChart title={t("analytics.c.incidents", { by })} rows={data.series} series={incidentSeries} testId="chart-incidents" />
            <ColumnChart title={t("analytics.c.decisions", { by })} rows={data.series} series={decisionSeries} testId="chart-decisions" />
            <ColumnChart title={t("analytics.c.reports", { by })} rows={data.series} series={[{ key: "reports", label: t("analytics.s.reports"), colour: colour("citizen") }]} testId="chart-reports" />
            <ColumnChart title={t("analytics.c.days", { by })} rows={data.series} series={[{ key: "median_days", label: t("analytics.s.days"), colour: colour("neutral") }]} measure testId="chart-days" />
            <ColumnChart title={t("analytics.c.clear", { by })} rows={data.series} series={[{ key: "clear_look_pct", label: t("analytics.s.clear"), colour: colour("neutral") }]} unit="%" measure testId="chart-clear" />
            <BarList title={t("analytics.c.district")} rows={data.by_district} label={(n) => (n === "-" ? t("dashboard.not_recorded") : n)} testId="bars-district" />
            <BarList title={t("analytics.c.change")} rows={data.by_change} label={(n) => t(`change.${n}`, { defaultValue: n })} testId="bars-change" />
            <BarList title={t("analytics.c.state")} rows={data.by_state} label={(n) => t(`state.${n}`, { defaultValue: n })} testId="bars-state" />
            <BarList title={t("analytics.c.channel")} rows={data.by_channel} label={(n) => t(`reports.channel.${n}`, { defaultValue: n })} testId="bars-channel" />
            <section className="panel chart-card" data-testid="top-locations">
              <h2 className="title-s">{t("analytics.c.top")}</h2>
              {data.top_locations.length === 0 ? <p className="chart-empty">{t("analytics.nothing")}</p> : (
                <table className="grid compact">
                  <thead><tr><th>{t("copilot.col.name")}</th><th>{t("assets.filter_district")}</th><th className="num">{t("analytics.s.new")}</th></tr></thead>
                  <tbody>{data.top_locations.map((p) => (
                    <tr key={p.id}><td><Link to={`/assets/${p.id}`}>{p.name}</Link></td><td>{p.district === "-" ? t("dashboard.not_recorded") : p.district}</td><td className="num">{p.n}</td></tr>
                  ))}</tbody>
                </table>
              )}
            </section>
          </div>
          <p className="small muted">{t("analytics.source")}</p>
        </>
      )}
    </div>
  );
}
