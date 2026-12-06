/* eslint-disable @typescript-eslint/no-explicit-any */
import { Fragment, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Send, Sparkles } from "lucide-react";
import { api } from "../api";
import { useAsync, usePageTitle } from "../components/Bits";

type Results = Partial<Record<"locations" | "incidents" | "documents" | "permits" | "works" | "court-cases" | "note", any[]>>;
type Turn = { question: string; answer?: string; results?: Results; counts?: Record<string, number>; error?: string };
const EXAMPLES = ["ex_open_lakes", "ex_fill", "ex_documents", "ex_approval", "ex_unconfirmed"] as const;

/** Inline markdown from the copilot: **bold** and links, which open only pages of this app. */
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)\s]+)\)/g;
  let last = 0;
  for (let m = re.exec(text); m; m = re.exec(text)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1]) out.push(<b key={m.index}>{m[1]}</b>);
    else if (m[3].startsWith("/") && !m[3].startsWith("//")) out.push(<Link key={m.index} to={m[3]}>{m[2]}</Link>);
    else out.push(m[2]);
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

/** Paragraphs and lists; nothing from the answer becomes HTML. */
function Markdown({ text }: { text: string }) {
  const blocks = text.split(/\n{2,}/);
  return (
    <>
      {blocks.map((block, i) => {
        const lines = block.split("\n").filter((l) => l.trim());
        const items = lines.filter((l) => /^\s*([-*]|\d+\.)\s+/.test(l));
        if (items.length && items.length === lines.length) {
          const ordered = /^\s*\d+\./.test(lines[0]);
          const List = ordered ? "ol" : "ul";
          return <List key={i}>{lines.map((l, j) => <li key={j}>{inline(l.replace(/^\s*([-*]|\d+\.)\s+/, ""))}</li>)}</List>;
        }
        return <p key={i}>{lines.map((l, j) => <Fragment key={j}>{j > 0 && <br />}{inline(l.replace(/^#+\s*/, ""))}</Fragment>)}</p>;
      })}
    </>
  );
}

/** The records the answer was written from, so the official can check it. */
function RecordsUsed({ results }: { results: Results }) {
  const { t } = useTranslation();
  const place = (r: any) => [r.village, r.mandal, r.district].filter(Boolean).join(", ");
  const tables: [string, string[], (r: any) => ReactNode[]][] = [
    ["locations", ["name", "place", "boundary", "open"], (r) => [<Link to={r.link}>{r.name}</Link>, place(r), t(`boundary.${r.boundary_status}`, { defaultValue: r.boundary_status ?? "–" }), r.open_incidents]],
    ["incidents", ["code", "name", "state", "change", "first_seen"], (r) => [<Link to={r.link}>{r.code}</Link>, r.location, t(`state.${r.state}`), t(`change.${r.change}`), r.first_seen]],
    ["documents", ["title", "name", "type", "reference", "issued"], (r) => [<Link to={r.link}>{r.title}</Link>, r.location, t(`docs.type.${r.doc_type}`, { defaultValue: r.doc_type }), r.reference ?? "–", r.issued_on ?? "–"]],
    ["permits", ["reference", "source", "type", "from"], (r) => [<Link to={r.link}>{r.ref}</Link>, r.source, r.kind, r.valid_from]],
    ["works", ["reference", "agency", "work", "from"], (r) => [<Link to={r.link}>{r.ref}</Link>, r.agency, r.description, r.starts_on]],
    ["court-cases", ["case", "court", "state", "hearing"], (r) => [<Link to={r.link}>{r.case_no}</Link>, r.court, r.status, r.next_hearing ?? "–"]],
  ];
  const shown = tables.filter(([k]) => (results as any)[k]?.length);
  const total = shown.reduce((n, [k]) => n + (results as any)[k].length, 0);
  return (
    <details className="copilot-records">
      <summary className="small">{t("copilot.records_used", { n: total })}</summary>
      {results.note?.map((n, i) => <p key={i} className="small muted">{n.text}</p>)}
      {shown.map(([k, cols, cells]) => (
        <div key={k} className="copilot-table">
          <h3 className="small">{t(`copilot.kind.${k}`)} ({(results as any)[k].length})</h3>
          <table className="grid compact">
            <thead><tr>{cols.map((c) => <th key={c}>{t(`copilot.col.${c}`)}</th>)}</tr></thead>
            <tbody>
              {(results as any)[k].map((r: any) => <tr key={r.id}>{cells(r).map((c, i) => <td key={i}>{c}</td>)}</tr>)}
            </tbody>
          </table>
        </div>
      ))}
    </details>
  );
}

/** Ask GeoGuard (D-071): questions in plain language, answered from the records this official may see. */
export function Copilot() {
  const { t, i18n } = useTranslation();
  usePageTitle(t("copilot.title"));
  const status = useAsync(() => api<{ configured: boolean; provider: "anthropic" | "gemini" | null; model: string | null }>("/copilot/status"), []);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Braces: scrollIntoView can return a promise, which React would take for a clean-up function.
    end.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [turns]);

  const ask = async (q: string, e?: FormEvent) => {
    e?.preventDefault();
    q = q.trim();
    if (q.length < 3 || busy) return;
    const history = turns.filter((x) => x.answer).slice(-3).map((x) => ({ question: x.question, answer: x.answer! }));
    setTurns((ts) => [...ts, { question: q }]);
    setQuestion("");
    setBusy(true);
    try {
      const out = await api<any>("/copilot/ask", { json: { question: q, history, language: i18n.language === "te" ? "te" : "en" } });
      setTurns((ts) => ts.map((x, i) => (i === ts.length - 1 ? { ...x, answer: out.answer, results: out.results, counts: out.counts } : x)));
    } catch (err) {
      setTurns((ts) => ts.map((x, i) => (i === ts.length - 1 ? { ...x, error: (err as Error).message } : x)));
    } finally {
      setBusy(false);
    }
  };
  const off = status.data && !status.data.configured;

  return (
    <div className="page copilot" data-testid="copilot">
      <div className="page-head">
        <div>
          <h1><Sparkles aria-hidden="true" className="title-icon" />{t("copilot.title")}</h1>
          <p className="muted">{t("copilot.lede")}</p>
        </div>
      </div>
      {off && <p className="banner warn" data-testid="copilot-off">{t("copilot.not_set_up")}</p>}
      <p className="small muted copilot-rules">{t("copilot.rules", { provider: t(`copilot.provider.${status.data?.provider ?? "anthropic"}`) })}</p>
      <div className="copilot-thread" aria-live="polite">
        {turns.length === 0 && (
          <div className="copilot-examples">
            <p className="small muted">{t("copilot.try")}</p>
            <div className="chips">
              {EXAMPLES.map((k) => <button key={k} type="button" className="chip" disabled={!!off || busy} onClick={() => void ask(t(`copilot.${k}`))}>{t(`copilot.${k}`)}</button>)}
            </div>
          </div>
        )}
        {turns.map((x, i) => (
          <div key={i} className="copilot-turn" data-testid="copilot-turn">
            <p className="copilot-q">{x.question}</p>
            <div className="copilot-a panel">
              {x.error ? <p className="flag" role="alert">{x.error}</p>
                : x.answer === undefined ? <p className="muted copilot-thinking">{t("copilot.thinking")}</p>
                : <><Markdown text={x.answer} />{x.results && <RecordsUsed results={x.results} />}</>}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <form className="copilot-ask" onSubmit={(e) => void ask(question, e)}>
        <label className="sr-only" htmlFor="copilot-question">{t("copilot.question")}</label>
        <textarea
          id="copilot-question" rows={2} value={question} maxLength={1000} placeholder={t("copilot.placeholder")} disabled={!!off}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(question); } }}
          data-testid="copilot-question"
        />
        <button className="btn" disabled={!!off || busy || question.trim().length < 3} data-testid="copilot-send"><Send aria-hidden="true" />{t("copilot.ask")}</button>
      </form>
    </div>
  );
}
