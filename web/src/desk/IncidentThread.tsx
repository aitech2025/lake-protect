/* eslint-disable @typescript-eslint/no-explicit-any */
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  ArrowRight, Bell, CheckCheck, CircleDot, ClipboardCheck, FilePlus2, FileText, Footprints, Gauge, Gavel, Images, MapPin,
  MessageSquareText, Satellite, Send, ShieldCheck, StickyNote, ZoomIn, type LucideIcon,
} from "lucide-react";
import { fmtDate } from "../api";

type Tone = "citizen" | "notify" | "ack" | "step" | "field" | "decision" | "sat" | "plain";
type Item = { id: string | number; at: string; icon: LucideIcon; tone: Tone; title: string; who: string | null; note?: string | null; quote?: boolean };

/** Shown at first; the earlier events wait behind a button. */
const SHOWN = 8;
// Bookkeeping the thread leaves to the full history below it.
const HIDDEN = new Set(["alert.created_duplicate", "evidence.verified"]);

function time(iso: string, lang: string): string {
  return new Date(iso).toLocaleTimeString(lang === "te" ? "te-IN" : "en-IN", { hour: "2-digit", minute: "2-digit" });
}

/** One event in plain words: an icon, a colour by kind, a title, who did it and what they wrote. */
function describe(e: any, t: (k: string, o?: any) => string, lang: string): Omit<Item, "id" | "at"> | null {
  const d = e.details ?? {};
  const by = e.actor_role !== "system" ? e.actor : null;
  const names = (d.recipient_names ?? []).join(", ");
  const citizenNote = lang === "te" ? d.note_te ?? d.note : d.note;
  switch (e.action) {
    case "report.received":
      return { icon: MessageSquareText, tone: "citizen", title: t("thread.report_received", { ref: d.ref, channel: t(`reports.channel.${d.channel}`, { defaultValue: d.channel }) }), who: null };
    case "citizen.incident_opened":
      return { icon: FilePlus2, tone: "step", title: t("thread.opened_citizen", { ref: d.ref }), who: null };
    case "alert.created":
      return { icon: FilePlus2, tone: "step", title: t("thread.opened"), who: null };
    case "alert.transition":
      if (["CONFIRMED", "DISMISSED", "CLOSED"].includes(d.to)) return { icon: Gavel, tone: "decision", title: t("thread.decided", { to: t(`state.${d.to}`) }), who: by, note: d.note, quote: true };
      return { icon: ArrowRight, tone: "step", title: t("thread.moved", { to: t(`state.${d.to}`) }), who: by, note: d.note && d.note !== "Review in progress" ? d.note : null, quote: true };
    case "incident.acknowledged":
    case "notification.acknowledged":
      return { icon: CheckCheck, tone: "ack", title: t("thread.acknowledged"), who: by };
    case "incident.reviewed":
      return { icon: ClipboardCheck, tone: "step", title: t("thread.reviewed", { outcome: t(`review.outcome.${d.outcome}`, { defaultValue: d.outcome }) }), who: by, note: d.note, quote: true };
    case "incident.assigned":
      return { icon: MapPin, tone: "field", title: t("thread.assigned", { name: d.field_officer }), who: by, note: d.note, quote: true };
    case "incident.field_reported":
      return { icon: Footprints, tone: "field", title: t("thread.field_reported", { outcome: t(`case.outcome.${d.outcome}`, { defaultValue: d.outcome }) }), who: by,
        note: d.photos ? t("thread.photos", { count: d.photos }) : null };
    case "incident.recommended":
      return { icon: Gavel, tone: "decision", title: t("thread.recommended", { rec: t(`case.rec.${d.recommendation}`, { defaultValue: d.recommendation }) }), who: by, note: d.note, quote: true };
    case "incident.note":
      return { icon: StickyNote, tone: "plain", title: t("thread.note"), who: by, note: d.text, quote: true };
    case "incident.satellite_look_requested":
      return { icon: Satellite, tone: "sat", title: t("thread.look_asked"), who: by };
    case "citizen.satellite_look":
      return { icon: Satellite, tone: "sat", title: t(`thread.look.${d.result}`, { defaultValue: t("thread.look.other") }),
        who: null, note: d.after_date ? t("thread.look_upto", { date: fmtDate(d.after_date, lang) }) : null };
    case "incident.image_series_requested":
      return { icon: Images, tone: "sat", title: t("thread.images_asked", { count: d.months }), who: by, note: d.reason, quote: true };
    case "incident.image_series_standard":
      return { icon: Images, tone: "sat", title: t("thread.images_standard", { count: d.frames ?? 0 }), who: null };
    case "incident.image_series_done":
      return { icon: Images, tone: "sat", title: t("thread.images_ready", { count: (d.dates ?? []).length }), who: null };
    case "incident.image_series_failed":
      return { icon: Images, tone: "sat", title: t("timeline.incident.image_series_failed"), who: null };
    case "incident.image_series_analysis":
      return { icon: Images, tone: "sat", title: d.error ? t("thread.analysis_failed") : t("thread.analysis", { count: d.looks ?? 0 }), who: null,
        note: d.change ? t("thread.analysis_change", { from: t(`changed.cover.${d.change.from_cover}`, { defaultValue: d.change.from_cover ?? "" }),
          to: t(`changed.cover.${d.change.to_cover}`, { defaultValue: d.change.to_cover }), since: fmtDate(d.change.since, lang) })
          : d.latest_cover ? t("thread.analysis_same", { cover: t(`changed.cover.${d.latest_cover}`, { defaultValue: d.latest_cover }) }) : null };
    case "incident.field_report_checked":
      return { icon: ClipboardCheck, tone: "field", title: t("thread.field_checked", { score: Math.round(d.score), band: t(`fieldcheck.band.${d.band}`) }), who: null,
        note: d.attention?.length ? t("thread.field_checked_look", { count: d.attention.length }) : null };
    case "imagery.requested":
      return { icon: ZoomIn, tone: "sat", title: t("thread.closeup_ordered"), who: by, note: d.note, quote: true };
    case "incident.risk_scored":
      return { icon: Gauge, tone: "plain", title: t("thread.risk", { score: Math.round(d.score), band: t(`risk.band.${d.band}`), level: t(`risk.level.${d.confidence}`) }),
        who: null, note: t(`risk.stage_short.${d.stage}`) };
    case "evidence.generated":
      return { icon: ShieldCheck, tone: "plain", title: t("thread.evidence"), who: by };
    case "incident.legal_records_attached":
    case "incident.document_attached":
    case "document.added":
      return { icon: FileText, tone: "plain", title: t(`timeline.${e.action}`), who: by };
  }
  if (e.action.startsWith("notify.")) {
    const key = `timeline.${e.action}`;
    const what = t(key) === key ? t("thread.notified_plain") : t(key);
    return { icon: Bell, tone: "notify", title: what, who: null, note: names ? t("thread.told", { names }) : null };
  }
  if (e.action.startsWith("report.")) {
    // What the citizen was told: the acknowledgement and each update they receive.
    return { icon: Send, tone: "citizen", title: t("thread.citizen_told", { ref: d.ref }), who: null, note: citizenNote, quote: true };
  }
  const key = `timeline.${e.action}`;
  return { icon: CircleDot, tone: "plain", title: t(key) === key ? e.action : t(key), who: by };
}

