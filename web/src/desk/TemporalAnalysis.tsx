import { useMemo, useState, type KeyboardEvent } from "react";
import { useTranslation } from "react-i18next";
import { Activity } from "lucide-react";
import { fmtDate } from "../api";

/** One clear look of the outline (D-087), as the satellite worker measured it. */
export type AnalysisPoint = {
  date: string;
  scene_id: string;
  clear_pct: number;
  cover: Record<string, number>;
  inside: { ndvi?: number | null; mndwi?: number | null; bsi?: number | null };
  around_cover?: Record<string, number>;
  around?: { ndvi?: number | null; mndwi?: number | null; bsi?: number | null };
};
type Moment = { date: string; cover: string | null; share: number } | null;
export type Analysis = {
  version: number;
  error?: string;
  rule_version?: string;
  from?: string;
  to?: string;
  looks_searched?: number;
  outline?: { kind: string; area_sq_m: number };
  around_m?: [number, number];
  min_clear_pct?: number;
  detected?: { last_clear_at: string | null; first_changed_at: string | null };
  points: AnalysisPoint[];
  summary: {
    looks: number;
    start: Moment;
    latest: Moment;
    change: { from_cover: string | null; to_cover: string; last_before: string; since: string; looks_since: number } | null;
    around_start: string | null;
    around_latest: string | null;
  };
};

// Stack order, bottom to top: the order the palette was validated in (water, vegetation, built-up, bare), then other.
const COVERS = ["water", "vegetation", "built", "bare", "other"] as const;
const W = 640;
const PAD = { l: 34, r: 8, t: 18, b: 22 };
const day = (iso: string) => Date.parse(`${iso.slice(0, 10)}T00:00:00Z`);
const pct = (v: number) => Math.round(100 * v);

/** Ticks along the time axis: about four, at the start of months. */
function monthTicks(t0: number, t1: number): number[] {
  const out: number[] = [];
  const start = new Date(t0);
  const months = Math.max(1, Math.round((t1 - t0) / (30.4 * 86400e3)));
  const every = Math.max(1, Math.ceil(months / 4));
  const d = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 1));
  while (d.getTime() <= t1) {
    out.push(d.getTime());
    d.setUTCMonth(d.getUTCMonth() + every);
  }
  return out;
}

/**
 * The temporal analysis of an incident's outline (D-087): what every clear look showed inside the outline
 * and around it, in words first, then as charts, with every figure also in a table. Land cover only;
 * officials decide what it means.
 */
