import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import Icon from "@/components/atoms/icon";
import { Button } from "@/components/ui/button";
import { errorText, label, timestamp } from "@/lib/presentation";
import { post } from "@/services/api";
import type { PolicyRecord } from "@/types/policy";

interface SearchResult {
  hits: { page: number; text: string }[];
  mode: string;
}

export interface SourceSelection {
  page: number;
  text: string;
  origin: HTMLButtonElement;
}

function PageText({ text, selection }: { text: string; selection?: SourceSelection }) {
  const body = useRef<HTMLParagraphElement>(null);
  // Extraction folds whitespace. Preserve the original PDF line breaks in the preview.
  const words = selection?.text.trim().split(/\s+/).map(word => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const match = words?.[0] ? new RegExp(words.join("\\s+")).exec(text) : null;
  useEffect(() => {
    const container = body.current;
    if (!container) return;
    const mark = container.querySelector("mark");
    container.scrollTop = mark ? Math.max(0, mark.offsetTop - container.clientHeight / 3) : 0;
  }, [selection, text]);
  return <>
    {selection && !match && <p className="mb-2 text-amber-900" role="status">
      No exact match on this page. Verify the wording in the PDF.
    </p>}
    <p ref={body} className="relative max-h-[55vh] overflow-auto whitespace-pre-wrap" tabIndex={0}>
      {match ? <>{text.slice(0, match.index)}<mark className="bg-amber-200">{match[0]}</mark>
        {text.slice(match.index + match[0].length)}</> : text}
    </p>
  </>;
}

export default function PolicyPreview({ policy, selection }: { policy: PolicyRecord; selection?: SourceSelection }) {
  const [view, setView] = useState("PDF");
  const [page, setPage] = useState(1);
  const preview = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!selection) return;
    setPage(selection.page);
    setView("Extracted text");
    if (window.matchMedia("(width < 64rem)").matches) {
      preview.current?.focus({ preventScroll: true });
      preview.current?.scrollIntoView({ block: "start" });
    }
  }, [selection]);
  const path = `/api/policies/${policy.id}`;
  const url = `${path}/pdf#page=${page}`;
  const search = useMutation({
    mutationFn: (query: string) => post<SearchResult>(`${path}/search`, { query }),
  });

  return (
    <aside ref={preview} tabIndex={-1} aria-label="Source document"
      className="panel detail-panel source-preview min-w-0 lg:sticky lg:top-4">
      <div className="section-heading">
        <h2>Source document</h2>
        <a href={url} target="_blank" rel="noopener noreferrer">Open PDF ↗</a>
      </div>
      {selection?.origin.isConnected && <button className="citation-link mb-2 lg:hidden" onClick={() => {
        selection.origin.focus();
        selection.origin.scrollIntoView({ block: "center" });
      }}>Back to review</button>}
      <div className="tab-row" role="group" aria-label="Document view">
        {["PDF", "Extracted text", "Test search", "History"].map(tab => (
          <button key={tab} aria-pressed={view === tab} onClick={() => setView(tab)}>{tab}</button>
        ))}
      </div>
      {view === "History" && (
        <ol className="history-list max-h-[60vh] overflow-auto">
          {policy.history.map(({ action, actor, at }, index) => (
            <li key={index}>
              <div><strong>{label(action)}</strong><time dateTime={at}>{timestamp(at)}</time></div>
              <small>{actor}</small>
            </li>
          ))}
          {!policy.history.length && <li>No events recorded.</li>}
        </ol>
      )}
      {view !== "History" && !policy.pages.length && (
        <p className="muted">No pages available yet.</p>
      )}
      {view === "Test search" && !!policy.pages.length && (
        <div className="stack">
          <form className="stack" onSubmit={event => {
            event.preventDefault();
            search.mutate(String(new FormData(event.currentTarget).get("query")).trim());
          }}>
            <label htmlFor="query">Search this version only</label>
            <input type="search" name="query" id="query" required maxLength={200} placeholder="Enter a coverage question" />
            <Button disabled={search.isPending}><Icon name="search" />{search.isPending ? "Searching…" : "Search"}</Button>
          </form>
          {search.isError && <p role="alert" className="error-panel">{errorText(search.error)}</p>}
          {search.data && <>
            <p className="muted" role="status">{search.data.hits.length} passages · {search.data.mode}</p>
            <ol className="criterion-list max-h-[46vh] overflow-auto">
              {search.data.hits.map((hit, index) => (
                <li key={index}>
                  <button className="citation-link" onClick={() => {
                    setPage(hit.page);
                    setView("PDF");
                  }}>Page {hit.page}</button>
                  <p>{hit.text}</p>
                </li>
              ))}
            </ol>
          </>}
        </div>
      )}
      {(view === "PDF" || view === "Extracted text") && !!policy.pages.length && (
        <>
          <label className="mb-2 flex items-center gap-2 text-sm">Page
            <select value={page} onChange={event => setPage(Number(event.target.value))}>
              {policy.pages.map((_, i) => <option key={i}>{i + 1}</option>)}
            </select>
            of {policy.pages.length}
          </label>
          {view === "PDF" ? <iframe key={url} title="Policy PDF" src={url} /> : (
            <PageText key={page} text={policy.pages[page - 1]} selection={selection?.page === page ? selection : undefined} />
          )}
        </>
      )}
    </aside>
  );
}
