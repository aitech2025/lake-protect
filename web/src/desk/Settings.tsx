/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { ClipboardCheck, History, RefreshCw, Satellite, SlidersHorizontal } from "lucide-react";
import { api, fmtDate, fmtDateTime } from "../api";
import { useAsync, usePageTitle } from "../components/Bits";
import { PageState, TableRegion } from "../components/PageState";
import { Segmented } from "../components/Segmented";

/**
 * The admin's configuration controls (DECISIONS.md D-091): the baseline (the reference image every place is
 * compared with, and the cut-off), the risk score rules, the field report check rules, satellite pulls now, and
 * the field visit analysis. Every change is a new version with a reason, kept and audited; nothing is overwritten.
 * Thresholds of the detection itself stay in the pipeline's versioned rule file.
 */
const TABS = ["baseline", "risk", "field_check", "pulls"] as const;
type Tab = (typeof TABS)[number];

function Msg({ ok, text }: { ok: boolean; text: string | null }) {
  if (!text) return null;
  return <p className={`banner ${ok ? "" : "stop"}`} role={ok ? "status" : "alert"} data-testid="settings-msg">{text}</p>;
}

function errText(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

function HistoryList({ items }: { items: any[] }) {
  const { t, i18n } = useTranslation();
  if (!items?.length) return <p className="small muted">{t("settings.no_history")}</p>;
  return (
    <ul className="settings-history" data-testid="settings-history">
      {items.map((h) => (
        <li key={h.id}><b>{h.version}</b> <span className="muted">· {fmtDateTime(h.created_at, i18n.language)} · {h.created_by ?? "–"}</span><div>{h.note}</div></li>
      ))}
    </ul>
  );
}

const DATE_KEYS = ["reference_start", "reference_end", "fallback_start", "fallback_end", "cutoff_date"] as const;

function Baseline() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { data, error, status, loading, reload } = useAsync(() => api<any>("/settings/baseline"), []);
  const [form, setForm] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data) setForm({ ...data.settings }); }, [data]);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const r = await api<any>("/settings/baseline", { method: "PUT", json: { ...form, note } });
      setMsg({ ok: true, text: t("settings.baseline.saved", { count: r.assets_moved ?? 0 }) });
      setNote(""); reload();
    } catch (err) { setMsg({ ok: false, text: errText(err) }); } finally { setBusy(false); }
  };
  if (!data) return <PageState loading={loading} error={error} status={status} onRetry={reload} />;
  const s = data.settings;
  return (
    <section className="panel" aria-labelledby="baseline-title" data-testid="settings-baseline">
      <h2 className="title-s" id="baseline-title"><History aria-hidden="true" />{t("settings.baseline.title")}</h2>
      <p className="muted">{t("settings.baseline.lede")}</p>
      <dl className="settings-now">
        <div><dt>{t("settings.baseline.reference")}</dt><dd>{fmtDate(s.reference_start, lang)} – {fmtDate(s.reference_end, lang)}</dd></div>
        <div><dt>{t("settings.baseline.fallback")}</dt><dd>{fmtDate(s.fallback_start, lang)} – {fmtDate(s.fallback_end, lang)}</dd></div>
        <div><dt>{t("settings.baseline.cutoff")}</dt><dd>{fmtDate(s.cutoff_date, lang)} <small className="muted">{t("settings.baseline.following", { count: data.assets_on_cutoff, n: data.assets_on_cutoff.toLocaleString(lang === "te" ? "te-IN" : "en-IN") })}</small></dd></div>
        <div><dt>{t("settings.in_force")}</dt><dd>{data.source === "app" ? t("settings.from_app") : t("settings.from_file")}</dd></div>
      </dl>
      <form className="settings-form" onSubmit={save}>
        <fieldset>
          <legend>{t("settings.baseline.reference")}</legend>
          <label className="field">{t("settings.from")}<input type="date" value={form.reference_start ?? ""} min={data.first_image} onChange={(e) => setForm({ ...form, reference_start: e.target.value })} data-testid="ref-start" /></label>
          <label className="field">{t("settings.to")}<input type="date" value={form.reference_end ?? ""} onChange={(e) => setForm({ ...form, reference_end: e.target.value })} data-testid="ref-end" /></label>
          <p className="field-help">{t("settings.baseline.reference_help")}</p>
        </fieldset>
        <fieldset>
          <legend>{t("settings.baseline.fallback")}</legend>
          <label className="field">{t("settings.from")}<input type="date" value={form.fallback_start ?? ""} onChange={(e) => setForm({ ...form, fallback_start: e.target.value })} /></label>
          <label className="field">{t("settings.to")}<input type="date" value={form.fallback_end ?? ""} onChange={(e) => setForm({ ...form, fallback_end: e.target.value })} /></label>
          <p className="field-help">{t("settings.baseline.fallback_help")}</p>
        </fieldset>
        <fieldset>
          <legend>{t("settings.baseline.cutoff")}</legend>
          <label className="field">{t("settings.date")}<input type="date" value={form.cutoff_date ?? ""} onChange={(e) => setForm({ ...form, cutoff_date: e.target.value })} data-testid="cutoff" /></label>
          <p className="field-help">{t("settings.baseline.cutoff_help")}</p>
        </fieldset>
        <label className="field wide">{t("settings.reason")}<textarea value={note} onChange={(e) => setNote(e.target.value)} required minLength={3} maxLength={1000} data-testid="baseline-note" /></label>
        <p className="small muted">{t("settings.baseline.effect")}</p>
        <div><button type="submit" className="btn primary" disabled={busy || note.trim().length < 3 || DATE_KEYS.some((k) => !form[k])} data-testid="baseline-save">{t("settings.save")}</button></div>
      </form>
      <Msg ok={msg?.ok ?? true} text={msg?.text ?? null} />
      <h3 className="title-xs">{t("settings.history")}</h3>
      <HistoryList items={data.history} />
    </section>
  );
}

