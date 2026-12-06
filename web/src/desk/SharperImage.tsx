/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, fmtDateTime } from "../api";
import { useAsync } from "../components/Bits";
import { useAct } from "./CitizenActions";

/**
 * The incident's "Sharper image" tab (D-064, D-066, D-067): an officer working the incident asks for a paid,
 * sharper image of the place from a source the admin has turned on in Satellites (commercial 30 to 50 cm,
 * or ISRO high resolution), and a senior official approves or declines it. Any incident, found by the
 * screen or reported by a citizen. Nothing is ordered in the prototype; the server checks every step.
 */
export function SharperImagePanel({ a, onDone }: { a: any; onDone: () => void }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const can = a.can ?? {};
  const { error, busy, run } = useAct(onDone);
  const sources = useAsync(() => api<{ items: any[] }>("/satellites?purpose=sharper&active=true"), []);
  const providers: any[] = sources.data?.items ?? [];
  const [chosen, setProvider] = useState("");
  const provider = chosen || providers[0]?.key || "";
  const [note, setNote] = useState("");
  const requests: any[] = a.imagery_requests ?? [];
  const canAsk = !!can.act && a.state !== "CLOSED";

  return (
    <section className="section panel sharper-panel" data-testid="officer-sharper">
      <h2 className="title-s">{t("act.sharper_title")}</h2>
      <p className="small muted">{t("act.sharper_help")}</p>

      {canAsk && sources.data && providers.length === 0 && <p className="small muted" data-testid="sharper-no-source">{t("act.sharper_no_source")}</p>}
      {canAsk && providers.length > 0 && (
        <div className="sharper-form">
          <label className="field">{t("act.provider")}
            <select value={provider} onChange={(e) => setProvider(e.target.value)} data-testid="sharper-provider">
              {providers.map((p) => (
                <option key={p.key} value={p.key}>{p.name}{p.price_usd_per_sq_km !== null ? ` · US$ ${p.price_usd_per_sq_km}/sq km` : ` · ${t("sat.price_on_request")}`}</option>
              ))}
            </select>
          </label>
          <label className="field">{t("act.why_sharper")}
            <input value={note} onChange={(e) => setNote(e.target.value)} data-testid="sharper-note" />
          </label>
          <button type="button" className="btn secondary" disabled={busy || !provider}
            onClick={() => void run(`/alerts/${a.id}/imagery-request`, { json: { provider, note: note || null } }, () => setNote(""))} data-testid="sharper-submit">
            {t("act.sharper_request")}
          </button>
        </div>
      )}
      {!canAsk && a.state !== "CLOSED" && <p className="small muted">{t("act.sharper_who")}</p>}

      {requests.length === 0 ? <p className="small muted" data-testid="sharper-empty">{t("act.sharper_none")}</p> : (
        <ul className="officer-list" data-testid="sharper-list">
          {requests.map((r) => (
            <li key={r.id}>
              <span><b className={`delivery ${r.status === "approved" ? "sent" : r.status === "declined" ? "failed" : "queued"}`}>{t(`act.img_status.${r.status}`)}</b> {r.provider_name ?? r.provider}
                {r.est_cost_usd !== null ? ` · ~US$ ${Math.round(r.est_cost_usd).toLocaleString("en-IN")}` : ""}
                {` · ${t("act.sharper_area", { area: r.area_sq_km })}`}</span>
              <span className="small muted">{r.requested_by}, {fmtDateTime(r.created_at, lang)}{r.note ? `: ${r.note}` : ""}
                {r.decided_by && r.status !== "recorded" ? ` · ${r.decided_by}${r.decision_note ? `: ${r.decision_note}` : ""}` : ""}</span>
              {r.status === "requested" && can.approve_imagery && (
                <span className="officer-buttons">
                  <button type="button" className="btn secondary" disabled={busy} onClick={() => void run(`/alerts/${a.id}/imagery-requests/${r.id}/decision`, { json: { approve: true } })} data-testid={`sharper-approve-${r.id}`}>{t("act.approve_img")}</button>
                  <button type="button" className="btn secondary" disabled={busy} onClick={() => void run(`/alerts/${a.id}/imagery-requests/${r.id}/decision`, { json: { approve: false } })}>{t("act.decline_img")}</button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {error && <p className="banner stop" role="alert">{error}</p>}
    </section>
  );
}
