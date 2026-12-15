"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileCheck2, FileQuestion } from "lucide-react";
import { api } from "@/services/api";

type Service = { plan_id: string; service_code: string };
type Requirements = {
  status: "matched" | "unmatched" | "ambiguous" | "incomplete";
  policy_id: string | null;
  version: string | null;
  title: string | null;
  documents: string[];
};

const explanations = {
  unmatched: "No current policy matches this plan and service. Check both codes.",
  ambiguous: "More than one policy matches. The review team will check which one applies.",
  incomplete: "This policy does not list documents for every criterion. Other records may be needed.",
};

export function useDocumentChecklist() {
  const [service, setService] = useState<Service | null>(null);
  const [lookup, setLookup] = useState<Service | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [choices, setChoices] = useState<Record<number, string>>({});

  useEffect(() => {
    if (!service) return;
    const timer = window.setTimeout(() => setLookup(service), 300);
    return () => window.clearTimeout(timer);
  }, [service]);

  const query = useQuery({
    queryKey: ["document-requirements", lookup],
    enabled: !!lookup,
    queryFn: ({ signal }) => api<Requirements>("/api/document-requirements", {
      method: "POST", body: JSON.stringify(lookup),
      signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
    }),
    retry: false,
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });

  function changeService(form: HTMLFormElement | null, selectedCode?: string) {
    const data = form && new FormData(form);
    const plan_id = String(data?.get("plan_id") ?? "").trim();
    const service_code = selectedCode ?? String(data?.get("service_code") ?? "").trim();
    setService(plan_id && service_code ? { plan_id, service_code } : null);
    setLookup(null);
    setChoices({});
    if (!form) setFiles([]);
  }

  function changeFiles(input: HTMLInputElement) {
    setFiles(Array.from(input.files ?? []));
    setChoices({});
  }

  const policy = lookup ? query.data : undefined;
  const documents = policy?.documents ?? [];
  const missing = documents.filter((_, index) => !choices[index]);
  const message = !service ? "Enter a Plan ID and select a service to see which records to include."
    : lookup && query.isError ? "The document list is unavailable. You can still submit for review."
    : !policy ? "Checking the document list…"
    : policy.status === "matched" ? "" : explanations[policy.status];
  return {
    policy, documents, message, missing, files, choices, setChoices, changeFiles, changeService,
    needsConfirmation: !!message || missing.length > 0,
  };
}

export function DocumentChecklist({ checklist }: { checklist: ReturnType<typeof useDocumentChecklist> }) {
  const { policy, documents, missing, message, files, choices, setChoices } = checklist;
  return (
    <section aria-label="Required documents" className="min-w-0 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-center justify-between gap-1">
        <strong>Required documents</strong>
        {documents.length > 0 && (
          <span className="text-xs font-medium text-indigo-800" role="status">
            {documents.length - missing.length} of {documents.length} selected
          </span>
        )}
      </div>
      <div aria-live="polite">
        {policy?.policy_id && <div className="mt-1">{policy.policy_id} · {policy.title} · v{policy.version}</div>}
        {message && <div className="mt-1 text-slate-600">{message}</div>}
      </div>
      {documents.length > 0 && (
        <>
          <div className="mt-2 text-slate-600">Match each record to a PDF above. One PDF can cover several records. We check the contents after submission.</div>
          <ul className="mt-2 divide-y divide-slate-200">
            {documents.map((name, index) => (
              <li key={name} className="grid min-w-0 gap-1 py-2">
                <label htmlFor={`record-${index}`} className="flex items-center gap-2">
                  {choices[index]
                    ? <FileCheck2 aria-hidden size={17} className="shrink-0 text-indigo-700" />
                    : <FileQuestion aria-hidden size={17} className="shrink-0 text-amber-800" />}
                  <span className="first-letter:uppercase">{name}</span>
                </label>
                <select id={`record-${index}`} className="w-full min-w-0" disabled={!files.length}
                  value={choices[index] ?? ""}
                  onChange={event => setChoices({ ...choices, [index]: event.target.value })}>
                  <option value="">No PDF selected</option>
                  {files.map((file, i) => <option key={i} value={String(i + 1)}>{i + 1}. {file.name}</option>)}
                </select>
              </li>
            ))}
          </ul>
          {missing.length === 0 && <div className="font-medium text-indigo-800">All records selected · Pending verification</div>}
        </>
      )}
    </section>
  );
}
