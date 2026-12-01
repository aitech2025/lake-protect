/* eslint-disable @typescript-eslint/no-explicit-any */
import { useTranslation } from "react-i18next";
import { Gauge, Lock } from "lucide-react";
import { fmtDate, fmtDateTime } from "../api";

export type Band = "high" | "medium" | "low";

/** The risk score as a small pill, for lists: the number and its band in words (never colour alone). */
export function RiskPill({ score, band }: { score: number | null | undefined; band: Band | null | undefined }) {
  const { t } = useTranslation();
  if (score == null || !band) return null;
  return <span className={`pill risk-${band}`} data-testid="risk-pill" title={t("risk.title")}>{t("risk.pill", { score: Math.round(score), band: t(`risk.band.${band}`) })}</span>;
}

/** One factor of the score in words, with its points. */
function factorText(f: any, t: (k: string, o?: any) => string, lang: string): string {
  if (f.key === "reported") return t("risk.factor.reported", { what: t(`reports.what.${f.what}`, { defaultValue: f.what }) });
  if (f.key === "change_area") return t("risk.factor.change_area", { area: Number(f.area_sq_m).toLocaleString(lang === "te" ? "te-IN" : "en-IN") });
  if (f.key === "change_after_cutoff" || f.key === "change_before_cutoff") return t(`risk.factor.${f.key}`, { date: fmtDate(f.cutoff, lang) });
  if (f.key === "corroboration") return t("risk.factor.corroboration", { count: f.count });
  if (f.key === "citizen_reports") return t("risk.factor.citizen_reports", { count: f.count });
  if (f.key === "seen_again") return t("risk.factor.seen_again", { count: f.count });
  if (f.key === "changed") return t("risk.factor.changed", { what: t(`change.${f.change_type}`, { defaultValue: f.change_type }) });
  if (f.key === "detector_confidence") return t("risk.factor.detector_confidence", { pct: Math.round(100 * f.confidence) });
  return t(`risk.factor.${f.key}`, { defaultValue: f.key });
}

/**
 * The risk score of a citizen's incident (D-082): made as soon as the report came in, and again when the
 * satellite check was back. A triage aid for officials, with every point explained; not a finding, and
 * never shown to the citizen.
 */
export function RiskPanel({ risk }: { risk: any }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  if (!risk) return null;
  const band: Band = risk.band;
  return (
    <section className={`panel risk-panel risk-${band}`} data-testid="risk-panel" aria-labelledby="risk-title">
      <div className="risk-head">
        <h2 className="title-s" id="risk-title"><Gauge aria-hidden="true" />{t("risk.title")}</h2>
        <span className="risk-private small"><Lock aria-hidden="true" />{t("risk.private")}</span>
      </div>
      <div className="risk-figure">
        <b className="risk-score" data-testid="risk-score">{Math.round(risk.score)}</b>
        <span className="risk-of">/100</span>
        <span className={`pill risk-${band}`}>{t(`risk.band.${band}`)}</span>
        <span className="small muted">{t("risk.confidence", { level: t(`risk.level.${risk.confidence}`) })}</span>
      </div>
      <div className="risk-meter" aria-hidden="true"><span style={{ width: `${Math.max(2, Math.min(100, risk.score))}%` }} /></div>
      <p className="small muted" data-testid="risk-stage">{t(`risk.stage.${risk.stage}`)} · {fmtDateTime(risk.at, lang)}</p>
      <ul className="risk-factors" aria-label={t("risk.why")}>
        {risk.factors.map((f: any) => (
          <li key={f.key}><span>{factorText(f, t, lang)}</span><b className={f.points < 0 ? "minus" : "plus"}>{f.points > 0 ? `+${f.points}` : f.points}</b></li>
        ))}
      </ul>
      {risk.confidence_factors?.length > 0 && (
        <p className="small muted">{t("risk.sure_because")} {risk.confidence_factors.map((f: any) => t(`risk.sure.${f.key}`)).join(", ")}.</p>
      )}
      {risk.history?.length > 1 && (
        <details className="risk-history">
          <summary className="small">{t("risk.earlier", { count: risk.history.length - 1 })}</summary>
          <ul className="small">{risk.history.slice(1).map((h: any) => (
            <li key={h.at + h.stage}>{fmtDateTime(h.at, lang)}: {Math.round(h.score)} ({t(`risk.band.${h.band}`)}), {t(`risk.stage_short.${h.stage}`)}</li>
          ))}</ul>
        </details>
      )}
      <p className="small muted risk-note">{t("risk.note", { version: risk.rule_version })}</p>
    </section>
  );
}
