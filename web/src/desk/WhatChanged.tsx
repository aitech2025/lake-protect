/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ArrowRight, CalendarRange, History, Layers, MapPin, Radar, Repeat, Ruler, ScanSearch } from "lucide-react";
import { fmtDate } from "../api";
import { AuthImage } from "../components/Bits";
import { Segmented } from "../components/Segmented";

/** A land cover as a small tile: its colour and its name (never colour alone). */
export function Cover({ k }: { k: string | null | undefined }) {
  const { t } = useTranslation();
  if (!k) return null;
  return <span className={`cover cover-${k}`}><i aria-hidden="true" />{t(`changed.cover.${k}`)}</span>;
}

/** Before → after, for a list row. */
export function CoverChange({ before, after }: { before?: string | null; after?: string | null }) {
  if (!before && !after) return null;
  return <span className="cover-change" data-testid="cover-change">{before && <><Cover k={before} /><ArrowRight aria-hidden="true" /></>}<Cover k={after} /></span>;
}

/**
 * The before and after images of the change, the change outlined in yellow (and filled on the newer image): a swipe,
 * or side by side. Since detect-v3 (D-090) "before" is the place's 2015 reference image and "after" is now.
 */
function Compare({ alertId, before, after, beforeLabel, afterLabel }: {
  alertId: number; before: string; after: string; beforeLabel: string; afterLabel: string;
}) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [mode, setMode] = useState<"swipe" | "pair">("swipe");
  const [cut, setCut] = useState(50);
  // The images are centred on the change (pipeline chips.window_for): zooming in brings it up close.
  const [zoom, setZoom] = useState(true);
  const beforeAlt = `${beforeLabel}, ${fmtDate(before, lang)}`;
  const afterAlt = `${afterLabel}, ${fmtDate(after, lang)}`;
  return (
    <div className="changed-compare">
      <div className="changed-tools">
        <Segmented label={t("changed.view")} value={mode} onChange={setMode}
          options={[{ value: "swipe", label: t("changed.swipe"), testId: "compare-swipe" }, { value: "pair", label: t("changed.pair"), testId: "compare-pair" }]} />
        <label className="check"><input type="checkbox" checked={zoom} onChange={(e) => setZoom(e.target.checked)} data-testid="compare-zoom" /> {t("changed.zoom")}</label>
      </div>
      {mode === "swipe" ? (
        <figure className={`swipe${zoom ? " zoomed" : ""}`} data-testid="swipe">
          <div className="swipe-stage" style={{ ["--cut" as string]: `${cut}%` }}>
            <AuthImage path={`/alerts/${alertId}/chips/after`} alt={afterAlt} className="swipe-img" />
            <div className="swipe-before"><AuthImage path={`/alerts/${alertId}/chips/before`} alt={beforeAlt} className="swipe-img" /></div>
            <span className="swipe-line" aria-hidden="true" />
            <span className="swipe-tag left">{beforeLabel} · {fmtDate(before, lang)}</span>
            <span className="swipe-tag right">{afterLabel} · {fmtDate(after, lang)}</span>
          </div>
          <input type="range" min={0} max={100} value={cut} onChange={(e) => setCut(Number(e.target.value))} aria-label={t("changed.slider")} data-testid="swipe-range" />
        </figure>
      ) : (
        <div className={`pair${zoom ? " zoomed" : ""}`} data-testid="image-pair">
          <figure><AuthImage frame path={`/alerts/${alertId}/chips/before`} alt={beforeAlt} /><figcaption><b>{beforeLabel}</b><span>{fmtDate(before, lang)}</span></figcaption></figure>
          <figure><AuthImage frame path={`/alerts/${alertId}/chips/after`} alt={afterAlt} /><figcaption><b>{afterLabel}</b><span>{fmtDate(after, lang)}</span></figcaption></figure>
        </div>
      )}
      <p className="small muted"><i className="swatch-change" aria-hidden="true" />{t("changed.outlined")}</p>
    </div>
  );
}

