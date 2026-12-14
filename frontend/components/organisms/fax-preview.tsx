"use client";

import { useEffect, useState } from "react";
import { closedStatuses, label } from "@/lib/presentation";
import { documentPath } from "@/services/api";
import type { ReviewCase } from "@/types/workbench";

function FieldImage({ path, title }: { path: string; title: string }) {
  const [src, setSrc] = useState<string>();
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let url: string | undefined;
    async function load() {
      // React can dispose a preview before the effect's first request.
      await Promise.resolve();
      if (controller.signal.aborted) return;
      const response = await fetch(path, {
        signal: controller.signal, credentials: "same-origin", cache: "no-store", redirect: "error",
      });
      if (!response.ok || response.headers.get("Content-Type")?.split(";")[0] !== "image/png") {
        setUnavailable(true);
        return;
      }
      const image = await response.blob();
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(image);
      setSrc(url);
    }
    load().catch(() => {
      if (!controller.signal.aborted) setUnavailable(true);
    });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [path]);

  if (unavailable) return (
    <p role="alert" className="notice mt-2 text-sm">FAX field unavailable. Ask a clinical reviewer to verify this field.</p>
  );
  if (!src) return <p role="status" className="muted text-sm">Loading FAX field…</p>;
  return <img className="mt-2 h-auto max-w-full rounded border border-slate-200"
    src={src} alt={`FAX field · ${title}`} onError={() => setUnavailable(true)} />;
}

type Selection = { caseId: string; version: number; documentId: string; field: string };

export function useFaxPreview(entry: ReviewCase, intake: boolean) {
  const [selection, setSelection] = useState<Selection | null>(null);
  const documents = entry.documents?.filter(doc => doc.fax_preview) ?? [];
  const eligible = intake && !entry.final_decision && !closedStatuses.has(entry.status) && documents.length > 0;
  const current = selection?.caseId === entry.id && selection.version === entry.document_version
    ? documents.find(doc => doc.id === selection.documentId) : undefined;

  return function fieldPreview(field: string) {
    if (!eligible || (field !== "service_code" && field !== "diagnosis_codes" && field !== "urgency")) return null;
    const title = label(field);
    const doc = current ?? documents[documents.length - 1];
    const path = `${documentPath(entry.id, doc.id)}/fax-fields/${field}`;
    const open = !!current && selection?.field === field;
    const show = (documentId: string) => setSelection({
      caseId: entry.id, version: entry.document_version, documentId, field,
    });
    return (
      <div className="mt-2">
        <button type="button" className="citation-link" aria-expanded={open}
          aria-label={`${open ? "Hide" : "View"} field · ${title}`}
          onClick={() => open ? setSelection(null) : show(doc.id)}>
          {open ? "Hide field" : "View field"}
        </button>
        {open && documents.length > 1 && (
          <select className="mt-2 w-full" aria-label="FAX document" value={doc.id}
            onChange={event => show(event.target.value)}>
            {documents.map((item, index) => (
              <option key={item.id} value={item.id}>{item.name || `FAX ${index + 1}`}</option>
            ))}
          </select>
        )}
        {open && (entry.analysis_status === "failed" && entry.can_retry_analysis ? (
          <p role="alert" className="notice mt-2 text-sm">AI analysis failed. Select Retry AI analysis at the top of this case, then check the field again.</p>
        ) : entry.analysis_status === "queued" || entry.analysis_status === "running" ? (
          <p role="status" className="muted text-sm">Waiting for AI analysis to finish…</p>
        ) : <FieldImage key={`${path}:${entry.document_version}`} path={path} title={title} />)}
      </div>
    );
  };
}