function Rules({ kind }: { kind: "risk" | "field_check" }) {
  const { t } = useTranslation();
  const { data, error, status, loading, reload } = useAsync(() => api<any>(`/settings/rules/${kind}`), [kind]);
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data) setText(data.yaml); }, [data]);
  const recheck = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await api<{ checked: number; rule_version: string }>("/field-analysis/run", { method: "POST", json: {} });
      setMsg({ ok: true, text: t("fieldanalysis.rerun_done", { count: r.checked, version: r.rule_version }) });
    } catch (err) { setMsg({ ok: false, text: errText(err) }); } finally { setBusy(false); }
  };
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setMsg(null);
    try {
      const r = await api<any>(`/settings/rules/${kind}`, { method: "PUT", json: { yaml: text, note } });
      setMsg({ ok: true, text: kind === "risk" ? t("settings.rules.saved_risk", { version: r.version, count: r.rescored ?? 0 })
        : t("settings.rules.saved_check", { version: r.version }) });
      setNote(""); reload();
    } catch (err) { setMsg({ ok: false, text: errText(err) }); } finally { setBusy(false); }
  };
  if (!data) return <PageState loading={loading} error={error} status={status} onRetry={reload} />;
  return (
    <section className="panel" aria-labelledby={`rules-${kind}`} data-testid={`settings-rules-${kind}`}>
      <h2 className="title-s" id={`rules-${kind}`}><SlidersHorizontal aria-hidden="true" />{t(`settings.rules.title_${kind}`)}</h2>
      <p className="muted">{t(`settings.rules.lede_${kind}`)}</p>
      <dl className="settings-now">
        <div><dt>{t("settings.rules.version")}</dt><dd><b data-testid="rules-version">{data.version}</b></dd></div>
        <div><dt>{t("settings.in_force")}</dt><dd>{data.source === "app" ? t("settings.from_app") : t("settings.from_file")}</dd></div>
        <div><dt>{t("settings.rules.file_version")}</dt><dd>{data.file_version}</dd></div>
      </dl>
      <form className="settings-form" onSubmit={save}>
        <label className="field wide">{t("settings.rules.edit")}
          <textarea className="code-area" value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} rows={22} data-testid="rules-yaml" />
          <small>{t("settings.rules.help")}</small>
        </label>
        <label className="field wide">{t("settings.reason")}<textarea value={note} onChange={(e) => setNote(e.target.value)} required minLength={3} maxLength={1000} data-testid="rules-note" /></label>
        <div className="settings-actions">
          <button type="submit" className="btn primary" disabled={busy || note.trim().length < 3} data-testid="rules-save">{t("settings.rules.save")}</button>
          <button type="button" className="btn secondary" onClick={() => setText(data.yaml)} disabled={busy}>{t("settings.rules.undo")}</button>
          {kind === "field_check" && (
            <button type="button" className="btn secondary" onClick={recheck} disabled={busy} data-testid="rules-recheck">
              <ClipboardCheck aria-hidden="true" />{t("fieldanalysis.rerun")}</button>
          )}
        </div>
      </form>
      <Msg ok={msg?.ok ?? true} text={msg?.text ?? null} />
      <p className="small muted">{t("settings.rules.note")}</p>
      <h3 className="title-xs">{t("settings.history")}</h3>
      <HistoryList items={data.history} />
    </section>
  );
}