export function TemporalAnalysis({ analysis }: { analysis: Analysis }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [hover, setHover] = useState<number | null>(null);
  const points = analysis.points ?? [];
  const s = analysis.summary;
  const cover = (k: string | null | undefined) => (k ? t(`changed.cover.${k}`) : "–");
  const monthFmt = useMemo(() => new Intl.DateTimeFormat(lang === "te" ? "te-IN" : "en-IN", { month: "short", year: "2-digit", timeZone: "UTC" }), [lang]);

  if (analysis.error) {
    return <p className="banner warn small" data-testid="analysis-error">{t("series.analysis.error", { error: analysis.error })}</p>;
  }

  const t0 = day(analysis.from ?? points[0]?.date ?? new Date().toISOString());
  const t1 = Math.max(day(analysis.to ?? points.at(-1)?.date ?? new Date().toISOString()), t0 + 86400e3);
  const plotW = W - PAD.l - PAD.r;
  const x = (iso: string) => PAD.l + ((day(iso) - t0) / (t1 - t0)) * plotW;
  const xs = points.map((p) => x(p.date));
  const gaps = xs.slice(1).map((v, i) => v - xs[i]);
  const colW = Math.max(2, Math.min(12, (gaps.length ? Math.min(...gaps) : 24) - 2));
  const ticks = monthTicks(t0, t1);
  const marks = [
    { key: "last_clear", date: analysis.detected?.last_clear_at, anchor: "end" as const },
    { key: "first_changed", date: analysis.detected?.first_changed_at, anchor: "start" as const },
  ].filter((m) => m.date && day(m.date) >= t0 && day(m.date) <= t1);

  const move = (e: KeyboardEvent) => {
    if (!points.length) return;
    if (e.key === "ArrowRight") { e.preventDefault(); setHover((h) => (h == null ? 0 : Math.min(points.length - 1, h + 1))); }
    if (e.key === "ArrowLeft") { e.preventDefault(); setHover((h) => (h == null ? points.length - 1 : Math.max(0, h - 1))); }
    if (e.key === "Escape") setHover(null);
  };
  // Hit targets wider than the columns: each look owns the band up to halfway to its neighbours.
  const bands = xs.map((v, i) => {
    const lo = i === 0 ? PAD.l : (v + xs[i - 1]) / 2;
    const hi = i === xs.length - 1 ? W - PAD.r : (v + xs[i + 1]) / 2;
    return { lo, hi };
  });
  const hovered = hover != null ? points[hover] : null;

  const axis = (h: number) => (
    <g className="ta-axis" aria-hidden="true">
      {ticks.map((tk) => {
        const tx = PAD.l + ((tk - t0) / (t1 - t0)) * plotW;
        return <text key={tk} x={tx} y={h - 6} textAnchor="middle">{monthFmt.format(new Date(tk))}</text>;
      })}
    </g>
  );
  const hitLayer = (h: number) => (
    <g>
      {bands.map((b, i) => (
        <rect key={points[i].date + points[i].scene_id} x={b.lo} y={PAD.t} width={Math.max(1, b.hi - b.lo)} height={h - PAD.t - PAD.b}
          className="ta-hit" onMouseEnter={() => setHover(i)} />
      ))}
      {hover != null && <line className="ta-cross" x1={xs[hover]} x2={xs[hover]} y1={PAD.t} y2={h - PAD.b} />}
    </g>
  );

  // Chart 1: the land cover inside the outline, one stacked column per clear look.
  const H1 = 170;
  const y1 = (v: number) => PAD.t + (1 - v) * (H1 - PAD.t - PAD.b);
  const coverChart = (
    <svg viewBox={`0 0 ${W} ${H1}`} className="ta-svg" role="img" aria-label={t("series.analysis.chart_cover")}>
      <g className="ta-grid" aria-hidden="true">
        {[0, 0.5, 1].map((v) => (
          <g key={v}><line x1={PAD.l} x2={W - PAD.r} y1={y1(v)} y2={y1(v)} /><text x={PAD.l - 6} y={y1(v) + 4} textAnchor="end">{pct(v)}%</text></g>
        ))}
      </g>
      {points.map((p, i) => {
        let acc = 0;
        return (
          <g key={p.date + p.scene_id} className={hover != null && hover !== i ? "ta-dim" : undefined}>
            {COVERS.map((k) => {
              const v = p.cover[k] ?? 0;
              if (v <= 0) return null;
              const top = y1(acc + v);
              const bottom = y1(acc);
              acc += v;
              const h = bottom - top;
              // A 2px surface gap between stacked segments; a sliver too thin for one is drawn whole.
              return <rect key={k} className={`ta-seg cover-fill-${k}`} x={xs[i] - colW / 2} width={colW} y={h > 3 ? top + 1 : top} height={h > 3 ? h - 2 : h} />;
            })}
          </g>
        );
      })}
      {marks.map((m) => {
        const mx = x(m.date!);
        return (
          <g key={m.key} className="ta-mark">
            <line x1={mx} x2={mx} y1={PAD.t - 4} y2={H1 - PAD.b} />
            <text x={m.anchor === "end" ? mx - 4 : mx + 4} y={PAD.t - 6} textAnchor={m.anchor}>{t(`series.analysis.${m.key}`)}</text>
          </g>
        );
      })}
      {axis(H1)}
      {hitLayer(H1)}
    </svg>
  );

  // Charts 2 and 3: greenness and wetness, inside the outline and around it (one scale each, never two axes).
  const H2 = 120;
  const indexChart = (key: "ndvi" | "mndwi") => {
    const vals = points.flatMap((p) => [p.inside[key], p.around?.[key]]).filter((v): v is number => v != null);
    const lo = Math.min(-0.2, Math.floor(Math.min(...vals, 0) * 5) / 5);
    const hi = Math.max(0.6, Math.ceil(Math.max(...vals, 0) * 5) / 5);
    const y = (v: number) => PAD.t + (1 - (v - lo) / (hi - lo)) * (H2 - PAD.t - PAD.b);
    const path = (get: (p: AnalysisPoint) => number | null | undefined) => {
      let d = "";
      let pen = false;
      points.forEach((p, i) => {
        const v = get(p);
        if (v == null) { pen = false; return; }
        d += `${pen ? "L" : "M"}${xs[i].toFixed(1)},${y(v).toFixed(1)}`;
        pen = true;
      });
      return d;
    };
    return (
      <figure className="ta-multiple" key={key}>
        <figcaption>{t(`series.analysis.${key}`)}</figcaption>
        <svg viewBox={`0 0 ${W} ${H2}`} className="ta-svg" role="img" aria-label={`${t(`series.analysis.${key}`)}: ${t("series.analysis.inside")}, ${t("series.analysis.around")}`}>
          <g className="ta-grid" aria-hidden="true">
            {[lo, 0, hi].filter((v, i, a) => a.indexOf(v) === i).map((v) => (
              <g key={v}><line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} /><text x={PAD.l - 6} y={y(v) + 4} textAnchor="end">{v.toFixed(1)}</text></g>
            ))}
          </g>
          <path className="ta-line around" d={path((p) => p.around?.[key])} />
          <path className="ta-line inside" d={path((p) => p.inside[key])} />
          {hovered && hovered.around?.[key] != null && <circle className="ta-dot around" cx={xs[hover!]} cy={y(hovered.around[key]!)} r={4} />}
          {hovered && hovered.inside[key] != null && <circle className="ta-dot inside" cx={xs[hover!]} cy={y(hovered.inside[key]!)} r={4} />}
          {axis(H2)}
          {hitLayer(H2)}
        </svg>
      </figure>
    );
  };

  const ar = analysis.around_m ?? [20, 120];
  return (
    <section className="temporal" data-testid="temporal-analysis" aria-labelledby={`ta-title-${analysis.from}`}>
      <h3 className="series-kind" id={`ta-title-${analysis.from}`}><Activity aria-hidden="true" />{t("series.analysis.title")}</h3>
      <p className="small muted">{t("series.analysis.lede", { pct: analysis.min_clear_pct ?? 50, near: ar[0], far: ar[1] })}</p>

      {points.length === 0 ? (
        <p className="banner warn small" data-testid="analysis-none">
          {t("series.analysis.none", { from: fmtDate(analysis.from ?? "", lang), to: fmtDate(analysis.to ?? "", lang) })}
        </p>
      ) : (
        <>
          <ul className="ta-summary" data-testid="analysis-summary">
            <li><b>{t("series.analysis.inside_label")}</b>{" "}
              {s.change
                ? t(s.change.looks_since >= 2 ? "series.analysis.changed" : "series.analysis.changed_once", {
                  from: cover(s.change.from_cover), to: cover(s.change.to_cover), before: fmtDate(s.change.last_before, lang),
                  since: fmtDate(s.change.since, lang), count: s.change.looks_since })
                : t("series.analysis.same", { cover: cover(s.latest?.cover), from: fmtDate(s.start?.date ?? "", lang), to: fmtDate(s.latest?.date ?? "", lang) })}
            </li>
            <li><b>{t("series.analysis.around_label")}</b>{" "}
              {!s.around_start ? t("series.analysis.around_none")
                : s.around_start === s.around_latest ? t("series.analysis.around_same", { cover: cover(s.around_latest) })
                : t("series.analysis.around_changed", { start: cover(s.around_start), latest: cover(s.around_latest) })}
            </li>
            <li className="muted">{t("series.analysis.period", { count: points.length, from: fmtDate(analysis.from ?? "", lang), to: fmtDate(analysis.to ?? "", lang), searched: analysis.looks_searched ?? points.length })}</li>
          </ul>

          <div className="ta-chart" tabIndex={0} onKeyDown={move} onMouseLeave={() => setHover(null)} onBlur={() => setHover(null)}
            aria-label={t("series.analysis.keys")} data-testid="analysis-chart">
            <p className="ta-chart-title">{t("series.analysis.chart_cover")}</p>
            <ul className="ta-legend" aria-label={t("series.analysis.legend")}>
              {COVERS.filter((k) => points.some((p) => (p.cover[k] ?? 0) > 0)).map((k) => (
                <li key={k}><i className={`cover-fill-${k}`} aria-hidden="true" />{cover(k)}</li>
              ))}
            </ul>
            {coverChart}
            <p className="ta-chart-title">{t("series.analysis.chart_index")}</p>
            <ul className="ta-legend">
              <li><i className="ta-key inside" aria-hidden="true" />{t("series.analysis.inside")}</li>
              <li><i className="ta-key around" aria-hidden="true" />{t("series.analysis.around_key", { near: ar[0], far: ar[1] })}</li>
            </ul>
            <div className="ta-multiples">{indexChart("ndvi")}{indexChart("mndwi")}</div>
            {hovered && (
              // Beside the crosshair, never over the look it describes: to its right in the left half, else to its left.
              <div className="ta-tip" role="status" data-side={xs[hover!] > W / 2 ? "left" : "right"} style={{ ["--tx" as string]: xs[hover!] / W }}>
                <b>{fmtDate(hovered.date, lang)}</b>
                <span className="muted">{t("series.analysis.tip_clear", { pct: Math.round(hovered.clear_pct) })}</span>
                {COVERS.filter((k) => (hovered.cover[k] ?? 0) > 0).map((k) => (
                  <span key={k} className="ta-tip-row"><i className={`cover-fill-${k}`} aria-hidden="true" />{cover(k)}<b>{pct(hovered.cover[k])}%</b></span>
                ))}
                <span className="ta-tip-row">{t("series.analysis.ndvi")}<b>{hovered.inside.ndvi?.toFixed(2) ?? "–"} / {hovered.around?.ndvi?.toFixed(2) ?? "–"}</b></span>
                <span className="ta-tip-row">{t("series.analysis.mndwi")}<b>{hovered.inside.mndwi?.toFixed(2) ?? "–"} / {hovered.around?.mndwi?.toFixed(2) ?? "–"}</b></span>
                <span className="muted small">{t("series.analysis.tip_pair")}</span>
              </div>
            )}
          </div>

          <details className="ta-table">
            <summary className="small">{t("series.analysis.table")}</summary>
            <div className="table-scroll">
              <table className="grid compact">
                <thead><tr>
                  <th>{t("series.analysis.col.date")}</th><th>{t("series.analysis.col.clear")}</th><th>{t("series.analysis.col.cover")}</th>
                  <th>{t("series.analysis.col.ndvi_in")}</th><th>{t("series.analysis.col.ndvi_around")}</th>
                  <th>{t("series.analysis.col.mndwi_in")}</th><th>{t("series.analysis.col.mndwi_around")}</th>
                </tr></thead>
                <tbody>{points.map((p) => (
                  <tr key={p.date + p.scene_id}>
                    <td>{fmtDate(p.date, lang)}</td>
                    <td>{Math.round(p.clear_pct)}%</td>
                    <td>{COVERS.filter((k) => (p.cover[k] ?? 0) > 0).map((k) => `${cover(k)} ${pct(p.cover[k])}%`).join(", ")}</td>
                    <td>{p.inside.ndvi?.toFixed(2) ?? "–"}</td><td>{p.around?.ndvi?.toFixed(2) ?? "–"}</td>
                    <td>{p.inside.mndwi?.toFixed(2) ?? "–"}</td><td>{p.around?.mndwi?.toFixed(2) ?? "–"}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          </details>
        </>
      )}
      <p className="small muted">{t("series.analysis.note", { rules: analysis.rule_version ?? "" })}</p>
    </section>
  );
}
