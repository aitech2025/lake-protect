/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AlertTriangle, ClipboardCheck, Lock, RefreshCw } from "lucide-react";
import { api, ApiError, fmtDate } from "../api";
import { isAdmin, useAuth } from "../auth";
import { useAsync, usePageTitle } from "../components/Bits";
import { EmptyState, PageState, TableRegion } from "../components/PageState";
import { CHECK_TONE, checkText } from "./Casework";

type Check = { score: number; band: string; attention: any[]; factors: any[]; rule_version: string; at: string; stage: string };
type Row = {
  id: number; alert_id: number; code: string; state: string; outcome: string; submitted_at: string; visited_at: string | null;
  asset_id: number; asset_name: string; district: string | null; mandal: string | null; village: string | null; officer: string | null;
  is_demo: boolean; check: Check | null; distance_m: number | null; photos: number | null; satellite: string | null;
};
type Data = {
  items: Row[]; districts: string[];
  summary: { reports: number; checked: number; bands: Record<string, number>; outcomes: Record<string, number>; needs_a_look: number;
    average: number | null; attention_reasons: { key: string; count: number }[]; rule_version: string };
};

/**
 * Field visit analysis (DECISIONS.md D-091): every field report the official may see, with the rule-based check of
 * how far it can be relied on as evidence (D-087). For the district officer (their districts), the senior official
 * and the admin; never the field officer. The admin can check every report again under the rules in force.
 * A triage aid, never a finding: officials decide.
 */
