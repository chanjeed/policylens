import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "@/services/api";
import { useWorkbenchSession } from "./workbench";

export interface PolicySelection {
  path: string;
  page: number;
  origin: HTMLButtonElement;
}

export default function CasePolicyPreview({ selection, close, refresh }: {
  selection: PolicySelection;
  close: () => void;
  refresh: () => void;
}) {
  const { path, page, origin } = selection;
  const { account } = useWorkbenchSession();
  const panel = useRef<HTMLElement>(null);
  const [url, setUrl] = useState<string>();
  const pdf = useQuery({
    queryKey: ["case-policy", account, path],
    staleTime: Infinity,
    queryFn: async ({ signal }) => {
      // Skip an immediately discarded mount before making an audited PDF request.
      await Promise.resolve();
      signal.throwIfAborted();
      const response = await fetch(path, {
        signal, credentials: "same-origin", cache: "no-store", redirect: "error",
      });
      if (!response.ok || response.headers.get("Content-Type")?.split(";")[0] !== "application/pdf") {
        throw new ApiError(response.status, "Policy PDF unavailable.");
      }
      return response.blob();
    },
  });
  const stale = pdf.error instanceof ApiError && pdf.error.status === 409;
  useEffect(() => {
    if (!pdf.data) return;
    const objectUrl = URL.createObjectURL(pdf.data);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [pdf.data]);
  useEffect(() => {
    panel.current?.focus({ preventScroll: true });
    panel.current?.scrollIntoView({ block: "start" });
  }, [selection]);

  return (
    <section ref={panel} tabIndex={-1} className="panel detail-panel source-preview" aria-label="Policy preview">
      <div className="section-heading">
        <h2>Policy · page {page}</h2>
        <button type="button" className="citation-link" onClick={() => {
          close();
          origin.focus();
        }}>Close policy</button>
      </div>
      {pdf.isError ? (
        <div className="error-panel">
          <p role="alert">{stale ? "The case changed. Refresh to check the applied policy." : "Policy PDF unavailable."}</p>
          <button type="button" className="button" onClick={stale ? refresh : () => void pdf.refetch()}>
            {stale ? "Refresh case" : "Retry policy"}
          </button>
        </div>
      ) : url ? (
        <>
          <iframe key={page} title={`Policy page ${page}`} src={`${url}#page=${page}`} referrerPolicy="no-referrer" />
          <a href={`${path}#page=${page}`} target="_blank" rel="noopener noreferrer">Open policy PDF ↗</a>
        </>
      ) : <p role="status" className="muted">Loading policy…</p>}
    </section>
  );
}