/**
 * What the weekly screen saw change at the place (D-084): the land cover before and after, how much,
 * where, between which looks, and whether it stayed; with the before and after images, the change
 * outlined. Each figure is the screen's own; officials decide what it means.
 */
export function WhatChanged({ a }: { a: any }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const w = a.what_changed;
  if (!w) return null;
  const zone = w.zone ? t(a.asset_type && a.asset_type !== "lake" && w.zone === "inside_ftl" ? "zone_parcel.inside_ftl" : `zone.${w.zone}`) : null;
  const facts: { icon: typeof Ruler; label: string; value: string; note?: string | null }[] = [
    { icon: Ruler, label: t("changed.size"), value: t("changed.size_value", { sqm: w.area_sq_m.toLocaleString(lang === "te" ? "te-IN" : "en-IN"), acres: w.area_acres }),
      note: w.growth_pct ? t(w.growth_pct > 0 ? "changed.growing" : "changed.shrinking", { pct: Math.abs(w.growth_pct) }) : null },
    ...(zone ? [{ icon: MapPin, label: t("changed.where"), value: zone, note: a.boundary_confirmed ? null : t("changed.boundary_estimate") }] : []),
    { icon: CalendarRange, label: t("changed.when"),
      value: w.last_clear_at ? t("changed.between", { from: fmtDate(w.last_clear_at, lang), to: fmtDate(w.first_changed_at, lang) }) : t("changed.first_seen", { date: fmtDate(w.first_changed_at, lang) }),
      note: w.window_days ? t("changed.window", { count: w.window_days }) : null },
    // detect-v3 (D-090): every place is compared with its reference image of late 2015 (or early 2016).
    ...(w.vs_reference && w.reference_at ? [{ icon: History, label: t("changed.compared"),
      value: t("changed.reference_value", { date: fmtDate(w.reference_at, lang) }),
      note: w.reference_2016 ? t("changed.reference_2016") : t("changed.reference_note") }] : []),
    { icon: Repeat, label: t("changed.stayed"), value: t("changed.looks", { count: w.looks_changed }),
      note: [w.latest_look_at ? t("changed.latest", { date: fmtDate(w.latest_look_at, lang) }) : null, w.seen_again ? t("changed.seen_again", { count: w.seen_again }) : null].filter(Boolean).join(" · ") || null },
    { icon: Radar, label: t("changed.sensor"), value: w.radar ? t("changed.radar_yes") : t("changed.optical"),
      note: w.built_without_radar ? t("changed.built_no_radar") : w.detector_confidence != null ? t("changed.confidence", { pct: Math.round(100 * w.detector_confidence) }) : null },
  ];
  return (
    <section className="panel what-changed" data-testid="what-changed" aria-labelledby="what-changed-title">
      <div className="changed-head">
        <h2 className="title-s" id="what-changed-title"><ScanSearch aria-hidden="true" />{t("changed.title")}</h2>
        <span className="small muted"><Layers aria-hidden="true" />{t("changed.source")}</span>
      </div>
      <p className="changed-headline" data-testid="changed-headline">
        <CoverChange before={w.cover_before} after={w.cover_after} />
        <b>{t(`change.${w.change_type}`)}</b>
      </p>
      <p className="changed-sentence">{t(`changed.means.${w.change_type}`, { defaultValue: "" })}</p>
      <dl className="changed-facts">
        {facts.map((f) => {
          const I = f.icon;
          return (
            <div key={f.label}>
              <dt><I aria-hidden="true" />{f.label}</dt>
              <dd><b>{f.value}</b>{f.note && <small>{f.note}</small>}</dd>
            </div>
          );
        })}
      </dl>
      {w.has_images && (
        <Compare alertId={a.id}
          before={w.before_image_at ?? w.last_clear_at ?? w.first_changed_at} after={w.after_image_at ?? w.first_changed_at}
          beforeLabel={w.vs_reference ? t("changed.reference") : t("detail.before")}
          afterLabel={w.vs_reference ? t("changed.now") : t("detail.after")} />
      )}
    </section>
  );
}
