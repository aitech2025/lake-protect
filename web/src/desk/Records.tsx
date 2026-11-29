/* eslint-disable @typescript-eslint/no-explicit-any */
import { useMemo, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { FileText, Trash2, Upload } from "lucide-react";
import { API_BASE, api, authHeaders, fmtDate, fmtDateTime } from "../api";
import { isAdmin, useAuth } from "../auth";
import { useAsync, usePageTitle } from "../components/Bits";
import { EmptyState, PageState, TableRegion } from "../components/PageState";
import { Segmented } from "../components/Segmented";
import { Documents } from "./AssetRecord";

/** The record registers (D-070), then the documents held on each location (D-057). */
const SECTIONS = ["permits", "court-cases", "works", "documents"] as const;
type Section = (typeof SECTIONS)[number];
type Kind = Exclude<Section, "documents">;
type Field = { name: string; label: string; type?: "date" | "textarea"; required?: boolean };

/** Open a held file in a new tab: the request carries the sign-in, so a plain link cannot. */
async function openFile(path: string): Promise<void> {
  const res = await fetch(`${API_BASE}${path}`, { headers: authHeaders() });
  if (!res.ok) throw new Error((await res.text()) || res.statusText);
  const url = URL.createObjectURL(await res.blob());
  window.open(url, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function Records() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const admin = isAdmin(user);
  const [params, setParams] = useSearchParams();
  const section: Section = SECTIONS.includes(params.get("section") as Section) ? (params.get("section") as Section) : "permits";
  const view = admin && params.get("view") === "upload" ? "upload" : "view";
  const go = (s: Section, v: "view" | "upload" = "view") => setParams(v === "view" ? { section: s } : { section: s, view: v }, { replace: true });
  usePageTitle(t("records.title"));
  return (
    <div className="page" data-testid="records">
      <div className="page-head">
        <div>
          <h1>{t("records.title")}</h1>
          <p className="muted">{t("records.lede")}</p>
        </div>
      </div>
      <Segmented
        mode="tabs"
        className="page-tabs"
        label={t("records.sections")}
        value={section}
        onChange={(s) => go(s)}
        options={SECTIONS.map((s) => ({ value: s, testId: `records-section-${s}`, label: t(s === "documents" ? "records.asset_documents" : `records.${s}`) }))}
      />
      {section === "documents" ? <LocationDocuments /> : (
        <>
          {admin && (
            <Segmented
              className="sub-tabs"
              label={t("records.view_or_upload")}
              value={view}
              onChange={(v) => go(section, v)}
              options={[
                { value: "view", testId: "records-view", label: t("records.view") },
                { value: "upload", testId: "records-upload", label: t("records.upload") },
              ]}
            />
          )}
          {view === "upload" ? <UploadRecords kind={section} onDone={() => go(section)} /> : <ViewRecords kind={section} admin={admin} />}
        </>
      )}
    </div>
  );
}

function ViewRecords({ kind, admin }: { kind: Kind; admin: boolean }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [removed, setRemoved] = useState(false);
  const [removing, setRemoving] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const { data, error, status, loading, reload } = useAsync(() => api<{ items: any[] }>(`/records/${kind}?removed=${removed}`), [kind, removed]);
  const cols: Record<Kind, [string, (r: any) => string][]> = {
    permits: [["ref", (r) => r.ref], ["source", (r) => r.source], ["kind", (r) => r.kind], ["from", (r) => fmtDate(r.valid_from, lang)], ["to", (r) => fmtDate(r.valid_to, lang)]],
    works: [["ref", (r) => r.ref], ["agency", (r) => r.agency], ["work", (r) => r.description], ["from", (r) => fmtDate(r.starts_on, lang)], ["to", (r) => fmtDate(r.ends_on, lang)]],
    "court-cases": [["case", (r) => r.case_no], ["court", (r) => r.court], ["status", (r) => r.status], ["hearing", (r) => fmtDate(r.next_hearing, lang)]],
  };
  const remove = async (id: number) => {
    setMessage(null);
    try {
      await api(`/records/${kind}/${id}/remove`, { json: { reason } });
      setMessage({ ok: true, text: t("records.removed_done") });
      setRemoving(null);
      setReason("");
      reload();
    } catch (e) {
      setMessage({ ok: false, text: (e as Error).message });
    }
  };
  const open = (id: number) => void openFile(`/records/${kind}/${id}/file`).catch((e) => setMessage({ ok: false, text: (e as Error).message }));
  return (
    <section data-testid={`records-view-${kind}`}>
      <div className="records-bar">
        <p className="small muted">{t(`records.about.${kind}`)}</p>
        <label className="small toggle-line">
          <input type="checkbox" checked={removed} onChange={(e) => setRemoved(e.target.checked)} data-testid="records-show-removed" /> {t("records.show_removed")}
        </label>
      </div>
      {message && <p className={`banner ${message.ok ? "info" : "stop"}`} role={message.ok ? "status" : "alert"}>{message.text}</p>}
      <PageState loading={loading && !data} error={error} status={status} onRetry={reload} />
      {data && data.items.length === 0 && <EmptyState icon={<FileText aria-hidden="true" />} title={t("records.empty")}>{admin ? t("records.empty_admin") : null}</EmptyState>}
      {data && data.items.length > 0 && (
        <TableRegion label={t(`records.${kind}`)}>
          <table className="grid" data-testid={`records-table-${kind}`}>
            <thead>
              <tr>
                {cols[kind].map(([h]) => <th key={h}>{t(`records.col.${h}`)}</th>)}
                <th>{t("records.col.document")}</th><th>{t("records.col.added")}</th>{admin && <th><span className="sr-only">{t("records.actions")}</span></th>}
              </tr>
            </thead>
            <tbody>
              {data.items.map((r) => (
                <tr key={r.id} className={r.removed_at ? "removed-row" : undefined} data-testid={`record-${r.id}`}>
                  {cols[kind].map(([h, f]) => <td key={h}>{f(r)}</td>)}
                  <td>{r.has_file ? <button type="button" className="btn quiet sm" onClick={() => open(r.id)}><FileText aria-hidden="true" />{r.file_name}</button> : <span className="muted">–</span>}</td>
                  <td className="small">
                    {r.added_by_name ?? t("records.imported_before")}<div className="muted">{fmtDateTime(r.added_at, lang)}</div>
                    {r.removed_at && <div className="flag" data-testid="record-removed">{t("records.removed_by", { name: r.removed_by_name, date: fmtDate(r.removed_at, lang), reason: r.removed_reason })}</div>}
                  </td>
                  {admin && (
                    <td>
                      {!r.removed_at && removing !== r.id && (
                        <button type="button" className="btn quiet sm danger-text" onClick={() => { setRemoving(r.id); setReason(""); setMessage(null); }} data-testid={`record-delete-${r.id}`}>
                          <Trash2 aria-hidden="true" />{t("records.delete")}
                        </button>
                      )}
                      {removing === r.id && (
                        <div className="remove-form">
                          <p className="small">{t("records.delete_warn")}</p>
                          <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("records.delete_reason")} aria-label={t("records.delete_reason")} data-testid="record-delete-reason" />
                          <div className="person-foot">
                            <button type="button" className="btn danger sm" disabled={reason.trim().length < 5} onClick={() => void remove(r.id)} data-testid="record-delete-confirm">{t("records.delete")}</button>
                            <button type="button" className="btn secondary sm" onClick={() => setRemoving(null)}>{t("locations.cancel")}</button>
                          </div>
                        </div>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </TableRegion>
      )}
    </section>
  );
}

const FORM: Record<Kind, Field[]> = {
  permits: [
    { name: "ref", label: "records.col.ref", required: true }, { name: "source", label: "records.col.source", required: true },
    { name: "permit_kind", label: "records.col.kind", required: true }, { name: "valid_from", label: "records.col.from", type: "date", required: true },
    { name: "valid_to", label: "records.col.to", type: "date" },
  ],
  works: [
    { name: "ref", label: "records.col.ref", required: true }, { name: "agency", label: "records.col.agency", required: true },
    { name: "description", label: "records.col.work", type: "textarea", required: true }, { name: "starts_on", label: "records.col.from", type: "date", required: true },
    { name: "ends_on", label: "records.col.to", type: "date" },
  ],
  "court-cases": [
    { name: "case_no", label: "records.col.case", required: true }, { name: "court", label: "records.col.court", required: true },
    { name: "status", label: "records.col.status", required: true }, { name: "next_hearing", label: "records.col.hearing", type: "date" },
  ],
};
const CSV_COLUMNS: Record<Kind, string> = {
  permits: "source, ref, kind, valid_from, valid_to, wkt",
  works: "agency, description, ref, starts_on, ends_on, wkt",
  "court-cases": "court, case_no, status, next_hearing, asset_key, survey_numbers, wkt",
};

/** The admin adds one record with its document, or many from a CSV file. */
function UploadRecords({ kind, onDone }: { kind: Kind; onDone: () => void }) {
  const { t, i18n } = useTranslation();
  const assets = useAsync(() => api<{ features: any[] }>("/assets"), []);
  const [values, setValues] = useState<Record<string, string>>({});
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const locations = useMemo(
    () => (assets.data?.features ?? []).slice().sort((a, b) => String(a.properties.name).localeCompare(String(b.properties.name))),
    [assets.data],
  );
  const set = (k: string) => (e: { target: { value: string } }) => setValues((v) => ({ ...v, [k]: e.target.value }));
  const court = kind === "court-cases";
  const placed = !!(values.asset_id || (values.wkt ?? "").trim() || (court && (values.survey_numbers ?? "").trim()));
  const ready = FORM[kind].every((f) => !f.required || (values[f.name] ?? "").trim()) && placed;
  const held = (n: number) => (n ? ` ${t("records.held", { n })}` : "");

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMessage(null);
    const form = new FormData();
    Object.entries(values).forEach(([k, v]) => v.trim() && form.append(k, v.trim()));
    if (file) form.append("file", file);
    try {
      const out = await api<any>(`/records/${kind}`, { method: "POST", body: form });
      setMessage({ ok: true, text: t("records.added") + held(out.open_incidents_with_court_matter?.length ?? 0) });
      setValues({});
      setFile(null);
      (e.target as HTMLFormElement).reset();
    } catch (err) {
      setMessage({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  };
  const importCsv = async (csv: File) => {
    setMessage(null);
    const form = new FormData();
    form.append("file", csv);
    try {
      const out = await api<any>(`/records/${kind}/import`, { method: "POST", body: form });
      setMessage({ ok: true, text: t("records.imported", { n: out.imported }) + held(out.open_incidents_with_court_matter?.length ?? 0) });
    } catch (err) {
      setMessage({ ok: false, text: (err as Error).message });
    }
  };
  return (
    <div className="records-upload" data-testid={`records-upload-${kind}`}>
      {message && (
        <p className={`banner ${message.ok ? "info" : "stop"}`} role={message.ok ? "status" : "alert"}>
          {message.text} {message.ok && <button type="button" className="btn quiet sm" onClick={onDone}>{t("records.see_list")}</button>}
        </p>
      )}
      <form className="panel" onSubmit={(e) => void submit(e)} data-testid="record-form">
        <h2 className="title-s">{t("records.add_one", { kind: t(`records.one.${kind}`) })}</h2>
        <p className="small muted">{t("records.add_one_help")}</p>
        <div className="form-grid">
          {FORM[kind].map((f) => (
            <label key={f.name} className={`field${f.type === "textarea" ? " wide" : ""}`}>
              {t(f.label)}{f.required ? " *" : ""}
              {f.type === "textarea"
                ? <textarea rows={2} value={values[f.name] ?? ""} onChange={set(f.name)} required={f.required} />
                : <input type={f.type ?? "text"} value={values[f.name] ?? ""} onChange={set(f.name)} required={f.required} data-testid={`record-${f.name}`} />}
            </label>
          ))}
          <label className="field wide">{t("records.location")}{court ? "" : " *"}
            <select value={values.asset_id ?? ""} onChange={set("asset_id")} data-testid="record-location">
              <option value="">{t("records.choose_asset")}</option>
              {locations.map((f) => (
                <option key={f.id} value={f.id}>
                  {i18n.language === "te" && f.properties.name_te ? f.properties.name_te : f.properties.name} · {[f.properties.village, f.properties.mandal, f.properties.district].filter(Boolean).join(", ")}
                </option>
              ))}
            </select>
            <small>{court ? t("records.location_help_court") : t("records.location_help")}</small>
          </label>
          {court && <label className="field wide">{t("records.survey_numbers")}<input value={values.survey_numbers ?? ""} onChange={set("survey_numbers")} placeholder="123, 124/A" /></label>}
          <details className="field wide">
            <summary className="small">{t("records.wkt_toggle")}</summary>
            <textarea rows={3} value={values.wkt ?? ""} onChange={set("wkt")} placeholder="POLYGON((78.40 17.40, …))" aria-label={t("records.wkt")} />
            <small>{t("records.wkt_help")}</small>
          </details>
          <label className="field wide">{t("records.document")}
            <input type="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" onChange={(e) => setFile(e.target.files?.[0] ?? null)} data-testid="record-file" />
            <small>{t("records.document_help")}</small>
          </label>
        </div>
        <div className="form-actions">
          <button className="btn" disabled={busy || !ready} data-testid="record-submit"><Upload aria-hidden="true" />{t("records.add")}</button>
          {!placed && <span className="small muted">{t(court ? "records.need_place_court" : "records.need_place")}</span>}
        </div>
      </form>
      <section className="panel" data-testid="record-import">
        <h2 className="title-s">{t("records.import_title")}</h2>
        <p className="small muted">{t("records.import_help")} <code>{CSV_COLUMNS[kind]}</code></p>
        <label className="btn secondary">
          {t("records.import")}
          <input type="file" accept=".csv,text/csv" className="sr-only" onChange={(e) => e.target.files?.[0] && void importCsv(e.target.files[0])} data-testid="record-import-file" />
        </label>
      </section>
    </div>
  );
}

function LocationDocuments() {
  const { t } = useTranslation();
  const assets = useAsync(() => api<{ features: any[] }>("/assets"), []);
  const [assetId, setAssetId] = useState("");
  return (
    <section className="panel records-asset-documents" data-testid="records-asset-documents">
      <div className="person-head">
        <div><h2 className="title-s">{t("records.asset_documents")}</h2><p className="small muted">{t("records.asset_documents_help")}</p></div>
        <label className="field">{t("assets.title")}
          <select value={assetId} onChange={(e) => setAssetId(e.target.value)}>
            <option value="">{t("records.choose_asset")}</option>
            {(assets.data?.features ?? []).map((f) => <option key={f.id} value={f.id}>{f.properties.name} · {[f.properties.district, f.properties.mandal, f.properties.village].filter(Boolean).join(", ")}</option>)}
          </select>
        </label>
      </div>
      {assetId ? <Documents assetId={Number(assetId)} /> : <p className="muted">{t("records.choose_asset")}</p>}
    </section>
  );
}
