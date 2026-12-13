import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import Icon from "@/components/atoms/icon";
import { Button } from "@/components/ui/button";
import { errorText, label, timestamp } from "@/lib/presentation";
import { post } from "@/services/api";
import type { PolicyRecord } from "@/types/policy";

interface SearchResult {
  hits: { page: number; text: string }[];
  mode: string;
}

export default function PolicyPreview({ policy }: { policy: PolicyRecord }) {
  const [view, setView] = useState("PDF");
  const [page, setPage] = useState(1);
  const path = `/api/policies/${policy.id}`;
  const url = `${path}/pdf#page=${page}`;
  const search = useMutation({
    mutationFn: (query: string) => post<SearchResult>(`${path}/search`, { query }),
  });

  return (
    <aside className="panel detail-panel source-preview min-w-0 lg:sticky lg:top-4">
      <div className="section-heading">
        <h2>Source document</h2>
        <a href={url} target="_blank" rel="noopener noreferrer">Open PDF ↗</a>
      </div>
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
            <p className="max-h-[60vh] overflow-auto whitespace-pre-wrap">{policy.pages[page - 1]}</p>
          )}
        </>
      )}
    </aside>
  );
}
