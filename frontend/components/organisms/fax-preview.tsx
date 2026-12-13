"use client";

import { useEffect, useState } from "react";
import { documentPath } from "@/services/api";
import type { CaseDocument } from "@/types/workbench";

type Preview = { page: number; url: string; count: number };

function FaxPages({ path }: { path: string }) {
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(100);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let url: string | undefined;
    async function load() {
      setError("");
      const response = await fetch(path + "/fax-preview/" + page, {
        signal: controller.signal, credentials: "same-origin", cache: "no-store",
      });
      if (!response.ok) {
        setError(response.status === 422 ? "This FAX page could not be read. Check the source PDF."
          : response.status === 403 || response.status === 401 ? "Preview access ended. Check your account and case status."
          : "Could not load this FAX page. Try again.");
        return;
      }
      const image = await response.blob();
      if (controller.signal.aborted) return;
      const count = Number(response.headers.get("X-Page-Count"));
      if (image.type !== "image/png" || !Number.isInteger(count) || count < page) {
        setError("Invalid FAX preview. Reload the case.");
        return;
      }
      url = URL.createObjectURL(image);
      setPreview({ page, url, count });
    }
    load().catch(() => {
      if (!controller.signal.aborted) setError("Could not reach the preview service. Try again.");
    });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [path, page, attempt]);

  const current = preview?.page === page ? preview : null;
  const count = preview?.count;
  return (
    <>
      <div className="fax-toolbar">
        <div className="button-row">
          <button type="button" className="button" aria-label="Previous FAX page"
            disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
          <span aria-live="polite">Page {page}{count ? " of " + count : ""}</span>
          <button type="button" className="button" aria-label="Next FAX page"
            disabled={!count || page >= count} onClick={() => setPage(page + 1)}>Next</button>
        </div>
        <div className="button-row">
          <button type="button" className="button" aria-label="Zoom out"
            disabled={zoom <= 50} onClick={() => setZoom(zoom - 25)}>−</button>
          <button type="button" className="button" aria-label="Fit to width" title="Fit to width"
            onClick={() => setZoom(100)}>{zoom}%</button>
          <button type="button" className="button" aria-label="Zoom in"
            disabled={zoom >= 300} onClick={() => setZoom(zoom + 25)}>+</button>
        </div>
      </div>
      {error ? (
        <div className="error-panel" role="alert">
          {error} <button className="button" type="button" onClick={() => setAttempt(attempt + 1)}>Retry</button>
        </div>
      ) : current ? (
        <div key={page} className="fax-sheet" role="region" aria-label="FAX page image" tabIndex={0}>
          <img src={current.url} style={{ width: zoom + "%" }} alt={"Original FAX page " + page} />
        </div>
      ) : <p role="status" className="blank">Loading FAX page…</p>}
    </>
  );
}

export default function FaxPreview({ caseId, documents, selected, onSelect }: {
  caseId: string; documents: CaseDocument[]; selected: string; onSelect: (id: string) => void;
}) {
  const doc = documents.find(item => item.id === selected) ?? documents[documents.length - 1];
  const path = documentPath(caseId, doc.id);
  return (
    <section className="panel detail-panel fax-preview" aria-labelledby="fax-heading">
      <div className="section-heading"><h2 id="fax-heading">FAX preview</h2>
        <span className="muted">Unmasked · Synthetic demo only</span>
      </div>
      {documents.length > 1 && (
        <select aria-label="FAX document" value={doc.id} onChange={event => onSelect(event.target.value)}>
          {documents.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      )}
      <FaxPages key={path} path={path} />
    </section>
  );
}
