/* eslint-disable @typescript-eslint/no-explicit-any */
import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { Box, CheckCircle2, CircleSlash, HelpCircle, ShieldCheck, XCircle } from "lucide-react";
import { fmtDate } from "../api";

/**
 * The verification of the change the weekly screen found (D-092): whether it is a lasting change of the place, not
 * its season, the lake's level or a harvest, line by line with the figures behind it. It describes physical change
 * only, never a finding. Shown to whoever may see the incident.
 */
const LINE_ORDER = ["break", "water_level", "local", "radar", "water_history", "land_use"] as const;

export function VerificationPanel({ v, onOpen3d }: { v: any; onOpen3d?: () => void }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  if (!v) return null;
  const lines = v.lines ?? {};
  const source = t(`verification.reason.${v.reason}`, { defaultValue: v.reason });
  const brk = lines.break;
  return (
    <section className={`panel verify-panel verify-${v.verdict}`} aria-labelledby="verify-title" data-testid="verification">
      <div className="verify-head">
        <h2 id="verify-title" className="title-s"><ShieldCheck aria-hidden="true" />{t("verification.title")}</h2>
        <span className={`pill verify-pill verify-${v.verdict}`} data-testid="verification-verdict">{t(`verification.verdict.${v.verdict}`)}</span>
      </div>
      <p className="verify-says">{t(`verification.verdict_help.${v.verdict}`, { source })}</p>
      {v.record?.looks ? (
        <p className="muted small">{t("verification.record", { looks: v.record.looks, from: fmtDate(v.record.from, lang), to: fmtDate(v.record.to, lang) })}</p>
      ) : null}
      {brk?.series?.length ? <BreakChart line={brk} /> : null}
      {LINE_ORDER.some((k) => lines[k]) && (
        <ul className="verify-lines" data-testid="verification-lines">
          {LINE_ORDER.filter((k) => lines[k]).map((k) => <Line key={k} name={k} l={lines[k]} decisive={k === v.reason} />)}
        </ul>
      )}
      {v.dated?.applied && (
        <p className="verify-dated small" data-testid="verification-dated">
          {t("verification.dated", { clear: fmtDate(v.dated.last_clear_at, lang), changed: fmtDate(v.dated.first_changed_at, lang) })}
        </p>
      )}
      {v.error && <p className="muted small">{t("verification.error")}</p>}
      <div className="verify-foot">
        <span className="muted small">
          {t("verification.checked", { date: fmtDate(v.checked_at ?? v.at, lang), count: v.times })} · {v.rule_version}
        </span>
        {v.has_scene3d && onOpen3d && (
          <button type="button" className="btn quiet sm" onClick={onOpen3d} data-testid="verification-open-3d">
            <Box aria-hidden="true" />{t("scene3d.open")}
          </button>
        )}
      </div>
      <p className="muted small verify-note">{t("verification.note")}</p>
    </section>
  );
}

function OutcomeIcon({ o }: { o: string }) {
  if (o === "supports") return <CheckCircle2 aria-hidden="true" />;
  if (o === "against") return <XCircle aria-hidden="true" />;
  if (o === "cannot_say") return <HelpCircle aria-hidden="true" />;
  return <CircleSlash aria-hidden="true" />;
}

const pct = (x: number | null | undefined) => (x == null ? "–" : `${Math.round(x * 100)}`);

function Line({ name, l, decisive }: { name: string; l: any; decisive: boolean }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const detail = useMemo(() => {
    const index = l.index ? t(`verification.index.${l.index}`) : "";
    if (name === "break" && l.outcome === "supports") {
      return t("verification.detail.break", { index, date: fmtDate(l.break_at, lang), run: l.run, days: l.run_days, z: l.z_median });
    }
    if (name === "break" && l.why === "returned") return t("verification.detail.returned", { date: fmtDate(l.returned_at, lang) });
    if (name === "water_level" && l.outcome === "supports") {
      return t("verification.detail.water_level", { lower: l.looks_lower, wet: l.wet_when_lower, level: pct(l.level_now) });
    }
    if (name === "water_level" && l.why === "lake_level") {
      return t("verification.detail.lake_level", { higher: l.looks_higher, dry: l.dry_when_higher, level: pct(l.level_now) });
    }
    if (name === "local" && l.change_here != null && l.ratio != null && !l.why) {
      return t("verification.detail.local", { index, ratio: Math.round(l.ratio * 100) });
    }
    if (name === "local" && (l.why === "area_wide" || l.why === "partly_area_wide")) {
      return t(`verification.why.${l.why}`) + " " + t("verification.detail.local_ratio", { ratio: Math.round((l.ratio ?? 0) * 100) });
    }
    if (name === "radar" && l.rise_db != null && (l.outcome === "supports" || l.why === "radar_weak" || l.why === "radar_no_change")) {
      const head = t(`verification.detail.radar_${l.rise_db >= 0 ? "up" : "down"}`, { pol: String(l.pol ?? "").toUpperCase(), db: Math.abs(l.rise_db).toFixed(1), ring: (l.ring_rise_db ?? 0).toFixed(1) });
      return l.why ? `${head} ${t(`verification.why.${l.why}`)}` : head;
    }
    if (name === "water_history" && l.occurrence_pct != null) {
      return t(`verification.detail.water_history_${l.outcome === "against" ? "rare" : "often"}`, { pct: Math.round(l.occurrence_pct), years: l.years ?? "1984-2021" });
    }
    if (name === "land_use" && l.years && Object.keys(l.years).length) {
      const n = Object.keys(l.years).length;
      if (l.why === "cropped") return t("verification.detail.cropped", { n: l.cropped_years, of: n });
      if (l.why === "trees") return t("verification.detail.trees", { n: l.tree_years, of: n });
      return t("verification.detail.land_use", { years: Object.entries(l.years).map(([y, c]) => `${y} ${t(`verification.lulc.${c}`, { defaultValue: String(c) })}`).join(", ") });
    }
    return l.why ? t(`verification.why.${l.why}`, { defaultValue: l.why }) : "";
  }, [name, l, t, lang]);
  return (
    <li className={`verify-line o-${l.outcome}${decisive ? " decisive" : ""}`} data-testid={`verification-line-${name}`}>
      <span className="verify-line-icon"><OutcomeIcon o={l.outcome} /></span>
      <div>
        <div className="verify-line-head">
          <b>{t(`verification.line.${name}`)}</b>
          <span className="verify-outcome">{t(`verification.outcome.${l.outcome}`)}</span>
        </div>
        {detail && <p className="small">{detail}</p>}
      </div>
    </li>
  );
}