const STATUS_TONE: Record<string, string> = { queued: "review", running: "field", done: "ok", failed: "open" };

function Pulls() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { data, error, status, loading, reload } = useAsync(() => api<any>("/settings/screens"), []);
  const [scope, setScope] = useState<"all" | "district" | "assets">("district");
  const [district, setDistrict] = useState("");
  const [places, setPlaces] = useState("");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const active = (data?.items ?? []).some((r: any) => r.status === "queued" || r.status === "running");
  useEffect(() => {
    if (!active) return undefined;
    const timer = window.setInterval(reload, 15000);
    return () => window.clearInterval(timer);
  }, [active, reload]);
  const ask = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setMsg(null);
    const tokens = places.split(/[\s,;]+/).filter(Boolean);
    const ids = tokens.filter((x) => /^\d+$/.test(x)).map(Number);
    const keys = tokens.filter((x) => !/^\d+$/.test(x));
    try {
      await api("/settings/screens", { method: "POST", json: { scope, district: scope === "district" ? district : null, asset_ids: ids, asset_keys: keys, note } });
      setMsg({ ok: true, text: t("settings.pulls.queued") }); setNote(""); reload();
    } catch (err) { setMsg({ ok: false, text: errText(err) }); } finally { setBusy(false); }
  };
  const cancel = async (id: number) => {
    try { await api(`/settings/screens/${id}/cancel`, { method: "POST", json: {} }); reload(); } catch (err) { setMsg({ ok: false, text: errText(err) }); }
  };
  if (!data) return <PageState loading={loading} error={error} status={status} onRetry={reload} />;
  return (
    <section className="panel" aria-labelledby="pulls-title" data-testid="settings-pulls">
      <h2 className="title-s" id="pulls-title"><Satellite aria-hidden="true" />{t("settings.pulls.title")}</h2>
      <p className="muted">{t("settings.pulls.lede", { count: data.watched })}</p>
      {data.last_run && <p className="small">{t("settings.pulls.last_weekly", { date: fmtDateTime(data.last_run.finished_at, lang), version: data.last_run.rule_version })}</p>}
      <form className="settings-form" onSubmit={ask}>
        <Segmented label={t("settings.pulls.scope")} value={scope} onChange={setScope}
          options={[{ value: "district", label: t("settings.pulls.scope_district"), testId: "pull-district" },
            { value: "assets", label: t("settings.pulls.scope_assets"), testId: "pull-assets" },
            { value: "all", label: t("settings.pulls.scope_all", { count: data.watched }), testId: "pull-all" }]} />
        {scope === "district" && (
          <label className="field">{t("register.district")}
            <select value={district} onChange={(e) => setDistrict(e.target.value)} required data-testid="pull-district-select">
              <option value="">{t("settings.pulls.choose")}</option>
              {data.districts.map((d: any) => <option key={d.district} value={d.district}>{t("settings.pulls.district_option", { name: d.district, count: d.watched })}</option>)}
            </select>
          </label>
        )}
        {scope === "assets" && (
          <label className="field wide">{t("settings.pulls.places")}
            <input value={places} onChange={(e) => setPlaces(e.target.value)} placeholder="hydraa-orr-235, hydraa-orr-59" required data-testid="pull-places" />
            <small>{t("settings.pulls.places_help")}</small>
          </label>
        )}
        <label className="field wide">{t("settings.reason")}<textarea value={note} onChange={(e) => setNote(e.target.value)} required minLength={3} maxLength={1000} data-testid="pull-note" /></label>
        <p className="small muted">{t("settings.pulls.how")}</p>
        <div><button type="submit" className="btn primary" disabled={busy || active || note.trim().length < 3} data-testid="pull-ask">
          <RefreshCw aria-hidden="true" />{t("settings.pulls.ask")}</button></div>
      </form>
      <Msg ok={msg?.ok ?? true} text={msg?.text ?? null} />
      <h3 className="title-xs">{t("settings.pulls.recent")}</h3>
      {data.items.length === 0 ? <p className="small muted">{t("settings.pulls.none")}</p> : (
        <TableRegion label={t("settings.pulls.recent")}>
          <table className="grid" data-testid="pulls-table">
            <thead><tr><th>{t("settings.pulls.col.asked")}</th><th>{t("settings.pulls.scope")}</th><th>{t("settings.pulls.col.status")}</th><th>{t("settings.pulls.col.result")}</th></tr></thead>
            <tbody>{data.items.map((r: any) => (
              <tr key={r.id}>
                <td>{fmtDateTime(r.requested_at, lang)}<div className="small muted">{r.requested_by} · {r.note}</div></td>
                <td>{r.scope === "district" ? r.district : r.scope === "assets" ? t("settings.pulls.n_places", { count: r.asset_ids.length }) : t("settings.pulls.everything")}</td>
                <td><span className={`pill ${STATUS_TONE[r.status] ?? "closed"}`}>{t(`settings.pulls.status.${r.status}`)}</span>
                  {r.status === "queued" && <button type="button" className="btn quiet sm" onClick={() => cancel(r.id)}>{t("settings.pulls.cancel")}</button>}</td>
                <td>{r.status === "done" ? t("settings.pulls.result", { assets: r.outcome.assets ?? 0, changes: r.outcome.changes ?? 0 })
                  : r.error ? <span className="small">{r.error}</span> : "–"}</td>
              </tr>
            ))}</tbody>
          </table>
        </TableRegion>
      )}
    </section>
  );
}