/**
 * The incident as a thread of events, oldest first (D-078): the citizen's report and what they were
 * told, who was notified and who acknowledged, the field visit, the satellite looks and the decision,
 * each with its date and time. The full history, with every recorded detail, stays below it.
 */
export function IncidentThread({ a }: { a: any }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [all, setAll] = useState(false);
  const items: Item[] = useMemo(() => {
    const events: any[] = a.timeline ?? [];
    const fromCitizen = events.some((e) => e.action === "citizen.incident_opened");
    return events
      .filter((e) => !HIDDEN.has(e.action) && !(fromCitizen && e.action === "alert.created"))
      .map((e) => { const x = describe(e, t, lang); return x ? { id: e.id, at: e.at, ...x } : null; })
      .filter((x): x is Item => !!x)
      // A step that repeats the note of the one just before it (the same moment) shows it once.
      .map((x, i, all) => (i > 0 && x.note && all[i - 1].at === x.at && all[i - 1].note === x.note ? { ...x, note: null } : x));
  }, [a.timeline, t, lang]);
  const shown = all ? items : items.slice(-SHOWN);
  const hidden = items.length - shown.length;
  let day = "";

  return (
    <section className="section panel incident-thread" data-testid="incident-thread" aria-labelledby="thread-title">
      <div className="person-head">
        <h2 className="title-s" id="thread-title">{t("thread.title")}</h2>
        <span className="small muted">{t("thread.count", { count: items.length })}</span>
      </div>
      {hidden > 0 && <button type="button" className="btn quiet sm thread-more" onClick={() => setAll(true)} data-testid="thread-earlier">{t("thread.earlier", { count: hidden })}</button>}
      <ol className="thread">
        {shown.map((x, i) => {
          const d = fmtDate(x.at, lang);
          const newDay = d !== day;
          day = d;
          const Icon = x.icon;
          return (
            <li key={x.id} className={`thread-item tone-${x.tone}${i === shown.length - 1 ? " latest" : ""}`} data-testid="thread-item">
              {newDay && <p className="thread-day">{d}</p>}
              <div className="thread-row">
                <span className="thread-dot" aria-hidden="true"><Icon /></span>
                <div className="thread-body">
                  <p className="thread-title"><b>{x.title}</b></p>
                  <p className="thread-meta"><time dateTime={x.at}>{time(x.at, lang)}</time>{x.who ? ` · ${x.who}` : ""}</p>
                  {x.note && (x.quote ? <blockquote className="thread-note">{x.note}</blockquote> : <p className="thread-meta">{x.note}</p>)}
                </div>
              </div>
            </li>
          );
        })}
      </ol>
      {items.length === 0 && <p className="small muted">{t("thread.none")}</p>}
    </section>
  );
}