/**
 * The place's own record of the tested index: each clear look a dot, the curve the place's past seasons expect, and
 * the usual range around it. A lasting change leaves the range and stays out.
 */
function BreakChart({ line }: { line: any }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const pts: [number, number, number][] = useMemo(
    () => line.series.map((s: [string, number, number]) => [Date.parse(s[0]), s[1], s[2]]),
    [line.series],
  );
  const W = 640, H = 190, L = 40, R = 12, T = 12, B = 26;
  const t0 = pts[0][0], t1 = pts[pts.length - 1][0];
  // A look is out of the usual range when it is both z spreads and the margin away (pipeline verify.break_test).
  const band = Math.max((line.z ?? 3) * (line.sigma ?? 0), line.margin ?? 0);
  const ys = pts.flatMap((p) => [p[1], p[2] - band, p[2] + band]);
  const y0 = Math.min(...ys), y1 = Math.max(...ys);
  const pad = (y1 - y0) * 0.06 || 0.05;
  const X = (x: number) => L + ((x - t0) / Math.max(1, t1 - t0)) * (W - L - R);
  const Y = (y: number) => T + (1 - (y - (y0 - pad)) / (y1 - y0 + 2 * pad)) * (H - T - B);
  const brk = line.break_at ? Date.parse(line.break_at) : null;
  const curve = pts.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[2]).toFixed(1)}`).join("");
  const upper = pts.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[2] + band).toFixed(1)}`).join("");
  const lower = [...pts].reverse().map((p) => `L${X(p[0]).toFixed(1)},${Y(p[2] - band).toFixed(1)}`).join("");
  const years: number[] = [];
  for (let y = new Date(t0).getUTCFullYear() + 1; y <= new Date(t1).getUTCFullYear(); y++) years.push(y);
  const index = t(`verification.index.${line.index}`);
  return (
    <figure className="verify-chart" data-testid="verification-chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={t("verification.chart_alt", { index })}>
        <path d={`${upper}${lower}Z`} className="vc-band" />
        <path d={curve} className="vc-expected" />
        {years.map((y) => {
          const x = X(Date.UTC(y, 0, 1));
          return <g key={y}><line x1={x} x2={x} y1={T} y2={H - B} className="vc-grid" /><text x={x + 3} y={H - 8} className="vc-tick">{y}</text></g>;
        })}
        {brk != null && brk >= t0 && (
          <g>
            <rect x={X(brk)} y={T} width={Math.max(0, W - R - X(brk))} height={H - T - B} className="vc-after" />
            <line x1={X(brk)} x2={X(brk)} y1={T} y2={H - B} className="vc-break" />
            {/* The label on whichever side of the line has room. */}
            <text x={X(brk) > W - R - 150 ? X(brk) - 5 : X(brk) + 5} y={T + 12} textAnchor={X(brk) > W - R - 150 ? "end" : "start"} className="vc-break-label">
              {t("verification.chart_break", { date: fmtDate(line.break_at, lang) })}
            </text>
          </g>
        )}
        {pts.map((p, i) => (
          <circle key={i} cx={X(p[0])} cy={Y(p[1])} r={2.6} className={brk != null && p[0] >= brk ? "vc-dot vc-dot-after" : "vc-dot"} />
        ))}
        <text x={4} y={T + 8} className="vc-tick">{index}</text>
      </svg>
      <figcaption className="verify-legend small">
        <span><i className="lg-dot" />{t("verification.legend_look")}</span>
        <span><i className="lg-line" />{t("verification.legend_expected")}</span>
        <span><i className="lg-band" />{t("verification.legend_band")}</span>
        <span><i className="lg-dot lg-after" />{t("verification.legend_after")}</span>
      </figcaption>
    </figure>
  );
}