export function Settings() {
  const { t } = useTranslation();
  usePageTitle(t("settings.title"));
  const [params, setParams] = useSearchParams();
  const tab = (TABS as readonly string[]).includes(params.get("tab") ?? "") ? (params.get("tab") as Tab) : "baseline";
  const setTab = (v: Tab) => { const next = new URLSearchParams(params); next.set("tab", v); setParams(next, { replace: true }); };
  return (
    <div className="page settings-page" data-testid="settings">
      <div className="page-head">
        <div>
          <h1>{t("settings.title")}</h1>
          <p className="muted">{t("settings.lede")}</p>
        </div>
        <Link className="btn secondary" to="/field-analysis" data-testid="settings-field-analysis"><ClipboardCheck aria-hidden="true" />{t("settings.field_analysis")}</Link>
      </div>
      <Segmented label={t("settings.sections")} value={tab} onChange={setTab} mode="tabs"
        options={TABS.map((k) => ({ value: k, label: t(`settings.tab.${k}`), testId: `settings-tab-${k}` }))} />
      <div className="settings-body">
        {tab === "baseline" && <Baseline />}
        {tab === "risk" && <Rules kind="risk" />}
        {tab === "field_check" && <Rules kind="field_check" />}
        {tab === "pulls" && <Pulls />}
      </div>
    </div>
  );
}
