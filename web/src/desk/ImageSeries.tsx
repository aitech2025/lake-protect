/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Images, RefreshCw, Satellite, X, ZoomIn } from "lucide-react";
import { api, fmtDate, fmtDateTime } from "../api";
import { isCasework, isFieldOfficer, useAuth } from "../auth";
import { AuthImage, useAsync } from "../components/Bits";
import { TemporalAnalysis, type Analysis } from "./TemporalAnalysis";

// `outline`: the incident's polygon drawn in yellow on the picture (D-087): the change the screen found, or the reported spot.
type Frame = { n: number; date: string; source: string; sensor: string; scene_id: string; cloud_pct: number | null; clear_pct: number | null; resolution_m: number; bands: string; note?: string | null; has_image: boolean; outline?: "detected_change" | "reported_spot" | null };
type Scene = { id: string; collection: string; date: string | null; online: boolean; cloud_pct: number | null; clear_pct?: number | null; in_window?: boolean };
// A close-up frame that is only the product's preview around the place (D-079), or one from before the months asked.
const isQuickLook = (f: Frame) => (f.bands ?? "").startsWith("quick look");
const isOlder = (f: Frame) => f.note === "before the months asked";
type Series = {
  id: number; requested_by: string | null; requested_at: string; months: number; start_date: string; end_date: string; with_isro: boolean;
  reason: string; status: "pending" | "done" | "failed"; attempts: number; done_at: string | null; detail: string | null; frames: Frame[]; isro_scenes: Scene[];
  standard_done?: boolean;
  analysis?: Analysis | null;
};

/** What the yellow outline on the pictures is (D-087), with the boundary and buffer colours. */
function OutlineKey({ frames }: { frames: Frame[] }) {
  const { t } = useTranslation();
  const kind = frames.find((f) => f.outline)?.outline;
  if (!kind) return null;
  return (
    <p className="small muted series-outline" data-testid="series-outline">
      <i className="swatch-change" aria-hidden="true" />{t(kind === "reported_spot" ? "series.outline_spot" : "series.outline_change")} {t("series.outline_rest")}
    </p>
  );
}
const MONTHS = [1, 3, 6, 12];
type Opened = { alertId: number; series: number; frame: Frame };

/** The worker's notes, one per view: "Sentinel-2: …" for the standard view, "ISRO: …" for the close-up. */
function notes(detail: string | null): { standard: string | null; closeup: string | null; other: string | null } {
  if (!detail) return { standard: null, closeup: null, other: null };
  if (!detail.startsWith("Sentinel-2:")) return { standard: null, closeup: null, other: detail };
  const at = detail.indexOf(" ISRO: ");
  return at < 0 ? { standard: detail, closeup: null, other: null } : { standard: detail.slice(0, at), closeup: detail.slice(at + 1), other: null };
}

