/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../api";
import { PageState } from "../components/PageState";

type Row = {
  id: number; asset_key: string; name: string; name_te: string | null; district: string | null; mandal: string | null;
  village: string | null; area_acres: number | null; sources: string[];
};
type Page = { total: number; limit: number; offset: number; items: Row[]; districts: { district: string; n: number }[] };

const PAGE = 50;

/** The number of tanks in the register, for the section's count; null until known. */
export function useRegisterCount(): number | null {
  const [n, setN] = useState<number | null>(null);
  useEffect(() => {
    api<Page>("/assets/register?limit=1").then((p) => setN(p.total)).catch(() => setN(null));
  }, []);
  return n;
}

/**
 * The tank register (D-088): every tank loaded from the State's files that is not watched yet. Tens of
 * thousands, so it is searched on the server; the search and district are in the address. A tank opens
 * like any location, where the admin can start watching it.
 */
export function TankRegister() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const district = params.get("district") ?? "";
  const [typed, setTyped] = useState(q);
  const [page, setPage] = useState<Page | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [tick, setTick] = useState(0);

  const setParam = (key: string, value: string) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value) next.set(key, value); else next.delete(key);
      return next;
    }, { replace: true });

  // The search goes into the address a moment after typing stops.
  useEffect(() => {
    if (typed === q) return;
    const id = window.setTimeout(() => setParam("q", typed.trim()), 350);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typed]);

  const load = async (offset: number) => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
      if (q) qs.set("q", q);
      if (district) qs.set("district", district);
      const p = await api<Page>(`/assets/register?${qs}`);
      setPage(p);
      setRows((prev) => (offset === 0 ? p.items : [...prev, ...p.items]));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    void load(0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, district, tick]);

  const lang = i18n.language;
  return (
    <section className="tank-register" data-testid="tank-register" aria-label={t("register.title")}>
      <p className="note">{t("register.lede")}</p>
      <div className="tank-register-filters">
        <label className="field">
          {t("register.search")}
          <input type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={t("register.search_hint")} data-testid="register-search" />
        </label>
        <label className="field">
          {t("register.district")}
          <select value={district} onChange={(e) => setParam("district", e.target.value)} data-testid="register-district">
            <option value="">{t("register.all_districts")}</option>
            {(page?.districts ?? []).map((d) => <option key={d.district} value={d.district}>{d.district} ({d.n.toLocaleString(lang)})</option>)}
          </select>
        </label>
      </div>
      <p className="muted small" role="status" data-testid="register-count">
        {page ? t("register.count", { count: page.total, n: page.total.toLocaleString(lang) }) : " "}
      </p>
      <PageState loading={loading && !page} error={error} onRetry={() => setTick((n) => n + 1)} />
      <div className="list register-list">
        {page && rows.length === 0 && <p className="list-empty">{t("register.none")}</p>}
        {rows.map((r) => (
          <button key={r.id} type="button" className="row" onClick={() => navigate(`/assets/${r.id}`)} data-testid="register-row">
            <span className="bar" style={{ background: "#9aa5a0" }} />
            <span>
              <h3>{lang === "te" && r.name_te ? r.name_te : r.name}</h3>
              <span className="meta">
                <span>{[r.district, r.mandal, r.village].filter(Boolean).join(" · ") || t("dashboard.not_recorded")}</span>
                {r.area_acres != null && <span>{t("assets.acres", { acres: r.area_acres })}</span>}
                {r.sources.map((s) => <span key={s}>{t(`register.source.${s}`, { defaultValue: s })}</span>)}
              </span>
            </span>
            <span className="pill closed">{t("locations.not_watched")}</span>
          </button>
        ))}
      </div>
      {page && rows.length < page.total && (
        <p>
          <button type="button" className="btn secondary" disabled={loading} onClick={() => void load(rows.length)} data-testid="register-more">
            {t("register.more", { n: Math.min(PAGE, page.total - rows.length) })}
          </button>
        </p>
      )}
    </section>
  );
}
