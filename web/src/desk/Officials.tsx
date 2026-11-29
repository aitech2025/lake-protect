/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { useAsync, usePageTitle } from "../components/Bits";
import { Drawer } from "../components/Drawer";
import { PageState, TableRegion } from "../components/PageState";

type Person = {
  id: number; username: string; name: string; role: string; language: string; email: string | null; phone: string | null;
  channels: string[]; areas: { district: string; mandal: string | null }[]; unacknowledged: number;
};
type KnownArea = { district: string; assets: number; mandals: { mandal: string; assets: number }[] };
const OUTSIDE = ["email", "sms", "whatsapp"] as const;

/** Admin only (DECISIONS.md D-059, D-070): who covers which area, how each is reached, and what was delivered. */
export function Officials() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const people = useAsync(() => api<Person[]>("/users"), []);
  const areas = useAsync(() => api<{ items: KnownArea[] }>("/areas"), []);
  const [openId, setOpenId] = useState<number | null>(null);
  const [term, setTerm] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [logRun, setLogRun] = useState(0);
  usePageTitle(t("officials.title"));
  const channelsInfo = useAsync(() => api<any>("/notifications/deliveries?limit=1"), [logRun]);

  const run = async (path: string, json?: unknown) => {
    setMessage(null);
    try {
      const out = await api<any>(path, { method: "POST", json });
      const deliveries = Object.values(out.deliveries ?? {}).reduce((a: number, b) => a + Number(b), 0);
      if (path.endsWith("digests")) setMessage(t(out.sent ? "officials.digest_sent" : "officials.digest_already", { n: out.sent, week: out.week }));
      else setMessage(t("officials.ran", { n: deliveries }));
      setLogRun((n) => n + 1);
    } catch (e) {
      setMessage(String((e as Error).message));
    }
  };
  const needle = term.trim().toLowerCase();
  const list = (people.data ?? []).filter((p) => !needle || [p.name, p.username, p.email, p.phone, ...p.areas.map((a) => `${a.mandal ?? ""} ${a.district}`)]
    .some((v) => (v ?? "").toLowerCase().includes(needle)));
  const open = people.data?.find((p) => p.id === openId) ?? null;

  return (
    <div className="page officials" data-testid="officials">
      <div className="page-head">
        <div>
          <h1>{t("officials.title")}</h1>
          <p className="muted">{t("officials.lede")}</p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          <button className="btn secondary" onClick={() => void run("/notifications/run")} data-testid="run-outbox">{t("officials.run")}</button>
          <button className="btn" onClick={() => void run("/notifications/digests", {})} data-testid="send-digest">{t("officials.digest")}</button>
        </div>
      </div>
      {message && <p className="banner info" role="status" data-testid="officials-message">{message}</p>}

      <section className="channel-grid" aria-label={t("officials.channels")} data-testid="channels">
        {(channelsInfo.data?.channels ?? []).map((c: any) => (
          <div key={c.channel} className={`panel channel ${c.ready ? "ready" : "held"}`} data-testid={`channel-${c.channel}`}>
            <h2 className="title-s">{t(`inbox.channel.${c.channel}`)}</h2>
            <p className={c.ready ? "ok" : "flag"}>{c.ready ? t("officials.ready") : t("officials.held")}</p>
            <p className="small muted">{c.detail}</p>
          </div>
        ))}
      </section>

      <div className="section-head people-head">
        <h2 className="title-s">{t("officials.people")}</h2>
        <label className="field people-search">{t("officials.search")}
          <input type="search" value={term} onChange={(e) => setTerm(e.target.value)} placeholder={t("officials.search_hint")} data-testid="people-search" />
        </label>
      </div>
      <PageState loading={people.loading && !people.data} error={people.error} status={people.status} onRetry={people.reload} />
      {people.data && (
        <TableRegion label={t("officials.people")}>
          <table className="grid people-list" data-testid="people">
            <thead>
              <tr>
                <th>{t("officials.col.person")}</th><th>{t("officials.persona")}</th><th>{t("officials.areas")}</th>
                <th>{t("officials.col.reached_by")}</th><th className="num">{t("officials.col.unacked")}</th>
              </tr>
            </thead>
            <tbody>
              {list.map((p) => (
                <tr key={p.id} className="clickable" onClick={() => setOpenId(p.id)} data-testid={`person-${p.username}`}>
                  <td>
                    <button type="button" className="row-open" onClick={(e) => { e.stopPropagation(); setOpenId(p.id); }} data-testid={`person-open-${p.username}`}>{p.name}</button>
                    <div className="small muted mono">{p.username}</div>
                  </td>
                  <td>{t(`role.${p.role}`)}</td>
                  <td className="small">
                    {AREA_ROLES.includes(p.role)
                      ? (p.areas.length ? p.areas.map((a) => (a.mandal ? `${a.mandal}, ${a.district}` : a.district)).join("; ") : <span className="flag">{t("officials.no_areas")}</span>)
                      : t("officials.statewide_short")}
                  </td>
                  <td>
                    <span className="channel-badges">
                      {OUTSIDE.map((c) => {
                        const on = p.channels.includes(c);
                        const missing = on && ((c === "email" && !p.email) || (c !== "email" && !p.phone));
                        return (
                          <span key={c} className={`channel-badge ${on ? (missing ? "warn" : "on") : "off"}`} title={missing ? t("officials.channel_missing") : undefined} data-testid={`badge-${p.username}-${c}`}>
                            <span aria-hidden="true">{on ? (missing ? "!" : "✓") : "–"}</span> {t(`inbox.channel.${c}`)}
                            <span className="sr-only">: {on ? (missing ? t("officials.channel_missing") : t("officials.channel_on")) : t("officials.channel_off")}</span>
                          </span>
                        );
                      })}
                    </span>
                  </td>
                  <td className={`num${p.unacknowledged ? "" : " zero"}`}>{p.unacknowledged}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableRegion>
      )}
      <Drawer
        open={!!open}
        onClose={() => setOpenId(null)}
        title={open?.name}
        subtitle={open ? <><span className="mono">{open.username}</span> · {t(`role.${open.role}`)}</> : null}
        testId="person-drawer"
      >
        {open && <PersonCard key={open.id} p={open} known={areas.data?.items ?? []} onSaved={people.reload} self={open.id === user?.id} />}
      </Drawer>

      <DeliveryLog people={people.data ?? []} refresh={logRun} />
    </div>
  );
}

// The delivery log's columns; the reader chooses which to show, and the choice is kept in this browser.
const LOG_COLUMNS = ["when", "to", "what", "channel", "status", "detail", "ack"] as const;
type LogColumn = (typeof LOG_COLUMNS)[number];
const COLUMNS_KEY = "lp.delivery-log.columns";
const STATUSES = ["queued", "sent", "delivered", "failed", "held"] as const;

function savedColumns(): LogColumn[] {
  try {
    const raw = JSON.parse(localStorage.getItem(COLUMNS_KEY) ?? "null");
    if (Array.isArray(raw)) {
      const kept = LOG_COLUMNS.filter((c) => raw.includes(c));
      if (kept.length) return kept;
    }
  } catch {
    // Storage blocked or unreadable: show every column.
  }
  return [...LOG_COLUMNS];
}

/** Every notification and how it went out: closed until opened, then filtered by person, channel and status. */
function DeliveryLog({ people, refresh }: { people: Person[]; refresh: number }) {
  const { t } = useTranslation();
  const [opened, setOpened] = useState(false);
  const [channel, setChannel] = useState("");
  const [status, setStatus] = useState("");
  const [person, setPerson] = useState("");
  const [columns, setColumns] = useState<LogColumn[]>(savedColumns);
  const q = new URLSearchParams({ limit: "300" });
  if (channel) q.set("channel", channel);
  if (status) q.set("status", status);
  const log = useAsync(() => (opened ? api<any>(`/notifications/deliveries?${q}`) : Promise.resolve(null)), [opened, q.toString(), refresh]);
  const who = people.find((p) => String(p.id) === person);
  const rows = (log.data?.items ?? []).filter((r: any) => !who || r.user_id === who.id || r.user_name === who.name);
  const show = (c: LogColumn) => columns.includes(c);
  const toggle = (c: LogColumn) => {
    const next = show(c) ? columns.filter((x) => x !== c) : LOG_COLUMNS.filter((x) => x === c || columns.includes(x));
    if (next.length === 0) return;
    setColumns(next);
    try {
      localStorage.setItem(COLUMNS_KEY, JSON.stringify(next));
    } catch {
      // The choice lasts for this page only.
    }
  };
  return (
    <details className="panel delivery-log" onToggle={(e) => setOpened((e.currentTarget as HTMLDetailsElement).open)} data-testid="delivery-log-panel">
      <summary>
        <span className="title-s">{t("officials.log")}</span>
        <span className="small muted">{t("officials.log_hint")}</span>
      </summary>
      {opened && (
        <div className="delivery-log-body">
          {log.data && (
            <p className="small muted" data-testid="log-totals">
              {log.data.totals.map((x: any) => `${t(`inbox.channel.${x.channel}`)} ${t(`inbox.status.${x.status}`)}: ${x.n}`).join(" · ")}
            </p>
          )}
          <div className="toolbar-row log-filters">
            <label className="field">{t("officials.col.to")}
              <select value={person} onChange={(e) => setPerson(e.target.value)} data-testid="log-person">
                <option value="">{t("officials.everyone")}</option>
                {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
            <label className="field">{t("officials.col.channel")}
              <select value={channel} onChange={(e) => setChannel(e.target.value)} data-testid="log-channel">
                <option value="">{t("group.all")}</option>
                {OUTSIDE.map((c) => <option key={c} value={c}>{t(`inbox.channel.${c}`)}</option>)}
              </select>
            </label>
            <label className="field">{t("officials.col.status")}
              <select value={status} onChange={(e) => setStatus(e.target.value)} data-testid="log-status">
                <option value="">{t("group.all")}</option>
                {STATUSES.map((s) => <option key={s} value={s}>{t(`inbox.status.${s}`, { defaultValue: s })}</option>)}
              </select>
            </label>
            <details className="column-chooser">
              <summary className="btn secondary sm" data-testid="log-columns">{t("officials.columns")}</summary>
              <fieldset>
                <legend className="sr-only">{t("officials.columns")}</legend>
                {LOG_COLUMNS.map((c) => (
                  <label key={c}><input type="checkbox" checked={show(c)} onChange={() => toggle(c)} data-testid={`log-col-${c}`} /> {t(`officials.col.${c}`)}</label>
                ))}
              </fieldset>
            </details>
          </div>
          <PageState loading={log.loading && !log.data} error={log.error} status={log.status} onRetry={log.reload} />
          {log.data && rows.length === 0 && <p className="muted">{t("officials.log_empty")}</p>}
          {rows.length > 0 && (
            <TableRegion label={t("officials.log")}>
              <table className="grid" data-testid="delivery-log">
                <thead>
                  <tr>{LOG_COLUMNS.filter(show).map((c) => <th key={c}>{t(`officials.col.${c}`)}</th>)}</tr>
                </thead>
                <tbody>
                  {rows.map((r: any, i: number) => (
                    <tr key={`${r.id}-${r.channel ?? "app"}-${i}`}>
                      {show("when") && <td>{fmtDateTime(r.created_at)}</td>}
                      {show("to") && <td>{r.user_name}{r.to_masked ? <div className="small muted">{r.to_masked}</div> : null}</td>}
                      {show("what") && (
                        <td>
                          {r.alert_id ? <Link to={`/alerts/${r.alert_id}`}>{r.subject}</Link> : r.subject}
                          <div className="small muted">{t(`inbox.kind.${r.kind}`)}</div>
                        </td>
                      )}
                      {show("channel") && <td>{r.channel ? t(`inbox.channel.${r.channel}`) : t("inbox.channel.in_app")}</td>}
                      {show("status") && <td>{r.status ? <span className={`delivery ${r.status}`}>{t(`inbox.status.${r.status}`)}</span> : t("inbox.status.sent")}</td>}
                      {show("detail") && <td className="small">{r.detail ?? ""}</td>}
                      {show("ack") && <td className="small">{r.needs_ack ? (r.acknowledged_at ? fmtDateTime(r.acknowledged_at) : <b className="flag">{t("officials.not_yet")}</b>) : "–"}</td>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableRegion>
          )}
        </div>
      )}
    </details>
  );
}

const ROLES = ["admin", "senior_official", "district_officer", "field_officer"] as const;
const AREA_ROLES = ["district_officer", "field_officer"];

function PersonCard({ p, known, onSaved, self }: { p: Person; known: KnownArea[]; onSaved: () => void; self: boolean }) {
  const { t } = useTranslation();
  const [role, setRole] = useState(p.role);
  const [email, setEmail] = useState(p.email ?? "");
  const [phone, setPhone] = useState(p.phone ?? "");
  const [channels, setChannels] = useState<string[]>(p.channels);
  const [list, setList] = useState(p.areas);
  const [district, setDistrict] = useState("");
  const [mandal, setMandal] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const isViewer = AREA_ROLES.includes(role);
  const mandals = known.find((k) => k.district === district)?.mandals ?? [];

  const save = async () => {
    setNote(null);
    try {
      await api(`/users/${p.id}`, {
        method: "PATCH",
        json: { ...(role !== p.role ? { role } : {}), email: email || undefined, phone: phone || undefined, channels, clear: [...(email ? [] : ["email"]), ...(phone ? [] : ["phone"])] },
      });
      if (isViewer) await api(`/users/${p.id}/areas`, { method: "PUT", json: { areas: list } });
      setNote(t("officials.saved"));
      onSaved();
    } catch (e) {
      setNote(String((e as Error).message));
    }
  };
  const toggle = (c: string) => setChannels((cs) => (cs.includes(c) ? cs.filter((x) => x !== c) : [...cs, c]));
  const add = () => {
    if (!district) return;
    setList((l) => [...l, { district, mandal: mandal || null }]);
    setDistrict("");
    setMandal("");
  };

  return (
    <div className="person" data-testid={`person-edit-${p.username}`}>
      <div className="person-head">
        <span className="small muted">{t("officials.language")}: {p.language === "te" ? "తెలుగు" : "English"}</span>
        {p.unacknowledged > 0 && <span className="pill review">{t("officials.unacked", { n: p.unacknowledged })}</span>}
      </div>
      <div className="person-grid">
        <label className="field wide-field">{t("officials.persona")}
          <select value={role} onChange={(e) => setRole(e.target.value)} disabled={self} data-testid="person-role">
            {ROLES.map((r) => <option key={r} value={r}>{t(`role.${r}`)}</option>)}
          </select>
          <small>{self ? t("officials.persona_self") : t(`role_help.${role}`)}</small>
        </label>
        <label className="field">{t("officials.email")}<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} data-testid="person-email" /></label>
        <label className="field">{t("officials.phone")}<input value={phone} placeholder="+91…" onChange={(e) => setPhone(e.target.value)} data-testid="person-phone" /></label>
        <fieldset className="field channels-field">
          <legend>{t("officials.channels_for")}</legend>
          <label><input type="checkbox" checked disabled /> {t("inbox.channel.in_app")}</label>
          {OUTSIDE.map((c) => (
            <label key={c}><input type="checkbox" checked={channels.includes(c)} onChange={() => toggle(c)} data-testid={`person-${c}`} /> {t(`inbox.channel.${c}`)}</label>
          ))}
        </fieldset>
      </div>
      <div className="person-areas">
        <b className="small">{t("officials.areas")}</b>
        {!isViewer ? (
          <p className="small muted">{t("officials.statewide")}</p>
        ) : (
          <>
            <div className="chips" data-testid="person-areas">
              {list.length === 0 && <span className="small flag">{t("officials.no_areas")}</span>}
              {list.map((a, i) => (
                <span key={`${a.district}/${a.mandal}`} className="chip area-chip">
                  {a.mandal ? `${a.mandal}, ${a.district}` : a.district}
                  <button type="button" aria-label={t("officials.remove", { area: a.mandal ?? a.district })} onClick={() => setList((l) => l.filter((_, j) => j !== i))}>×</button>
                </span>
              ))}
            </div>
            <div className="area-add">
              <select value={district} onChange={(e) => { setDistrict(e.target.value); setMandal(""); }} aria-label={t("officials.district")} data-testid="area-district">
                <option value="">{t("officials.district")}</option>
                {known.map((k) => <option key={k.district} value={k.district}>{k.district} ({k.assets})</option>)}
              </select>
              <select value={mandal} onChange={(e) => setMandal(e.target.value)} disabled={!district} aria-label={t("officials.mandal")} data-testid="area-mandal">
                <option value="">{t("officials.whole_district")}</option>
                {mandals.map((m) => <option key={m.mandal} value={m.mandal}>{m.mandal} ({m.assets})</option>)}
              </select>
              <button type="button" className="btn secondary" onClick={add} disabled={!district} data-testid="area-add">{t("officials.add_area")}</button>
            </div>
          </>
        )}
      </div>
      <div className="person-foot">
        <button className="btn" onClick={() => void save()} data-testid="person-save">{t("officials.save")}</button>
        {note && <span className="small" role="status">{note}</span>}
      </div>
    </div>
  );
}
