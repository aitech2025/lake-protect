import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { CheckCircle2, CircleAlert, MessageSquareText, RefreshCw, Satellite, Send } from "lucide-react";
import { api, fmtDateTime } from "../api";
import { isAdmin, useAuth } from "../auth";
import { useAsync, usePageTitle } from "../components/Bits";
import { PageState } from "../components/PageState";

type Review = {
  id: number; alert_id: number; alert_code: string | null; report_ref: string | null; kind: string;
  requested_at: string | null; attempts: number; max_attempts: number; look_date: string | null; detail: string | null;
};
type Operations = {
  satellite_reviews: { pending: number; items: Review[]; max_items: number };
  outbound_messages: { by_channel_status: { channel: string; status: string; count: number; last_at: string | null }[]; retry_pending: number; retry_exhausted: number };
  outbound_channels: { channel: string; ready: boolean; mode: string; detail: string }[];
  citizen_updates: { sms_updates: boolean; whatsapp: boolean };
  whatsapp_inbound: { ready: boolean; mode: string; detail: string };
};

/** One line of the health board: what it is, whether it works, and what to do when it does not. */
function Check({ ok, title, detail, testId }: { ok: boolean; title: string; detail?: string; testId?: string }) {
  const { t } = useTranslation();
  return (
    <li className={`health-check ${ok ? "ok" : "attention"}`} data-testid={testId}>
      {ok ? <CheckCircle2 aria-hidden="true" /> : <CircleAlert aria-hidden="true" />}
      <span>
        <b>{title}</b> <span className={ok ? "ok" : "flag"}>{t(ok ? "citizen_ops.working" : "citizen_ops.not_set_up")}</span>
        {detail && <span className="small muted">{detail}</span>}
      </span>
    </li>
  );
}

/**
 * Citizen channel health (admin only, D-062 to D-064, explained in D-070): can citizens reach GeoGuard,
 * are they hearing back, and are the satellite looks their reports asked for done?
 */
