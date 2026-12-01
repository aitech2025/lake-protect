import { useMemo, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, Bell, BellOff, ChevronRight, CircleCheck, ClipboardList, Eye, FilePlus2, MapPin, MessageSquareText, Satellite, ScanSearch, TriangleAlert, type LucideIcon } from "lucide-react";
import { api, type DashRow, type Figures, type Overview, type Tone } from "../api";
import { isAdmin, isFieldOfficer, useAuth } from "../auth";
import { useAsync, usePageTitle } from "../components/Bits";
import { MapView, type Pin } from "../components/MapView";
import { PageState, TableRegion } from "../components/PageState";
import "./dashboard.css";

const LEVELS = ["district", "mandal", "village"] as const;

/** Status colours (reserved: never used for anything else on this page), each shown with a label and a mark. */
export const TONE: Record<Tone, { colour: string; mark: string }> = {
  waiting: { colour: "#c94b4b", mark: "!" },
  open: { colour: "#d69b32", mark: "!" },
  changed: { colour: "#167c80", mark: "+" },
  no_look: { colour: "#7b8794", mark: "–" },
  quiet: { colour: "#27845a", mark: "✓" },
};

function query(params: Record<string, string | undefined>): string {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => v !== undefined && v !== "" && q.set(k, v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** The incident list behind a number: the same area, and the same rule the number was counted with. */
function incidentsLink(area: Record<string, string>, rule: Record<string, string>): string {
  return `/alerts${query({ ...area, ...rule })}`;
}

export function Dashboard() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { user } = useAuth();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const area: Record<string, string> = {};
  LEVELS.forEach((k) => {
    const v = params.get(k);
    if (v !== null) area[k] = v;
  });
  const key = query(area);
  const { data, error, status, loading, reload } = useAsync(() => api<Overview>(`/dashboard${query(area)}`), [key]);
  usePageTitle(t("dashboard.title"));

  const go = (p: Record<string, string>) => setParams(p);
  const areaName = (name: string) => (name === "-" ? t("dashboard.not_recorded") : name);
  const pins: Pin[] = useMemo(
    () =>
      (data?.pins ?? []).map((p) => ({
        id: p.asset_id,
        lon: p.lon,
        lat: p.lat,
        colour: TONE[p.tone].colour,
        label: `${lang === "te" && p.name_te ? p.name_te : p.name}: ${t(`dashboard.tone.${p.tone}`)}`,
        // Only the places waiting longest carry a name on the map; the legend explains the colours.
        big: p.tone === "waiting",
        onClick: () => nav(`/assets/${p.asset_id}`),
      })),
    [data, lang, nav, t],
  );

  // The map fits its locations clear of the legend and the note drawn over it.
  const legendRef = useRef<HTMLDivElement>(null);
  const noteRef = useRef<HTMLParagraphElement>(null);
  const mapPanels = useMemo(() => [legendRef, noteRef], []);

  const f = data?.figures;
  const parent: { to: Record<string, string>; label: string } | null =
    area.village && area.mandal && area.district ? { to: { district: area.district, mandal: area.mandal }, label: t("dashboard.back_mandal", { mandal: areaName(area.mandal) }) }
    : area.mandal && area.district ? { to: { district: area.district }, label: t("dashboard.back_district", { district: areaName(area.district) }) }
    : area.district ? { to: {}, label: t("dashboard.back_overview") } : null;
  return (
    <div className="page dashboard" data-testid="dashboard">
      <div className="page-head">
        <div>
          <h1>{t("dashboard.title")}</h1>
          <p className="muted">{data ? (data.week ? t("dashboard.lede", { week: data.week }) : t("dashboard.no_week")) : " "}</p>
        </div>
        {data && !isAdmin(user) && data.my_areas.length > 0 && (
          <div className="chips" role="group" aria-label={t("dashboard.my_area")}>
            <span className="small muted">{t("dashboard.my_area")}</span>
            {data.my_areas.map((a) => {
              const p: Record<string, string> = a.mandal ? { district: a.district, mandal: a.mandal } : { district: a.district };
              return (
                <button key={`${a.district}/${a.mandal}`} className="chip" aria-pressed={query(p) === key} onClick={() => go(p)} data-testid="my-area">
                  {a.mandal ? `${a.mandal}, ${a.district}` : a.district}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {data && (
        <nav className="drill" aria-label={t("dashboard.path")} data-testid="dash-path">
          {parent && (
            <button className="btn secondary sm drill-back" onClick={() => go(parent.to)}>
              <ArrowLeft aria-hidden="true" />{parent.label}
            </button>
          )}
          <ol>
            {data.path.map((p, i) => (
              <li key={p.level}>
                {i > 0 && <ChevronRight className="drill-sep" size={14} aria-hidden="true" />}
                {i === data.path.length - 1 ? <b aria-current="page">{areaName(p.name)}</b> : <button className="btn quiet" onClick={() => go(p.params)}>{areaName(p.name)}</button>}
              </li>
            ))}
          </ol>
        </nav>
      )}
      <PageState loading={loading && !data} error={error} status={status} onRetry={reload} />
      {data && f && !error && (
        <>
          <FigureRow f={f} area={data.filters} week={data.week} trend={data.trend} />
          <p className="by-kind" data-testid="by-category">
            <span className="muted">{t("dashboard.by_category")}</span>
            {data.by_category.map((c) => (
              <span key={c.name} className={c.status === "live" ? "" : "planned"}>
                {lang === "te" ? c.label.te : c.label.en} <b className="mono">{c.status === "live" ? c.watched : t("dashboard.planned")}</b>
              </span>
            ))}
          </p>
          <div className="dash-grid">
            <div className="mapbox dash-map">
              <MapView pins={pins} testId="dashboard-map" avoid={mapPanels} />
              <div className="legend" aria-label={t("dashboard.legend")} ref={legendRef}>
                {(Object.keys(TONE) as Tone[]).map((k) => (
                  <span key={k}><i className="pin" style={{ background: TONE[k].colour }} />{t(`dashboard.tone.${k}`)}</span>
                ))}
              </div>
              {data.area_source && <p className="map-note" ref={noteRef}>{t("dashboard.area_source")}</p>}
            </div>
            <Trend data={data} />
          </div>
          <Children data={data} onOpen={(row) => (row.kind === "asset" ? nav(`/assets/${row.asset_id}`) : go(row.params))} />
        </>
      )}
    </div>
  );
}

type Trendline = Overview["trend"];

/** A share as a thin bar: how many of the total, drawn and said. */
function Share({ n, total, label }: { n: number; total: number; label: string }) {
  const pct = total ? Math.round((100 * n) / total) : 0;
  return (
    <span className="fig-share">
      <span className="fig-share-track" aria-hidden="true"><span className="fig-share-fill" style={{ width: `${pct}%` }} /></span>
      <span className="fig-share-text">{label}</span>
    </span>
  );
}

/** One measure over the last weeks, the latest week marked: a summary of the full chart beside the map. */
function Sparkline({ values, weeks, label }: { values: number[]; weeks: string[]; label: string }) {
  const { t } = useTranslation();
  if (values.length < 2) return null;
  const W = 160, H = 34, pad = 4;
  const max = Math.max(1, ...values);
  const x = (i: number) => pad + ((W - 2 * pad) * i) / (values.length - 1);
  const y = (v: number) => H - pad - ((H - 2 * pad) * v) / max;
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const area = `${line} L${x(values.length - 1).toFixed(1)},${H - pad} L${x(0).toFixed(1)},${H - pad} Z`;
  const last = values.length - 1;
  return (
    <span className="fig-spark">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${label}: ${weeks.map((w, i) => `${w} ${values[i]}`).join(", ")}`}>
        <path className="fig-spark-area" d={area} />
        <path className="fig-spark-line" d={line} pathLength={1} />
        <circle className="fig-spark-dot" cx={x(last)} cy={y(values[last])} r={3.2} />
      </svg>
      <span className="fig-spark-text">{t("dashboard.spark", { n: values.length })}</span>
    </span>
  );
}

/** A share as a ring, with the figure in the middle. */
function Ring({ pct, label }: { pct: number; label: string }) {
  const r = 46, c = 2 * Math.PI * r;
  return (
    <svg className="fig-ring" viewBox="0 0 120 120" role="img" aria-label={label}>
      <circle className="fig-ring-track" cx="60" cy="60" r={r} />
      <circle className="fig-ring-value" cx="60" cy="60" r={r} strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)}
        style={{ ["--ring-c" as string]: c }} transform="rotate(-90 60 60)" />
      <text x="60" y="68" textAnchor="middle" className="fig-ring-text">{pct}%</text>
    </svg>
  );
}

type Tile = { k: string; n: number; to: string; icon: LucideIcon; tone?: Tone; small?: string; visual?: ReactNode; stage?: number };

function TileLink({ x }: { x: Tile }) {
  const { t } = useTranslation();
  const Icon = x.icon;
  return (
    <Link to={x.to} className={`fig-tile metric-${x.k}${x.tone ? ` tone-${x.tone}` : ""}`} data-testid={`fig-${x.k}`}>
      <span className="fig-tile-head">
        {x.stage !== undefined ? <i className={`fig-swatch stage-${x.stage}`} aria-hidden="true" /> : <Icon size={15} aria-hidden="true" />}
        <span className="fig-tile-label">{t(`dashboard.figure.${x.k}`)}</span>
      </span>
      <b className="fig-num">{x.tone && <i className="tone-dot" style={{ background: TONE[x.tone].colour }} aria-hidden="true" />}{x.n}</b>
      {x.small && <small>{x.small}</small>}
      {x.visual}
    </Link>
  );
}

function FigureRow({ f, area, week, trend }: { f: Figures; area: Record<string, string>; week: string | null; trend: Trendline }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const ack = f.ack_considered ? Math.round((100 * f.ack_on_time) / f.ack_considered) : null;
  const weeks = trend.map((w) => w.week);
  // A field officer has no Locations page: their places open on the map (D-081).
  const weekTiles: Tile[] = [
    { k: "assets", n: f.assets, to: isFieldOfficer(user) ? `/map${query(area)}` : `/assets${query(area)}`, icon: MapPin,
      visual: <Share n={f.boundary_confirmed} total={f.assets} label={t("dashboard.boundary", { n: f.boundary_confirmed, total: f.assets })} /> },
    { k: "clear_look", n: f.clear_look, to: `/map${query(area)}`, icon: Eye,
      visual: <Share n={f.clear_look} total={f.assets} label={f.no_clear_look ? t("dashboard.no_clear_look", { n: f.no_clear_look }) : t("dashboard.of_total", { n: f.clear_look, total: f.assets })} /> },
    { k: "changed", n: f.changed, to: incidentsLink(area, week ? { week } : {}), icon: ScanSearch, tone: f.changed ? "changed" : undefined,
      visual: <Sparkline values={trend.map((w) => w.changed)} weeks={weeks} label={t("dashboard.trend.changed")} /> },
    { k: "new_incidents", n: f.new_incidents, to: week ? incidentsLink(area, { week }) : `/alerts${query(area)}`, icon: FilePlus2,
      visual: <Sparkline values={trend.map((w) => w.new_incidents)} weeks={weeks} label={t("dashboard.trend.new_incidents")} /> },
  ];
  // The stages an incident moves through, in order: one hue, lighter to darker as it moves on.
  const stages: Tile[] = [
    { k: "open", n: f.open, to: incidentsLink(area, { state: "OPEN" }), icon: ClipboardList, stage: 1 },
    { k: "under_review", n: f.under_review, to: incidentsLink(area, { state: "UNDER_REVIEW,FIELD_VISIT,FIELD_REPORTED" }), icon: ClipboardList, stage: 2,
      small: f.field_visit ? t("dashboard.on_field_visit", { n: f.field_visit }) : undefined },
    { k: "awaiting_approval", n: f.awaiting_approval, to: incidentsLink(area, { state: "RECOMMENDED" }), icon: ClipboardList, stage: 3 },
    { k: "confirmed", n: f.confirmed, to: incidentsLink(area, { state: "CONFIRMED" }), icon: ClipboardList, stage: 4 },
  ];
  const inProgress = stages.reduce((sum, s) => sum + s.n, 0);
  // The tiles: the stages, with "awaiting approval" left to the bar, and the incidents citizens reported still to decide (D-077).
  const caseTiles: Tile[] = [
    stages[0],
    stages[1],
    { k: "citizen", n: f.citizen, to: incidentsLink(area, { origin: "citizen", state: "OPEN,UNDER_REVIEW,FIELD_VISIT,FIELD_REPORTED,RECOMMENDED" }), icon: MessageSquareText },
    stages[3],
  ];
  return (
    <div className="dash-figures" data-testid="dash-figures">
      <section className="fig-card fig-week" aria-labelledby="fig-week-label">
        <header className="fig-card-head">
          <span className="fig-card-icon" aria-hidden="true"><Satellite size={18} /></span>
          <h2 id="fig-week-label">{t("dashboard.group.week")}</h2>
          {week && <span className="fig-chip">{t("dashboard.week_chip", { week })}</span>}
        </header>
        <div className="fig-grid">{weekTiles.map((x) => <TileLink key={x.k} x={x} />)}</div>
      </section>

      <section className="fig-card fig-casework" aria-labelledby="fig-casework-label">
        <header className="fig-card-head">
          <span className="fig-card-icon" aria-hidden="true"><ClipboardList size={18} /></span>
          <h2 id="fig-casework-label">{t("dashboard.group.casework")}</h2>
          <span className="fig-chip">{t("dashboard.in_progress", { n: inProgress })}</span>
        </header>
        <div className="fig-stages" role="img" aria-label={`${t("dashboard.stages_label")}: ${stages.map((s) => `${t(`dashboard.figure.${s.k}`)} ${s.n}`).join(", ")}`}>
          {inProgress === 0 ? <span className="fig-stage empty" /> : stages.filter((s) => s.n > 0).map((s) => (
            <span key={s.k} className={`fig-stage stage-${s.stage}`} style={{ flexGrow: s.n }} title={`${t(`dashboard.figure.${s.k}`)}: ${s.n}`} />
          ))}
        </div>
        <div className="fig-grid">{caseTiles.map((x) => <TileLink key={x.k} x={x} />)}</div>
        <Link to={incidentsLink(area, { waiting: "true" })} className={`fig-callout ${f.waiting ? "late" : "ok"}`} data-testid="fig-waiting">
          {f.waiting ? <TriangleAlert size={16} aria-hidden="true" /> : <CircleCheck size={16} aria-hidden="true" />}
          {f.waiting ? <span><b>{f.waiting}</b> {t("dashboard.figure.waiting")}</span> : <span>{t("dashboard.waiting_none")}</span>}
        </Link>
      </section>

      <section className="fig-card fig-notices" aria-labelledby="fig-notices-label">
        <header className="fig-card-head">
          <span className="fig-card-icon" aria-hidden="true"><Bell size={18} /></span>
          <h2 id="fig-notices-label">{t("dashboard.group.notices")}</h2>
        </header>
        <Link to="/inbox" className="fig-notice" data-testid="fig-ack">
          {ack === null ? (
            <span className="fig-empty" aria-hidden="true"><BellOff size={26} /></span>
          ) : (
            <Ring pct={ack} label={`${t("dashboard.figure.ack")}: ${ack}%`} />
          )}
          <span className="fig-tile-label">{t("dashboard.figure.ack")}</span>
          <small>{ack === null ? t("dashboard.ack_none") : t("dashboard.ack_of", { n: f.ack_on_time, total: f.ack_considered })}</small>
        </Link>
      </section>
    </div>
  );
}

/** Two single-series bar charts of the last weeks: one measure each, the latest week marked. */
function Trend({ data }: { data: Overview }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const [table, setTable] = useState(false);
  return (
    <section className="panel trend" data-testid="trend" aria-labelledby="trend-title">
      <div className="trend-head">
        <h2 className="title-s" id="trend-title">{t("dashboard.trend_title")}</h2>
        {data.trend.length > 0 && (
          <button type="button" className="btn quiet small" aria-expanded={table} onClick={() => setTable((v) => !v)}>
            {table ? t("dashboard.as_chart") : t("dashboard.as_table")}
          </button>
        )}
      </div>
      {!isFieldOfficer(user) && <Link to={`/analytics${query(data.filters)}`} className="small trend-more" data-testid="open-analytics">{t("dashboard.more_analysis")}</Link>}
      {data.trend.length === 0 ? (
        <p className="muted small">{t("dashboard.no_week")}</p>
      ) : table ? (
        <table className="grid trend-table">
          <thead>
            <tr><th>{t("dashboard.col.week")}</th><th className="num">{t("dashboard.trend.changed")}</th><th className="num">{t("dashboard.trend.new_incidents")}</th><th className="num">{t("dashboard.figure.clear_look")}</th></tr>
          </thead>
          <tbody>
            {data.trend.map((w) => <tr key={w.week}><td className="mono">{w.week}</td><td className="num">{w.changed}</td><td className="num">{w.new_incidents}</td><td className="num">{w.clear_look}</td></tr>)}
          </tbody>
        </table>
      ) : (
        <>
          <Bars title={t("dashboard.trend.changed")} rows={data.trend.map((w) => ({ week: w.week, n: w.changed }))} />
          <Bars title={t("dashboard.trend.new_incidents")} rows={data.trend.map((w) => ({ week: w.week, n: w.new_incidents }))} />
        </>
      )}
    </section>
  );
}

function Bars({ title, rows }: { title: string; rows: { week: string; n: number }[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 320, H = 108, top = 14, bottom = 20;
  const max = Math.max(1, ...rows.map((r) => r.n));
  const slot = W / rows.length;
  const bw = Math.min(20, slot - 6);
  const shown = hover ?? rows.length - 1;
  return (
    <figure className="bars">
      <figcaption>
        <span>{title}</span>
        <span className="bars-value" aria-live="polite"><span className="mono">{rows[shown].week}</span> <b>{rows[shown].n}</b></span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={`${title}: ${rows.map((r) => `${r.week} ${r.n}`).join(", ")}`} onMouseLeave={() => setHover(null)}>
        <line className="bars-grid" x1="0" x2={W} y1={top} y2={top} />
        <line className="bars-axis" x1="0" x2={W} y1={H - bottom} y2={H - bottom} />
        <text className="bars-label" x="0" y={top - 4}>{max}</text>
        {rows.map((r, i) => {
          const h = ((H - top - bottom) * r.n) / max;
          const x = i * slot + (slot - bw) / 2;
          const y = H - bottom - h;
          const rr = Math.min(3, h / 2, bw / 2);
          const d = h > 0 ? `M${x},${H - bottom} V${y + rr} Q${x},${y} ${x + rr},${y} H${x + bw - rr} Q${x + bw},${y} ${x + bw},${y + rr} V${H - bottom} Z` : "";
          const latest = i === rows.length - 1;
          return (
            <g key={r.week} onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} tabIndex={0} aria-label={`${r.week}: ${r.n}`}>
              <rect x={i * slot} y={0} width={slot} height={H} fill="transparent" />
              {d && <path d={d} className={latest ? "bar latest" : "bar"} opacity={hover === null || hover === i ? 1 : 0.5} />}
              {!d && <line className="bars-zero" x1={x} x2={x + bw} y1={H - bottom - 1} y2={H - bottom - 1} />}
              <text className="bars-label" x={i * slot + slot / 2} y={H - 5} textAnchor="middle">{r.week.slice(-3)}</text>
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

function Children({ data, onOpen }: { data: Overview; onOpen: (row: DashRow) => void }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const cols: { k: keyof Figures; rule?: Record<string, string> }[] = [
    { k: "assets" },
    { k: "clear_look" },
    { k: "changed" },
    { k: "new_incidents", rule: data.week ? { week: data.week } : undefined },
    { k: "open", rule: { state: "OPEN" } },
    { k: "under_review", rule: { state: "UNDER_REVIEW,FIELD_VISIT,FIELD_REPORTED" } },
    { k: "awaiting_approval", rule: { state: "RECOMMENDED" } },
    { k: "waiting", rule: { waiting: "true" } },
    { k: "confirmed", rule: { state: "CONFIRMED" } },
  ];
  if (data.children.length === 0) return <p className="muted section">{t("dashboard.empty")}</p>;
  return (
    <section className="section">
      <div className="section-head">
        <h2 className="title-s">{t(`dashboard.by.${data.child_level}`)}</h2>
        <span className="small muted">{t("dashboard.table_hint")}</span>
      </div>
      <TableRegion label={t(`dashboard.by.${data.child_level}`)}>
        <table className="grid dash-table" data-testid="dash-children">
          <thead>
            <tr>
              <th>{t(`dashboard.level.${data.child_level}`)}</th>
              <th>{t("dashboard.col.status")}</th>
              {cols.map((c) => <th key={c.k} className="num">{t(`dashboard.col.${c.k}`)}</th>)}
            </tr>
          </thead>
          <tbody>
            {data.children.map((row) => {
              const name = row.kind === "asset" ? (lang === "te" && row.name_te ? row.name_te : row.name) : row.name === "-" ? t("dashboard.not_recorded") : row.name;
              return (
                <tr key={`${row.kind}-${row.asset_id ?? row.name}`} data-testid={`dash-row-${row.name}`}>
                  <td>
                    <button className="row-open" onClick={() => onOpen(row)}>{name}<ChevronRight size={14} aria-hidden="true" /></button>
                    {row.kind === "asset" && row.week_status && <div className="small muted">{t(`weeks.status.${row.week_status}`)}</div>}
                    {row.kind === "asset" && row.monitored === false && <div className="small flag">{t("dashboard.not_watched")}</div>}
                  </td>
                  <td><span className="tone"><i style={{ background: TONE[row.tone].colour }} aria-hidden="true" />{t(`dashboard.tone.${row.tone}`)}</span></td>
                  {cols.map((c) => {
                    const n = row.figures[c.k];
                    const to = c.rule && n > 0 ? incidentsLink(row.kind === "asset" ? { asset_id: String(row.asset_id) } : row.params, c.rule) : null;
                    return <td key={c.k} className={`num${n === 0 ? " zero" : ""}`}>{to ? <Link to={to} data-testid={`dash-${row.name}-${c.k}`}>{n}</Link> : n}</td>;
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableRegion>
    </section>
  );
}