/** A row of pictures, newest first; each opens large. */
function Strip({ alertId, s, frames, onOpen }: { alertId: number; s: Series; frames: Frame[]; onOpen: (f: Frame) => void }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  return (
    <ol className="series-strip" aria-label={t("series.pictures")}>
      {frames.map((f) => (
        <li key={f.n}>
          <button type="button" className="series-thumb" onClick={() => onOpen(f)} aria-label={t("series.open", { date: fmtDate(f.date, lang) })}>
            {f.has_image && <AuthImage path={`/alerts/${alertId}/image-series/${s.id}/frames/${f.n}`} alt="" className="series-img" />}
          </button>
          <span className="series-cap">
            <b>{fmtDate(f.date, lang)}</b>
            <span>{isQuickLook(f) ? t("series.quicklook", { pct: Math.round(f.clear_pct ?? 0) })
              : isOlder(f) ? t("series.older")
              : f.clear_pct != null ? t("series.clear", { pct: Math.round(f.clear_pct) }) : t("series.pixels", { m: f.resolution_m })}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

/**
 * One image series (D-078): who asked and why, then two views of the place. The standard view is the
 * Sentinel-2 pictures, every clear look, which come first; the close-up is the ISRO LISS-IV picture from
 * Bhoonidhi, sharper but rarer, which can take longer to fetch.
 */
function SeriesCard({ alertId, s, onOpen, code }: { alertId: number; s: Series; onOpen: (f: Frame) => void; code?: string | null }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const standard = s.frames.filter((f) => f.source !== "bhoonidhi");
  const closeup = s.frames.filter((f) => f.source === "bhoonidhi");
  const note = notes(s.detail);
  const pending = s.status === "pending";
  const standardIn = !pending || !!s.standard_done;
  return (
    <article className="series" data-testid={`series-${s.id}`}>
      <header className="series-head">
        <span className={`pill ${s.status === "done" ? "ok" : s.status === "failed" ? "open" : "review"}`} data-testid="series-status">
          {pending && standardIn ? t("series.status.closeup_coming") : t(`series.status.${s.status}`)}
        </span>
        {code && <Link to={`/alerts/${alertId}`} className="mono small">{code}</Link>}
        <span className="small">{t("series.window", { from: fmtDate(s.start_date, lang), to: fmtDate(s.end_date, lang) })}</span>
        <span className="small muted">{t("series.asked_by", { name: s.requested_by ?? "", date: fmtDateTime(s.requested_at, lang) })}</span>
      </header>
      <p className="small"><b>{t("series.why")}</b> {s.reason}</p>
      {pending && s.attempts > 0 && !standardIn && <p className="small muted series-waiting">{t("series.retrying", { n: s.attempts })}</p>}
      {note.other && <p className="small muted" data-testid="series-detail">{note.other}</p>}

      <section className="series-view" data-testid="series-standard" aria-label={t("series.standard")}>
        <h3 className="series-kind"><Satellite aria-hidden="true" />{t("series.standard")}<small>{t("series.standard_sub")}</small></h3>
        {!standardIn ? <p className="small muted series-waiting">{t("series.standard_wait")}</p>
          : standard.length > 0 ? <Strip alertId={alertId} s={s} frames={standard} onOpen={onOpen} />
          : <p className="banner warn small">{t("series.none_clear")}</p>}
        <OutlineKey frames={s.frames} />
        {note.standard && <p className="small muted">{note.standard}</p>}
      </section>

      {s.analysis ? (
        <section className="series-view" data-testid="series-analysis"><TemporalAnalysis analysis={s.analysis} /></section>
      ) : pending && standardIn && s.frames.some((f) => f.outline) ? (
        <p className="small muted series-waiting" data-testid="analysis-wait">{t("series.analysis.wait")}</p>
      ) : null}

      {s.with_isro && (
        <section className="series-view" data-testid="series-closeup" aria-label={t("series.closeup")}>
          <h3 className="series-kind"><ZoomIn aria-hidden="true" />{t("series.closeup")}<small>{t("series.closeup_sub")}</small></h3>
          {closeup.length > 0 ? <Strip alertId={alertId} s={s} frames={closeup} onOpen={onOpen} />
            : pending ? <p className="small muted series-waiting">{standardIn ? t("series.closeup_wait") : t("series.closeup_after")}</p>
            : <p className="small muted">{t(s.isro_scenes.some((sc) => sc.in_window !== undefined) ? "series.none_closeup" : "series.none_closeup_window")}</p>}
          {note.closeup && <p className="small muted">{note.closeup}</p>}
          {s.isro_scenes.length > 0 && (
            <details className="series-isro">
              <summary className="small">{t("series.isro_found", { n: s.isro_scenes.length })}</summary>
              <table className="grid compact">
                <thead><tr><th>{t("series.col.date")}</th><th>{t("series.col.in_window")}</th><th>{t("series.col.collection")}</th><th>{t("series.col.online")}</th><th>{t("series.col.clear")}</th><th>{t("series.col.id")}</th></tr></thead>
                <tbody>{s.isro_scenes.map((sc) => (
                  <tr key={sc.id}><td>{sc.date ? fmtDate(sc.date, lang) : "–"}</td><td>{sc.in_window === false ? t("series.before_short") : t("series.yes")}</td><td className="small">{sc.collection}</td><td>{sc.online ? t("series.yes") : t("series.order")}</td><td>{sc.clear_pct != null ? `${Math.round(sc.clear_pct)}%` : "–"}</td><td className="mono small">{sc.id}</td></tr>
                ))}</tbody>
              </table>
            </details>
          )}
        </section>
      )}
    </article>
  );
}

/** One picture, large, with what it is; closes on Escape, a click outside, or the button. */
function FrameViewer({ open, onClose }: { open: Opened; onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const f = open.frame;
  return (
    <div className="series-lightbox" role="dialog" aria-modal="true" aria-label={fmtDate(f.date, lang)} onClick={onClose}
      onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}>
      <figure onClick={(e) => e.stopPropagation()}>
        <AuthImage path={`/alerts/${open.alertId}/image-series/${open.series}/frames/${f.n}`} alt={`${t("series.title")}, ${fmtDate(f.date, lang)}`} className="series-big" />
        <figcaption>
          <b>{t(isQuickLook(f) ? "series.quicklook_title" : f.source === "bhoonidhi" ? "series.closeup" : "series.standard")}, {fmtDate(f.date, lang)}</b> · {f.sensor} · {t("series.pixels", { m: f.resolution_m })} · {f.bands}
          {f.clear_pct != null && <> · {t("series.clear", { pct: Math.round(f.clear_pct) })}</>}
          {f.outline && <div className="small"><i className="swatch-change" aria-hidden="true" />{t(f.outline === "reported_spot" ? "series.outline_spot" : "series.outline_change")}</div>}
          <div className="mono small">{f.scene_id}</div>
        </figcaption>
        <button type="button" className="btn secondary sm" onClick={onClose} autoFocus><X aria-hidden="true" />{t("series.close")}</button>
      </figure>
    </div>
  );
}

/** The image series asked for on a location's incidents, on the location's imagery tab. */
export function LocationImageSeries({ assetId }: { assetId: number }) {
  const { t } = useTranslation();
  const { data } = useAsync(() => api<{ items: (Series & { alert_id: number; alert_code: string | null })[] }>(`/alerts/image-series/by-location/${assetId}`), [assetId]);
  const [open, setOpen] = useState<Opened | null>(null);
  const items = data?.items ?? [];
  return (
    <section className="panel image-series" data-testid="location-image-series" aria-labelledby="location-series-title">
      <h2 className="title-s" id="location-series-title"><Images aria-hidden="true" />{t("series.location_title")}</h2>
      <p className="small muted">{t("series.location_lede")}</p>
      {data && items.length === 0 && <p className="small muted">{t("series.location_none")}</p>}
      {items.map((s) => <SeriesCard key={s.id} alertId={s.alert_id} code={s.alert_code} s={s} onOpen={(frame) => setOpen({ alertId: s.alert_id, series: s.id, frame })} />)}
      {open && <FrameViewer open={open} onClose={() => setOpen(null)} />}
    </section>
  );
}

/**
 * The latest and past months of satellite images of the incident's place (D-074, D-078): an ad hoc run on
 * top of the weekly screen, in two views. The officers working the incident ask; the satellite worker
 * sends the standard view first and adds the close-up when it has it.
 */
export function ImageSeriesPanel({ a }: { a: any }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { data, reload } = useAsync(() => api<{ items: Series[] }>(`/alerts/${a.id}/image-series`), [a.id]);
  const [months, setMonths] = useState(3);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Opened | null>(null);
  const items = data?.items ?? [];
  const pending = items.some((s) => s.status === "pending");
  const canAsk = isCasework(user) || (isFieldOfficer(user) && a.assignment?.open && a.assignment.field_officer_id === user?.id);

  // While images are being fetched, look again every 5 seconds: the standard view shows the moment it is in.
  useEffect(() => {
    if (!pending) return;
    const id = window.setInterval(reload, 5_000);
    return () => window.clearInterval(id);
  }, [pending, reload]);

  const ask = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(`/alerts/${a.id}/image-series`, { json: { months, with_isro: true, reason } });
      setReason("");
      reload();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel image-series" data-testid="image-series" aria-labelledby="image-series-title">
      <div className="person-head">
        <h2 className="title-s" id="image-series-title"><Images aria-hidden="true" />{t("series.title")}</h2>
        {pending && <button type="button" className="btn quiet sm" onClick={reload}><RefreshCw aria-hidden="true" />{t("series.refresh")}</button>}
      </div>
      <p className="small muted">{t("series.lede")}</p>

      {canAsk && !pending && (
        <form className="series-form" onSubmit={(e) => void ask(e)} data-testid="series-form">
          <label className="field">{t("series.months")}
            <select value={months} onChange={(e) => setMonths(Number(e.target.value))} data-testid="series-months">
              {MONTHS.map((m) => <option key={m} value={m}>{t("series.months_n", { count: m })}</option>)}
            </select>
          </label>
          <label className="field wide">{t("series.reason")}
            <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("series.reason_hint")} maxLength={1000} data-testid="series-reason" />
          </label>
          <div className="form-actions wide">
            <button className="btn" disabled={busy || reason.trim().length < 3} data-testid="series-submit"><Images aria-hidden="true" />{t("series.ask")}</button>
            <span className="small muted">{t("series.when")}</span>
          </div>
          {error && <p className="banner stop wide" role="alert">{error}</p>}
        </form>
      )}

      {items.map((s) => <SeriesCard key={s.id} alertId={a.id} s={s} onOpen={(frame) => setOpen({ alertId: a.id, series: s.id, frame })} />)}
      {items.some((s) => s.status === "done" && s.frames.length > 0) && <p className="small muted">{t("series.next")}</p>}
      {open && <FrameViewer open={open} onClose={() => setOpen(null)} />}
    </section>
  );
}