export function CitizenOperations() {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const { data, error, status, loading, reload } = useAsync(() => api<Operations>("/citizen/operations"), []);
  const config = useAsync(() => api<{ whatsapp_simulator: boolean }>("/citizen/config"), []);
  usePageTitle(t("citizen_ops.title"));

  if (!isAdmin(user)) {
    return <div className="page"><h1>{t("citizen_ops.title")}</h1><p className="banner warn">{t("citizen_ops.admin_only")}</p></div>;
  }
  const channelName = (c: string) => t(`inbox.channel.${c}`, { defaultValue: c });
  const statusName = (s: string) => t(`inbox.status.${s}`, { defaultValue: s });
  const sms = data?.outbound_channels.find((c) => c.channel === "sms");
  const whatsapp = data?.outbound_channels.find((c) => c.channel === "whatsapp");
  const failing = (data?.outbound_messages.retry_exhausted ?? 0) > 0;

  return (
    <div className="page citizen-ops" data-testid="citizen-operations">
      <div className="page-head">
        <div><h1>{t("citizen_ops.title")}</h1><p className="muted">{t("citizen_ops.lede")}</p></div>
        <button type="button" className="btn secondary" onClick={reload} data-testid="citizen-ops-refresh"><RefreshCw aria-hidden="true" />{t("citizen_ops.refresh")}</button>
      </div>
      <section className="panel about-page" data-testid="citizen-ops-about">
        <h2 className="title-s">{t("citizen_ops.about_title")}</h2>
        <p>{t("citizen_ops.about_1")}</p>
        <ol className="small">
          <li>{t("citizen_ops.about_reach")}</li>
          <li>{t("citizen_ops.about_reply")}</li>
          <li>{t("citizen_ops.about_look")}</li>
        </ol>
        <p className="small muted">{t("citizen_ops.about_when")}</p>
        <p className="small">
          <Link to="/reports">{t("citizen_ops.go_reports")}</Link>
          {config.data?.whatsapp_simulator && <> · <Link to="/whatsapp-test">{t("citizen_ops.go_simulator")}</Link></>}
        </p>
      </section>
      <PageState loading={loading && !data} error={error} status={status} onRetry={reload} />
      {data && (
        <div className="health-grid">
          <section className="panel" data-testid="citizen-intake">
            <h2 className="title-s"><MessageSquareText aria-hidden="true" />{t("citizen_ops.reach_title")}</h2>
            <p className="small muted">{t("citizen_ops.reach_help")}</p>
            <ul className="health-list">
              <Check ok title={t("citizen_ops.web_portal")} detail={t("citizen_ops.web_portal_detail")} />
              <Check ok title={t("citizen_ops.staff_entry")} detail={t("citizen_ops.staff_entry_detail")} />
              <Check ok={data.whatsapp_inbound.ready} title={t("citizen_ops.whatsapp_inbound")} detail={data.whatsapp_inbound.detail} testId="check-whatsapp-inbound" />
            </ul>
          </section>

          <section className="panel" data-testid="citizen-message-queue">
            <h2 className="title-s"><Send aria-hidden="true" />{t("citizen_ops.reply_title")}</h2>
            <p className="small muted">{t("citizen_ops.reply_help")}</p>
            <ul className="health-list">
              <Check ok={data.citizen_updates.sms_updates && !!sms?.ready} title={t("citizen_ops.sms_updates")} detail={sms?.detail} />
              <Check ok={data.citizen_updates.whatsapp && !!whatsapp?.ready} title={t("citizen_ops.whatsapp_updates")} detail={whatsapp?.detail} />
            </ul>
            <div className="health-figures">
              <div><b>{data.outbound_messages.retry_pending}</b><span>{t("citizen_ops.retry_pending")}</span></div>
              <div className={failing ? "late" : ""}><b>{data.outbound_messages.retry_exhausted}</b><span>{t("citizen_ops.retry_exhausted")}</span></div>
            </div>
            {failing && <p className="banner warn small">{t("citizen_ops.exhausted_help")}</p>}
            {data.outbound_messages.by_channel_status.length === 0 ? <p className="muted small">{t("citizen_ops.no_outbound")}</p> : (
              <table className="grid compact">
                <thead><tr><th>{t("citizen_ops.channel")}</th><th>{t("citizen_ops.delivery_status")}</th><th className="num">{t("citizen_ops.count")}</th><th>{t("citizen_ops.last_attempt")}</th></tr></thead>
                <tbody>{data.outbound_messages.by_channel_status.map((row) => (
                  <tr key={row.channel + row.status}>
                    <td>{channelName(row.channel)}</td><td><span className={`delivery ${row.status}`}>{statusName(row.status)}</span></td>
                    <td className="num">{row.count}</td><td>{row.last_at ? fmtDateTime(row.last_at, i18n.language) : "—"}</td>
                  </tr>
                ))}</tbody>
              </table>
            )}
          </section>

          <section className="panel wide" data-testid="citizen-review-queue">
            <h2 className="title-s"><Satellite aria-hidden="true" />{t("citizen_ops.look_title", { n: data.satellite_reviews.pending })}</h2>
            <p className="small muted">{t("citizen_ops.look_help")}</p>
            <span className="sr-only" data-testid="pending-review-count">{data.satellite_reviews.pending}</span>
            {data.satellite_reviews.items.length === 0 ? <p className="muted">{t("citizen_ops.no_pending_reviews")}</p> : (
              <div className="list">
                {data.satellite_reviews.items.map((r) => (
                  <div className="row" key={r.id}>
                    <span className="bar" />
                    <span>
                      <b>{r.alert_code ?? t("citizen_ops.review")} · {r.report_ref ?? ""}</b>
                      <span className="meta">
                        <span>{t(`citizen_ops.kind.${r.kind}`, { defaultValue: r.kind })}</span>
                        <span>{t("citizen_ops.attempts", { n: r.attempts, max: r.max_attempts })}</span>
                        {r.requested_at && <span>{t("citizen_ops.asked_on", { date: fmtDateTime(r.requested_at, i18n.language) })}</span>}
                        {r.look_date && <span>{t("citizen_ops.look_date", { date: r.look_date })}</span>}
                      </span>
                      {r.detail && <span className="small muted">{r.detail}</span>}
                    </span>
                    <Link className="btn secondary" to={`/alerts/${r.alert_id}`}>{t("citizen_ops.open_incident")}</Link>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