export function FieldAnalysis() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { user } = useAuth();
  usePageTitle(t("fieldanalysis.title"));
  const [params, setParams] = useSearchParams();
  const district = params.get("district") ?? "";
  const band = params.get("band") ?? "";
  const outcome = params.get("outcome") ?? "";
  const attention = params.get("attention") === "1";
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const qs = new URLSearchParams();
  if (district) qs.set("district", district);
  if (band) qs.set("band", band);
  if (outcome) qs.set("outcome", outcome);
  if (attention) qs.set("attention", "true");
  const { data, error, status, loading, reload } = useAsync(() => api<Data>(`/field-analysis?${qs}`), [district, band, outcome, attention]);
  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v); else next.delete(k);
    setParams(next, { replace: true });
  };
  const rerun = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await api<{ checked: number; rule_version: string }>("/field-analysis/run", { method: "POST", json: {} });
      setMsg(t("fieldanalysis.rerun_done", { count: r.checked, version: r.rule_version }));
      reload();
    } catch (e) {
      setMsg(e instanceof ApiError || e instanceof Error ? e.message : String(e));
    } finally { setBusy(false); }
  };
  const s = data?.summary;
  return (
    <div className="page field-analysis" data-testid="field-analysis">
      <div className="page-head">
        <div>
          <h1>{t("fieldanalysis.title")}</h1>
          <p className="muted">{t("fieldanalysis.lede")}</p>
        </div>
        {isAdmin(user) && (
          <button type="button" className="btn primary" onClick={rerun} disabled={busy} data-testid="field-analysis-run">
            <RefreshCw aria-hidden="true" />{busy ? t("fieldanalysis.running") : t("fieldanalysis.rerun")}
          </button>
        )}
      </div>
      <p className="banner disclaimer" role="note"><Lock aria-hidden="true" /> {t("fieldanalysis.private")}</p>
      {msg && <p className="banner" role="status" data-testid="field-analysis-msg">{msg}</p>}
      {s && (
        <div className="fa-tiles" data-testid="field-analysis-summary">
          <div className="fa-tile"><span>{t("fieldanalysis.reports")}</span><b>{s.reports}</b><small>{t("fieldanalysis.checked", { count: s.checked })}</small></div>
          <div className="fa-tile"><span>{t("fieldanalysis.average")}</span><b>{s.average ?? "–"}</b><small>{t("fieldanalysis.rules", { version: s.rule_version })}</small></div>
          {(["high", "medium", "low"] as const).map((b) => (
            <button type="button" key={b} className={`fa-tile link ${band === b ? "on" : ""}`} onClick={() => set("band", band === b ? "" : b)}>
              <span><span className={`pill ${CHECK_TONE[b]}`}>{t(`fieldcheck.band.${b}`)}</span></span><b>{s.bands[b] ?? 0}</b>
            </button>
          ))}
          <button type="button" className={`fa-tile link ${attention ? "on" : ""}`} onClick={() => set("attention", attention ? "" : "1")}>
            <span><AlertTriangle aria-hidden="true" /> {t("fieldcheck.attention_title")}</span><b>{s.needs_a_look}</b>
          </button>
        </div>
      )}
      {s && s.attention_reasons.length > 0 && (
        <section className="panel fa-reasons" aria-labelledby="fa-reasons-title">
          <h2 className="title-s" id="fa-reasons-title">{t("fieldanalysis.reasons")}</h2>
          <ul>{s.attention_reasons.map((r) => (
            <li key={r.key}><span>{t(`fieldanalysis.reason.${r.key}`, { defaultValue: r.key })}</span><b>{r.count}</b></li>
          ))}</ul>
        </section>
      )}
      <div className="toolbar"><div className="toolbar-row" role="group" aria-label={t("fieldanalysis.filters")}>
        <label className="field">{t("register.district")}
          <select value={district} onChange={(e) => set("district", e.target.value)} data-testid="fa-district">
            <option value="">{t("register.all_districts")}</option>
            {(data?.districts ?? []).map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </label>
        <label className="field">{t("fieldanalysis.outcome")}
          <select value={outcome} onChange={(e) => set("outcome", e.target.value)}>
            <option value="">{t("fieldanalysis.all")}</option>
            {["confirmed", "false_alarm", "cannot_access"].map((o) => <option key={o} value={o}>{t(`case.outcome.${o}`)}</option>)}
          </select>
        </label>
        <label className="field">{t("fieldanalysis.band")}
          <select value={band} onChange={(e) => set("band", e.target.value)}>
            <option value="">{t("fieldanalysis.all")}</option>
            {["high", "medium", "low"].map((b) => <option key={b} value={b}>{t(`fieldcheck.band.${b}`)}</option>)}
          </select>
        </label>
      </div></div>
      <PageState loading={loading && !data} error={error} status={status} onRetry={reload} />
      {data && data.items.length === 0 && (
        <EmptyState icon={<ClipboardCheck aria-hidden="true" />} title={t("fieldanalysis.empty_title")}>{t("fieldanalysis.empty")}</EmptyState>
      )}
      {data && data.items.length > 0 && (
        <TableRegion label={t("fieldanalysis.title")}>
          <table className="grid" data-testid="field-analysis-table">
            <thead><tr>
              <th>{t("fieldanalysis.col.incident")}</th><th>{t("fieldanalysis.col.place")}</th><th>{t("fieldanalysis.col.officer")}</th>
              <th>{t("fieldanalysis.outcome")}</th><th>{t("fieldanalysis.col.check")}</th><th>{t("fieldcheck.attention_title")}</th>
            </tr></thead>
            <tbody>
              {data.items.map((r) => (
                <tr key={r.id} data-testid="field-analysis-row">
                  <td><Link to={`/alerts/${r.alert_id}`}>{r.code}</Link>{r.is_demo && <div className="small muted">{t("whatsapp_test.badge")}</div>}
                    <div className="small muted">{t("fieldanalysis.visited", { date: fmtDate(r.visited_at ?? r.submitted_at, lang) })}</div></td>
                  <td><Link to={`/assets/${r.asset_id}`}>{r.asset_name}</Link><div className="small muted">{[r.village, r.mandal, r.district].filter(Boolean).join(", ")}</div></td>
                  <td>{r.officer ?? "–"}</td>
                  <td>{t(`case.outcome.${r.outcome}`)}</td>
                  <td>{r.check ? (
                    <details className="fa-check">
                      <summary><b className="risk-score-sm">{Math.round(r.check.score)}</b>/100 <span className={`pill ${CHECK_TONE[r.check.band] ?? "closed"}`}>{t(`fieldcheck.band.${r.check.band}`)}</span></summary>
                      <ul className="risk-factors">{r.check.factors.map((f: any) => (
                        <li key={f.key}><span>{checkText(`fieldcheck.factor.${f.key}`, f, t)}</span><b className={f.points < 0 ? "minus" : "plus"}>{f.points > 0 ? `+${f.points}` : f.points}</b></li>
                      ))}</ul>
                      <p className="small muted">{t("fieldcheck.note", { version: r.check.rule_version })}</p>
                    </details>
                  ) : <span className="muted">{t("fieldanalysis.not_checked")}</span>}</td>
                  <td>{r.check && r.check.attention.length > 0 ? (
                    <ul className="fa-attention">{r.check.attention.map((a: any) => <li key={a.key}><AlertTriangle aria-hidden="true" />{checkText(`fieldcheck.attention.${a.key}`, a, t)}</li>)}</ul>
                  ) : <span className="muted">–</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableRegion>
      )}
    </div>
  );
}

