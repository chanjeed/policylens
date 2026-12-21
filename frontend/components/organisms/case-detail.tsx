"use client";

import { skipToken, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { reviewAction } from "@/lib/review-action";
import { queueQuery, queueView, type QueueView } from "@/services/queue";
import { useContext, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { CaseChatTarget, LeaveContext } from "./workbench";
import { DrawerState } from "../providers/providers";
import { toast } from "sonner";
import { Group, Panel, Separator } from "react-resizable-panels";
import Badge from "@/components/atoms/badge";
import Icon from "@/components/atoms/icon";
import { caseReference, caseService, closedStatuses, deadlineDisplay, errorText, label, serviceLabel, timestamp } from "@/lib/presentation";
import { useDeadlineClock } from "@/hooks/use-deadline-clock";
import { api, ApiError, casePath, documentPath, post } from "@/services/api";
import type { CaseDocument, CaseEvent, Citation, Criterion, ReviewCase } from "@/types/workbench";
import { Copilot, DecisionForm, DocumentUpload, IntakeCorrection, editableFields } from "./case-actions";
import { useWorkbenchSession } from "./workbench";
import { useFaxPreview } from "./fax-preview";
import CasePolicyPreview, { type PolicySelection } from "./case-policy-preview";
import RequestPanel, { RequestHistory } from "./information-request";
import ReviewerNotes from "./reviewer-notes";
import CaseAssignment from "./case-assignment";
import CaseWithdrawal from "./case-withdrawal";
import EvaluationCandidate from "./evaluation-candidate";
import "./review-panels.css";

const tabs = [
  { id: "overview", label: "Overview" },
  { id: "evidence", label: "Policy & evidence" },
  { id: "notes", label: "Reviewer Notes" },
  { id: "documents", label: "Documents" },
  { id: "history", label: "History" },
] as const;

type Tab = typeof tabs[number]["id"];

interface Field {
  needsReview?: boolean;
  name: string;
  value: string;
  confidence: number | null;
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) return value.map(displayValue).join(", ") || "—";
  if (typeof value === "object") return "—";
  return String(value);
}

function displayFields(fields: ReviewCase["fields"]): Field[] {
  return Object.entries(fields ?? {}).map(([name, raw]) => {
    if (raw && typeof raw === "object" && !Array.isArray(raw) && "value" in raw) {
      const confidence = "confidence" in raw && typeof raw.confidence === "number" ? raw.confidence : null;
      return { name, value: displayValue(raw.value), confidence, needsReview: "needs_review" in raw && raw.needs_review === true };
    }
    return { name, value: displayValue(raw), confidence: null };
  });
}

function PolicyCheck({ diagnostic }: { diagnostic: NonNullable<ReviewCase["policy_diagnostic"]> }) {
  const { code, plan_id, service_code, received_date } = diagnostic;
  const planAbsent = code === "no_published_plan";
  const noEdition = code === "no_effective_edition";
  const matchesService = ["policy_id_mismatch", "policy_version_mismatch", "multiple_matches", "matched"].includes(code);
  return (
    <div className="stack mt-3" data-policy-check={code}>
      <h3 className="font-semibold">Applicable policy · {code === "matched" ? "Match found" : "Internal check"}</h3>
      <p>{diagnostic.message}</p>
      <dl className="field-grid">
        <div><dt>Plan ID · {!plan_id ? "Missing" : planAbsent ? "No published policy" : "Lookup value"}</dt>
          <dd>{plan_id || "Not supplied"}</dd></div>
        <div><dt>Service code · {!service_code ? "Missing" : code === "no_service_match" ? "No match" : matchesService ? "Matched" : "Not checked"}</dt>
          <dd>{service_code || "Not supplied"}</dd></div>
        <div><dt>Received (UTC) · {noEdition ? "No effective edition" : matchesService || code === "no_service_match" ? "Edition available" : "Lookup date"}</dt>
          <dd>{received_date || "Unavailable"}</dd></div>
      </dl>
      <p><strong>Next step</strong> · {diagnostic.next_step}</p>
    </div>
  );
}

function ClinicalSummary({ citations, openCitation }: {
  citations: Citation[];
  openCitation: (citation: Citation) => void;
}) {
  const excerpts = citations.filter(item => item.text?.trim() && item.document_id && item.page > 0);
  if (!excerpts.length) return null;

  return (
    <section className="panel detail-panel" aria-labelledby="clinical-summary">
      <div className="section-heading"><h2 id="clinical-summary">Clinical summary</h2></div>
      <p className="muted text-sm">Selected excerpts cover only part of the clinical record. Verify each finding against its source.</p>
      <ul className="mt-3 space-y-3">
        {excerpts.map((item, index) => (
          <li key={`${item.document_id}-${item.page}-${index}`}>
            <p className="whitespace-pre-wrap break-words">{item.text}</p>
            <button type="button" className="citation-link" onClick={() => openCitation(item)}>
              <Icon name="document" width={15} height={15} /> Source · p. {item.page}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

const usd = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", maximumFractionDigits: 0,
});

function Overview({ entry, viewDocuments, openCitation, onCorrect }: {
  entry: ReviewCase;
  viewDocuments: () => void;
  openCitation?: (citation: Citation) => void;
  onCorrect?: () => Promise<unknown>;
}) {
  const fields = displayFields(entry.fields).filter(field => !onCorrect || !Object.hasOwn(editableFields, field.name));
  const session = useWorkbenchSession();
  const canViewIds = session.capabilities.includes("view_case_ids");
  const identifiers = useQuery({
    queryKey: ["case-identifiers", session.account, entry.id, entry.document_version],
    queryFn: ({ signal }) => api<{ member_id: string | null; provider_id: string | null }>(
      `${casePath(entry.id)}/identifiers`, { signal },
    ),
    enabled: canViewIds,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  });
  // Keep audited identifiers out of the shared case response and discard them on exit.
  const ids = canViewIds && identifiers.isSuccess ? identifiers.data : null;
  const { role } = session;
  const fieldPreview = useFaxPreview(entry, role === "intake");
  const review = role === "provider" || entry.status === "withdrawn" ? [] : entry.intake_review_fields ?? [];
  const fieldsToCheck = review.filter(field => field !== "applicable_policy");
  const policyCheck = review.includes("applicable_policy") && entry.policy_change?.reason !== "new_match";
  const blocked = role === "intake" && !entry.information_request_fields?.length &&
    !entry.clinical_draft_pending && !entry.information_requests?.some(item => !item.sent_at);
  const summary = openCitation && <ClinicalSummary citations={entry.clinical_summary ?? []} openCitation={openCitation} />;
  return (
    <>
      {!entry.second_review && summary}
      <section className="panel detail-panel">
        <div className="section-heading"><h2 id="overview-title" tabIndex={-1}>Case overview</h2></div>
        <dl className="field-grid">
          <div><dt>Received</dt><dd>{timestamp(entry.received_at)}</dd></div>
          <div><dt>Decision deadline</dt><dd>{timestamp(entry.due_at)}</dd></div>
          <div><dt>Service</dt><dd>{serviceLabel(entry)}</dd></div>
          <div>
            <dt>{role === "provider" ? "Submitted estimated cost" : "Estimated cost"}</dt>
            <dd>{entry.estimated_cost == null ? "Unknown" : usd.format(entry.estimated_cost)}</dd>
          </div>
        </dl>
        {role !== "provider" && entry.second_review && (
          <div className="notice mt-3">
            <strong>Second physician review required</strong>
            <p>{entry.second_review.reason === "high_cost"
              ? `The estimated cost meets or exceeds the ${usd.format(entry.second_review.threshold)} threshold.`
              : `The first decision still requires a second signature. The current threshold is ${usd.format(entry.second_review.threshold)}.`}
              {" "}Two different physicians must agree on the outcome.</p>
          </div>
        )}
      </section>
      {entry.second_review && summary}
      {review.length > 0 && (
        <section className="panel detail-panel" aria-labelledby="intake-review">
          <div className="section-heading"><h2 id="intake-review" tabIndex={-1}>Intake review required</h2></div>
          {policyCheck && (entry.policy_diagnostic
            ? <PolicyCheck diagnostic={entry.policy_diagnostic} />
            : <p>Applicable policy · Check the current analysis before requesting records.</p>)}
          {fieldsToCheck.length > 0 && <ul className="missing-list">
            {fieldsToCheck.map(field => (
              <li key={field}>
                <strong>{field === "member_id" ? "Member ID" : label(field)}</strong>
                {["attachments", "attachment", "documents"].includes(field)
                  ? " — Check the submitted pages for readability."
                  : " — Missing or unverified. Compare with the submission."}
              </li>
            ))}
          </ul>}
          {blocked && <p className="notice mt-3">No intake draft suggested. Resolve these checks internally. Clinical suggestions are available only to nurses and physicians.</p>}
          <div className="button-row mt-3">
            {onCorrect && <button type="button" className="button" onClick={() => {
              const heading = document.getElementById("submission-fields");
              heading?.scrollIntoView({ block: "center" });
              heading?.focus({ preventScroll: true });
            }}>Correct intake fields</button>}
            <button type="button" className="button" onClick={viewDocuments}>View submission</button>
          </div>
        </section>
      )}
      {isReviewer(session) && entry.patient_context && <PatientContext context={entry.patient_context} />}
      {entry.status !== "withdrawn" && <RequestPanel key={`${role}-${entry.id}-${entry.document_version}-${entry.information_requests?.[0]?.revision ?? 0}`} entry={entry} />}
      {(onCorrect || fields.length > 0) && (
        <section className={onCorrect ? "panel detail-panel correction @container" : "panel detail-panel"}>
          <div className="section-heading"><h2 id="submission-fields" tabIndex={-1}>Extracted submission fields</h2></div>
          {onCorrect && <IntakeCorrection key={entry.id} entry={entry} onComplete={onCorrect} fieldPreview={fieldPreview} />}
          {fields.length > 0 && <dl className="field-grid mt-3">
            {fields.map((field) => (
              <div key={field.name}>
                <dt>{label(field.name)}</dt>
                <dd>{ids && (field.name === "member_id" || field.name === "provider_id")
                  ? ids[field.name] || "—" : field.value}{fieldPreview(field.name)}</dd>
                {field.confidence !== null && <small className={field.needsReview ? "deadline-risk" : "muted"}>{Math.round(field.confidence * 100)}% confidence{field.needsReview ? " · review" : ""}</small>}
              </div>
            ))}
          </dl>}
          {canViewIds && identifiers.isError && <p role="status">Could not load member and provider IDs.</p>}
        </section>
      )}
    </>
  );
}

function isReviewer({ role, capabilities }: ReturnType<typeof useWorkbenchSession>) {
  return capabilities.includes("review_documents") && (role === "nurse" || role === "physician");
}

function PatientContext({ context }: { context: NonNullable<ReviewCase["patient_context"]> }) {
  const { age, gender, total, decisions } = context;
  return (
    <section className="panel detail-panel" aria-labelledby="patient-context">
      <div className="section-heading">
        <h2 id="patient-context">Patient context</h2>
      </div>
      <dl className="field-grid">
        <div><dt>Age at receipt</dt><dd>{age ?? "Unknown"}</dd></div>
        <div><dt>Gender</dt><dd>{gender || "Unknown"}</dd></div>
        <div><dt>Prior authorization decisions</dt><dd>{total}</dd></div>
      </dl>
      {total > 0 && (
        <>
          <p className="muted mt-3 text-sm">Latest {decisions.length} of {total} decisions before case receipt</p>
          <ol className="mt-2 space-y-3 text-sm">
            {decisions.map((item, index) => (
              <li className="break-words" key={`${item.decision_date}-${index}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <strong>{item.service_name}</strong>
                  <Badge value={item.decision} />
                  <time className="muted" dateTime={item.decision_date}>{timestamp(item.decision_date)}</time>
                </div>
                <p>{item.reason}</p>
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  );
}

function groupCriteria(criteria: Criterion[]) {
  return {
    all: criteria,
    attention: criteria.filter(item => item.status === "not_met" || item.status === "unclear"),
    not_met: criteria.filter(item => item.status === "not_met"),
    unclear: criteria.filter(item => item.status === "unclear"),
    met: criteria.filter(item => item.status === "met"),
  };
}

type CriteriaGroups = ReturnType<typeof groupCriteria>;
type CriteriaFilter = keyof CriteriaGroups;
const filters: { id: CriteriaFilter; name: string }[] = [
  { id: "all", name: "All" },
  { id: "attention", name: "Needs attention" },
  { id: "not_met", name: label("not_met") },
  { id: "unclear", name: label("unclear") },
  { id: "met", name: label("met") },
];

function Criteria({ groups, filter, setFilter, openCitation, openPolicy }: {
  groups: CriteriaGroups;
  filter: CriteriaFilter;
  setFilter: (filter: CriteriaFilter) => void;
  openCitation: (value: Citation) => void;
  openPolicy?: (page: number, origin: HTMLButtonElement) => void;
}) {
  if (!groups.all.length) return <p className="blank">No policy criteria are available yet.</p>;
  const selected = groups[filter].length ? filter : "all";

  return (
    <>
    <div role="group" aria-label="Filter policy criteria" className="mb-3 flex flex-wrap gap-2">
      {filters.map(({ id, name }) => (
        <button key={id} type="button" aria-pressed={selected === id} disabled={!groups[id].length}
          onClick={() => setFilter(id)}
          className="inline-flex items-center gap-2 rounded-full border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 disabled:opacity-60 aria-pressed:border-indigo-700 aria-pressed:bg-indigo-700 aria-pressed:text-white">
          {name} <span className="font-semibold tabular-nums">{groups[id].length}</span>
        </button>
      ))}
    </div>
    <ul className="criterion-list">
      {groups[selected].map((criterion) => (
        <li key={criterion.criterion_id}>
          <div className="criterion-heading"><h3>{criterion.description || criterion.criterion_id}</h3><Badge value={criterion.status} /></div>
          {criterion.description && <p className="criterion-id">{criterion.criterion_id}</p>}
          {openPolicy && (
            <div className="flex flex-wrap gap-x-4">
              {[...new Set([criterion.policy_page, ...(criterion.supporting_policy_pages ?? [])])].map(page =>
                page && Number.isInteger(page) && page > 0 ? (
                  <button key={page} type="button" className="citation-link"
                    onClick={event => openPolicy(page, event.currentTarget)}>
                    Policy p.{page}
                  </button>
                ) : null)}
            </div>
          )}
          {criterion.reason && <p>{criterion.reason}</p>}
          {!!criterion.required_documents?.length && <p className="criterion-id">Expected records: {criterion.required_documents.join(", ")}</p>}
          {criterion.citation?.text && <blockquote>{criterion.citation.text}</blockquote>}
          {criterion.citation && (
            <button className="citation-link" type="button" onClick={() => criterion.citation && openCitation(criterion.citation)}>
              <Icon name="document" width={15} height={15} /> Evidence · p. {criterion.citation.page}
            </button>
          )}
        </li>
      ))}
    </ul>
    </>
  );
}

function RecommendationDetails({ groups, onReview, openCitation }: {
  groups: CriteriaGroups;
  onReview: () => void;
  openCitation: (citation: Citation) => void;
}) {
  const { all, attention, not_met, unclear, met } = groups;
  if (!all.length) return null;
  const single = attention.length === 1 ? attention[0] : null;
  const source = single?.citation;
  const other = all.length - met.length - attention.length;

  return (
    <div className="my-2 space-y-2">
      <div className="criteria-distribution" aria-hidden="true">
        <span style={{ flexGrow: met.length }} />
        <span style={{ flexGrow: not_met.length }} />
        <span style={{ flexGrow: unclear.length }} />
        {other > 0 && <span className="bg-slate-400" style={{ flexGrow: other }} />}
      </div>
      {met.length === all.length ? <p>All policy criteria met ({met.length}).</p> : (
        <p className="text-sm">{met.length} met · {not_met.length} not met · {unclear.length} unclear{other > 0 && ` · ${other} other`}</p>
      )}
      {single && (
        <div className="rounded-lg bg-amber-50 p-3 text-sm text-amber-950">
          <strong>{single.description || single.criterion_id} ({label(single.status)})</strong>
          {single.reason && <p>{single.reason}</p>}
          {source && <button type="button" className="citation-link" onClick={() => openCitation(source)}>
            View source · p. {source.page}
          </button>}
        </div>
      )}
      {attention.length > 1 && <details className="text-sm">
        <summary className="cursor-pointer">Flagged items ({attention.length})</summary>
        <ul className="mt-2 list-disc pl-4">
          {attention.map(item => (
            <li key={item.criterion_id}>{item.description || item.criterion_id} ({label(item.status)})</li>
          ))}
        </ul>
      </details>}
      {attention.length > 0 && <button type="button" className="citation-link" onClick={onReview}>
        Review flagged criteria ({attention.length})
      </button>}
    </div>
  );
}

function DocumentList({ documents, caseId, review, original }: {
  documents: CaseDocument[]; caseId: string; review: boolean; original: boolean;
}) {
  return documents.length === 0 ? <p className="blank">No document is available.</p> : (
    <ul className="document-list">
      {documents.map((document) => {
        const name = document.name || document.filename || document.id;
        return (
          <li key={document.id}>
            <Icon name="document" />
            <div><strong>{name}</strong>{document.page_count && <small>{document.page_count} {document.page_count === 1 ? "page" : "pages"}</small>}</div>
            <div className="document-actions">
              {review && <a href={documentPath(caseId, document.id)} target="_blank" rel="noreferrer">Open masked PDF <span aria-hidden="true">↗</span></a>}
              {original && <a href={`${documentPath(caseId, document.id)}/original`}>Download original</a>}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function History({ history }: { history: CaseEvent[] }) {
  return history.length === 0 ? <p className="blank">No case events recorded.</p> : (
    <ol className="history-list">
      {history.map((item, index) => (
        <li key={`${item.at}-${index}`}>
          <div>
            <strong>{item.first_decision
              ? `First decision · ${label(item.first_decision)}`
              : label(item.event) + (item.outcome ? ` · ${label(item.outcome)}` : "")}</strong>
            <time dateTime={item.at}>{timestamp(item.at)}</time>
          </div>
          {item.first_decision && <p>Second review required at the time of this decision.</p>}
          {item.actor && <small>{item.actor}</small>}
          {item.reason && <p>{item.reason}</p>}
        </li>
      ))}
    </ol>
  );
}

function PolicyChangeNotice({ entry, refresh, offline }: {
  entry: ReviewCase; refresh: () => Promise<unknown>; offline: boolean;
}) {
  const reanalyze = useMutation({
    mutationFn: (recordId: string) => post(`${casePath(entry.id)}/analysis/reanalyze`, {
      document_version: entry.document_version, policy_record_id: recordId,
    }),
    onSuccess: async () => {
      toast.success("Re-analysis queued. This case will update automatically.");
      await refresh();
    },
    onError: async error => {
      if (error instanceof ApiError && error.status === 409) await refresh();
    },
  });
  const change = entry.policy_change;
  const previous = entry.applied_policy;
  if (!change) return null;
  const firstMatch = change.reason === "new_match";
  const current = change.current;
  return (
    <section className="deadline-warning mb-3 break-words" aria-labelledby="policy-change">
      <h2 id="policy-change">{firstMatch ? "Re-analysis required" : current ? "Policy version changed" : "Policy verification required"}</h2>
      {firstMatch && <p className="mt-2">No policy matched during the previous analysis. Re-analyze this case to check the submitted records against the newly available policy.</p>}
      {previous && <p className="mt-2">Analyzed with {previous.id} · Version {previous.version} ({change.previous_status}).</p>}
      {current ? (
        <p>The current catalog matches {current.title} · {current.id} · Version {current.version} (effective {current.effective_date}) to the receipt date.</p>
      ) : (
        <p>{change.reason === "multiple_matches" ? "Multiple published policies match this request."
          : "No matching published edition could be verified."} Check the plan, service and receipt date with the policy administrator.</p>
      )}
      {current && change.can_reanalyze && (
        <div className="mt-3">
          <p>{!firstMatch && "Re-analysis is optional. "}It uses the existing files and preserves the previous result.</p>
          <button type="button" className="button mt-2" disabled={offline || reanalyze.isPending || reanalyze.isSuccess}
            onClick={() => {
              if (window.confirm(`Re-analyze ${caseReference(entry)} with ${current.id} version ${current.version}? This starts a new document version. Information request drafts from this version will not carry over.`)) {
                reanalyze.mutate(current.record_id);
              }
            }}>
            {reanalyze.isPending ? "Queuing…" : reanalyze.isSuccess ? "Queued" : "Re-analyze case"}
          </button>
          {reanalyze.isError && <p role="alert">{reanalyze.error instanceof ApiError && reanalyze.error.status === 409
            ? "The case or policy changed. Check the updated version before trying again."
            : errorText(reanalyze.error)}</p>}
        </div>
      )}
    </section>
  );
}

function AnalysisNotice({ entry, refresh }: { entry: ReviewCase; refresh: () => Promise<unknown> }) {
  const retry = useMutation({
    mutationFn: () => post(`${casePath(entry.id)}/analysis/retry`, { document_version: entry.document_version }),
    onSuccess: refresh,
    onError: async error => {
      if (error instanceof ApiError && error.status === 409) await refresh();
    },
  });

  if (entry.analysis_status === "queued" || entry.analysis_status === "running") {
    return <p className="notice" role="status">AI analysis is {entry.analysis_status}. This page updates automatically.</p>;
  }
  if (retry.isSuccess && entry.analysis_status === "completed") {
    return <p className="notice" role="status">Analysis completed. Review the updated case.</p>;
  }
  if (entry.analysis_status !== "failed") return null;

  return (
    <div className="error-panel">
      <div className="button-row">
        <strong role="status">AI analysis failed.</strong>
        {entry.can_retry_analysis && (
          <button type="button" className="button" disabled={retry.isPending} onClick={() => retry.mutate()}>
            {retry.isPending ? "Retrying…" : "Retry AI analysis"}
          </button>
        )}
      </div>
      {entry.can_retry_analysis && <p>Retry with the current documents. The decision deadline stays the same.</p>}
      {retry.isError && <p role="alert">{retry.error instanceof ApiError && retry.error.status === 409
        ? "The case changed. Review the updated case before retrying."
        : errorText(retry.error)}</p>}
    </div>
  );
}

function DuplicateReview({ entry }: { entry: ReviewCase }) {
  const session = useWorkbenchSession();
  const client = useQueryClient();
  const router = useRouter();
  const review = useMutation({
    mutationFn: (body: { candidate_id: string; decision: "merge" | "separate" }) =>
      post<ReviewCase>(`${casePath(entry.id)}/duplicate`, body),
    onSuccess: (result, body) => {
      client.setQueryData(["case", session.account, result.id], result);
      void client.invalidateQueries({ queryKey: ["cases", session.account] });
      if (result.id !== entry.id) router.replace(`/cases/${encodeURIComponent(result.id)}`);
      toast.success(body.decision === "merge" ? "Cases merged" : "Cases kept separate");
    },
    onError: error => {
      if (error instanceof ApiError && error.status === 409) {
        void client.invalidateQueries({ queryKey: ["case", session.account, entry.id] });
      }
    },
  });
  return (
    <section className="panel detail-panel mb-4" aria-labelledby="duplicate-title">
      <h2 id="duplicate-title">Possible duplicate</h2>
      <p>The provider account, member, service code and service date match. Check the original submissions before merging.</p>
      {entry.duplicate_candidates?.map(id => (
        <div key={id} className="button-row items-center">
          <a className="citation-link break-all" href={`/cases/${encodeURIComponent(id)}`} target="_blank" rel="noreferrer">
            Compare case {entry.duplicate_case_numbers?.[id] ?? id} ↗
          </a>
          <button className="button" disabled={review.isPending} onClick={() => {
            if (window.confirm(`Merge this request with case ${entry.duplicate_case_numbers?.[id] ?? id}? Both records will share one case and deadline.`)) {
              review.mutate({ candidate_id: id, decision: "merge" });
            }
          }}>Merge cases</button>
          <button className="button" disabled={review.isPending} onClick={() =>
            review.mutate({ candidate_id: id, decision: "separate" })}>Keep separate</button>
        </div>
      ))}
      {review.isError && <p role="alert" className="error-panel">{errorText(review.error)}</p>}
    </section>
  );
}

function AdjacentPage({ view, page, caseId }: { view: QueueView; page: number; caseId: string }) {
  const { account } = useWorkbenchSession();
  const client = useQueryClient();
  const query = useQuery(queueQuery(account, view, page));
  useEffect(() => {
    if (query.data?.cases.some(item => item.id === caseId)) {
      client.setQueryData(["queue-view", account], queueView(view, query.data, 0));
    }
  }, [account, caseId, client, query.data, view]);
  if (query.isError) {
    return <button type="button" className="button" onClick={() => void query.refetch()}>Retry case navigation</button>;
  }
  return null;
}

function QueueNavigation({ caseId }: { caseId: string }) {
  const session = useWorkbenchSession();
  const { data: view } = useQuery<QueueView>({
    queryKey: ["queue-view", session.account], queryFn: skipToken, gcTime: Infinity,
  });
  const order = view?.order ?? [];
  const index = order.indexOf(caseId);
  const offset = view?.nextId === caseId ? 1 : view?.previousId === caseId ? -1 : 0;
  const inbox = view?.inbox && (index >= 0 || offset !== 0);
  function adjacent(id: string | null | undefined, text: string) {
    if (!id) return null;
    return (
      <Link className="button" href={`/cases/${encodeURIComponent(id)}`} prefetch={false}>{text}</Link>
    );
  }
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <Link href={inbox ? "/?view=inbox" : "/"} className="back-link">
        <Icon name="back" /> {inbox ? session.role === "provider" ? "Provider inbox" : "Request drafts" : "Review queue"}
      </Link>
      {view && offset !== 0 && <AdjacentPage view={view} page={view.page + offset} caseId={caseId} />}
      {view && index >= 0 && view.total > 1 && (
        <nav aria-label="Case navigation" className="flex flex-wrap items-center gap-2">
          {adjacent(order[index - 1] ?? view.previousId, "Previous case")}
          <span className="muted text-sm">Case {(view.page - 1) * view.pageSize + index + 1} of {view.total}</span>
          {adjacent(order[index + 1] ?? view.nextId, "Next case")}
        </nav>
      )}
    </div>
  );
}

export default function CaseDetail({ caseId }: { caseId: string }) {
  const decision = useContext(LeaveContext);
  const session = useWorkbenchSession();
  const router = useRouter();
  const panel = useSearchParams().get("panel");
  const [selectedTab, setTab] = useState<Tab | null>(null);
  const now = useDeadlineClock();
  const [citation, setCitation] = useState<Citation | null>(null);
  const [criteriaFilter, setCriteriaFilter] = useState<CriteriaFilter>("all");
  const [policySelection, setPolicySelection] = useState<PolicySelection | null>(null);
  const query = useQuery({
    queryKey: ["case", session.account, caseId],
    queryFn: ({ signal }) => api<ReviewCase>(casePath(caseId), { signal }),
    refetchInterval: 10_000,
  });
  const entry = query.data;
  useEffect(() => {
    setCriteriaFilter("all");
    setCitation(null);
  }, [caseId, entry?.document_version]);
  useEffect(() => {
    // An OCR match may have consolidated a fax after the original receipt.
    if (entry && entry.id !== caseId) router.replace(`/cases/${encodeURIComponent(entry.id)}`);
  }, [entry, caseId, router]);

  function openCitation(value: Citation) {
    setPolicySelection(null);
    setCitation(value);
    setTab("evidence");
    requestAnimationFrame(() => document.getElementById("evidence-title")?.focus());
  }

  const chatTarget = useContext(CaseChatTarget);
  const [, setChatOpen] = useContext(DrawerState);

  const canReview = session.capabilities.includes("review_documents");
  const canUseNotes = isReviewer(session);
  const closed = entry ? closedStatuses.has(entry.status) || Boolean(entry.final_decision) : false;
  const editable = !closed && entry?.status !== "pended_info";
  const physician = session.role === "physician" && session.capabilities.includes("decide");
  const nurse = session.role === "nurse" && canReview && session.capabilities.includes("approve_clear");
  const canDecide = (physician && editable && !entry?.already_signed) || (nurse && !closed);
  const canUpload = session.capabilities.includes("upload") && editable;
  const canCorrect = session.role === "intake" && editable;

  const refreshFailed = query.isError && !!entry &&
    (query.error instanceof TypeError || (query.error instanceof ApiError && query.error.status >= 500));
  if (query.isError && !refreshFailed) return (
    <>
      <QueueNavigation caseId={caseId} />
      <div className="error-panel" role="alert">
        <p>Could not load this case. {errorText(query.error)}</p>
        <button type="button" className="button" disabled={query.isFetching} onClick={() => void query.refetch()}>
          {query.isFetching ? "Loading…" : "Retry loading case"}
        </button>
      </div>
    </>
  );
  if (!entry) return <p className="panel blank" role="status">Loading case…</p>;

  const action = reviewAction(entry, session);
  // Recheck the queue shortcut against the latest details before opening evidence.
  const tab = selectedTab ?? (panel === "evidence" && action?.tab === "evidence" ? "evidence" : "overview");
  const canAsk = session.capabilities.includes("copilot");
  const withdrawn = entry.status === "withdrawn";
  const showRecommendation = !withdrawn && canReview && Boolean(entry.ai_recommendation);
  const modelAssisted = entry.recommendation_source === "model";
  const groups = groupCriteria(entry.criteria ?? []);
  const canJump = canDecide && (!nurse || entry.nurse_approval_blocker === null);
  const due = deadlineDisplay(entry.due_at, now);
  const reason = entry.reason?.trim();
  const genericReason = !reason || reason === label(entry.status) || reason === action?.label ||
    (entry.status === "needs_review" && action?.tab === "evidence" && reason === "Clinical review required");
  const attentionCount = groups.attention.length;
  const guidance = !genericReason ? reason : action?.tab === "evidence" && attentionCount > 0
    ? `Check the evidence for ${attentionCount} flagged ${attentionCount === 1 ? "criterion" : "criteria"}.`
    : null;

  function reviewCriteria(filter: CriteriaFilter) {
    setPolicySelection(null);
    setCitation(null);
    setTab("evidence");
    setCriteriaFilter(filter);
    requestAnimationFrame(() => document.getElementById("criteria-title")?.focus());
  }
  const policy = canReview && tab === "evidence" ? entry.applied_policy : null;
  const policyPath = policy && `${casePath(entry.id)}/policy/pdf?${new URLSearchParams({
    document_version: String(entry.document_version), record_id: policy.record_id,
  })}`;
  const openPolicy = policyPath
    ? (page: number, origin: HTMLButtonElement) => setPolicySelection({ path: policyPath, page, origin })
    : undefined;
  const selectedPolicy = policySelection?.path === policyPath ? policySelection : null;
  const showEvidence = canReview && tab === "evidence" && !selectedPolicy && citation !== null;
  const showDecision = canReview && (showRecommendation || !!entry.final_decision || entry.second_review_pending);
  const hasAside = canDecide || showRecommendation || showDecision || showEvidence || !!selectedPolicy;
  const overview = (
    <Overview entry={entry} viewDocuments={() => setTab("documents")}
      openCitation={canReview ? openCitation : undefined} onCorrect={canCorrect ? () => query.refetch() : undefined} />
  );

  return (
    <>
      <QueueNavigation caseId={caseId} />
      {refreshFailed && (
        <div className="error-panel" role="alert">
          <p>Could not refresh this case. Showing the last available information. Retry before recording a decision.</p>
          <button type="button" className="button" disabled={query.isFetching} onClick={() => void query.refetch()}>
            {query.isFetching ? "Loading…" : "Retry loading case"}
          </button>
        </div>
      )}
      <section className="page-heading case-heading">
        <div className="case-identity">
          <h1>{caseReference(entry)}</h1>
          <p>{caseService(entry)}</p>
        </div>
        <div className="case-timing">
          <div><Badge value={entry.urgency_review ?? entry.urgency} />
            {entry.policy_change && entry.status === "ready" && !entry.final_decision
              ? <span className="badge badge-attention">Verify policy</span>
              : <Badge value={entry.final_decision || entry.status} />}
          </div>
          {!withdrawn && <span className={closed ? undefined : due.className} title={timestamp(entry.due_at)}>
            <Icon name="clock" /> {closed ? "Review complete" : due.text}
          </span>}
          {!closed && (session.role === "provider" || session.role === "intake") &&
            <CaseWithdrawal key={`${session.account}-${entry.id}`} entry={entry} offline={refreshFailed} />}
          {canJump && (
            <button type="button" className="citation-link decision-jump" onClick={() => {
              const heading = document.getElementById("decision-heading");
              heading?.focus({ preventScroll: true });
              heading?.scrollIntoView({ block: "start" });
            }}>Go to decision</button>
          )}
        </div>
      </section>
      {entry.assigned_to !== undefined && ["intake", "nurse", "physician"].includes(session.role) && (
        <CaseAssignment key={`${session.account}-${entry.id}-${entry.assigned_to}`} entry={entry} closed={closed} />
      )}
      {!withdrawn && <AnalysisNotice key={`${session.account}-${entry.id}-${entry.document_version}`} entry={entry} refresh={() => query.refetch()} />}
      {canReview && entry.local_fallback && (
        <div role="status" className="mb-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-950">
          <strong>Local analysis requires review.</strong> OpenAI was unavailable. The analysis used local Ollama.
          {" "}Verify the findings against the source documents.
        </div>
      )}
      {!withdrawn && canReview && entry.policy_change && <PolicyChangeNotice
        key={`${entry.id}-${entry.document_version}-${entry.policy_change.current?.record_id}`}
        entry={entry} refresh={() => query.refetch()} offline={refreshFailed} />}
      {(!entry.analysis_status || entry.analysis_status === "completed") && (guidance || action) && (
        <section aria-label={action ? "Next action" : "Case status"} className="notice case-guidance flex flex-wrap items-center justify-between gap-2">
          <div><strong>{action ? "Next action" : "Case status"}</strong>
            {guidance && <p>{guidance}</p>}
          </div>
          {action && (
            <button type="button" className="button primary" onClick={() => {
              if (action.tab === "evidence") return reviewCriteria(criteriaFilter);
              setTab("overview");
              requestAnimationFrame(() => {
                const target = document.getElementById("intake-review") ?? document.getElementById("overview-title");
                target?.focus();
              });
            }}>
              {action.label}
            </button>
          )}
        </section>
      )}
      {canCorrect && !!entry.duplicate_candidates?.length && <DuplicateReview key={entry.id} entry={entry} />}
      {physician && canReview && entry.final_decision && !entry.second_review_pending &&
        <EvaluationCandidate key={`${session.account}-${entry.id}-${entry.document_version}`}
          account={session.account} entry={entry} />}
      <div className="tab-row" role="group" aria-label="Case panels" aria-describedby="panel-keys"
        onKeyDown={event => {
          if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey || event.nativeEvent.isComposing) return;
          const buttons = Array.from(event.currentTarget.querySelectorAll("button"));
          const index = buttons.indexOf(event.target as HTMLButtonElement);
          if (index < 0) return;
          let next: number;
          switch (event.key) {
            case "ArrowLeft": next = (index + buttons.length - 1) % buttons.length; break;
            case "ArrowRight": next = (index + 1) % buttons.length; break;
            case "Home": next = 0; break;
            case "End": next = buttons.length - 1; break;
            default: return;
          }
          event.preventDefault();
          buttons[next].focus();
        }}>
        <span className="sr-only" id="panel-keys">Use left and right arrows to move between panels. Press Enter or Space to open.</span>
        {tabs.filter(({ id }) => (id !== "evidence" || canReview) && (id !== "notes" || canUseNotes)).map(({ id, label }) => (
          <button key={id} type="button" aria-pressed={tab === id} onClick={event => {
            event.currentTarget.scrollIntoView({ inline: "nearest", block: "nearest" });
            if (id !== "evidence") setPolicySelection(null);
            setTab(id);
          }}>{label}</button>
        ))}
      </div>
      <Group className="review-panels" orientation="horizontal">
        <Panel id="case-record" defaultSize={hasAside ? "60%" : "100%"} minSize="40%" className="detail-main">
          {tab === "overview" && overview}
          {canUseNotes && <ReviewerNotes key={`${session.account}-${entry.id}`} caseId={entry.id} active={tab === "notes"} />}
          {tab === "evidence" && canReview && (
            <section className="panel detail-panel">
              <div className="section-heading">
                <div>
                  <h2 id="criteria-title" tabIndex={-1}>Policy criteria</h2>
                  {policy && openPolicy ? (
                    <>
                      <p className="muted">{policy.title} · {policy.id} · Version {policy.version}</p>
                      <button type="button" className="citation-link" onClick={event => openPolicy(1, event.currentTarget)}>
                        <Icon name="document" width={15} height={15} /> {entry.policy_change ? "View analyzed policy" : "View policy"}
                      </button>
                    </>
                  ) : entry.policy_id && <p className="muted">{entry.policy_id}{entry.policy_version ? ` · Version ${entry.policy_version}` : ""}</p>}
                </div>
                {!showRecommendation && <Badge value={null} fallback={entry.analysis_status === "failed"
                  ? "Analysis failed" : entry.analysis_status === "completed" ? "No recommendation" : "Analysis pending"} />}
              </div>
              <Criteria groups={groups} filter={criteriaFilter} setFilter={setCriteriaFilter}
                openCitation={openCitation} openPolicy={openPolicy} />
            </section>
          )}
          {tab === "documents" && (
            <section className="panel detail-panel">
              <div className="section-heading"><h2>Case documents</h2></div>
              <DocumentList documents={entry.documents ?? []} caseId={entry.id} review={canReview}
                original={session.capabilities.includes("unmask")} />
              {canUpload && <DocumentUpload caseId={entry.id} onComplete={() => void query.refetch()} />}
              {entry.status === "pended_info" && <p className="notice">Open Overview to view the outstanding information request.</p>}
            </section>
          )}
          {tab === "history" && <RequestHistory entry={entry} />}
          {tab === "history" && (canReview || !entry.information_requests?.some(item => item.sent_at)) && (
            <section className="panel detail-panel">
              <div className="section-heading"><h2>Case history</h2></div>
              <History history={entry.history ?? []} />
            </section>
          )}
        </Panel>
        {hasAside && <Separator className="review-divider" aria-label="Resize case panels" />}
        {hasAside && (
          <Panel id="case-review" minSize="34%" className="detail-aside">
            {showDecision && (
              <section className="panel detail-panel human-review" aria-labelledby="review-result">
                <h2 id="review-result">Human review</h2>
                {entry.second_review_pending ? <p>{entry.already_signed
                  ? "You signed this decision. Waiting for another physician."
                  : "Awaiting second review"}</p>
                  : entry.final_decision ? <p>Final decision <Badge value={entry.final_decision} /></p>
                  : <p>No final decision recorded</p>}
              </section>
            )}
            {showRecommendation && (
              <aside className="panel detail-panel recommendation">
                <div className="section-heading">
                  <h2>{modelAssisted ? "AI recommendation" : "Manual review required"}</h2>
                  {entry.policy_change ? <span className="badge badge-attention">Verify policy</span>
                    : modelAssisted && <Badge value={entry.ai_recommendation} />}
                </div>
                {entry.policy_change && <p>Previous policy{entry.policy_version && ` · Version ${entry.policy_version}`}{modelAssisted && ` · ${label(entry.ai_recommendation)}`}</p>}
                {(!entry.analysis_status || entry.analysis_status === "completed") && (
                  <>
                    <RecommendationDetails groups={groups} openCitation={openCitation} onReview={() => reviewCriteria("attention")} />
                    {groups.all.length > 0 && (
                      <button type="button" className="citation-link" onClick={() => reviewCriteria("all")}>
                        Review all criteria ({groups.all.length})
                      </button>
                    )}
                  </>
                )}
                <details className="workflow-help">
                  <summary>{modelAssisted ? "How to verify this recommendation" : "How to review this case"}</summary>
                  <p>A reviewer records the final decision.</p>
                  <p>Open Policy &amp; evidence. Compare the policy wording with the submitted record using the page links where available.</p>
                  <p>Needs attention groups criteria marked Not met or Unclear. Review all criteria to see the complete assessment before deciding.</p>
                </details>
              </aside>
            )}
            {selectedPolicy && (
              <CasePolicyPreview key={selectedPolicy.path} selection={selectedPolicy}
                close={() => setPolicySelection(null)} refresh={() => {
                  setPolicySelection(null);
                  void query.refetch();
                }} />
            )}
            {showEvidence && (
              <section className="panel detail-panel source-preview" aria-label="Evidence preview">
                <div className="section-heading">
                  <h2 id="evidence-title" tabIndex={-1}>Evidence · page {citation.page}</h2>
                  <a href={documentPath(entry.id, citation.document_id, citation.page)} target="_blank" rel="noreferrer">Open masked PDF <span aria-hidden="true">↗</span></a>
                </div>
                <iframe
                  key={`${citation.document_id}:${citation.page}`}
                  src={documentPath(entry.id, citation.document_id, citation.page)}
                  title={`Evidence page ${citation.page}`}
                  referrerPolicy="no-referrer"
                />
              </section>
            )}
            {canDecide && <DecisionForm ref={decision} refreshFailed={refreshFailed} key={`${session.account}-${entry.id}-${entry.second_review_pending}`}
              entry={entry} nurse={nurse} onComplete={() => void query.refetch()} />}
          </Panel>
        )}
      </Group>
      {canAsk && chatTarget && createPortal(
        <Copilot key={`${session.account}-${entry.id}-${entry.document_version}`} entry={entry}
          refresh={() => void query.refetch()}
          showPatientHistory={isReviewer(session) && !!entry.patient_context}
          openCitation={value => { setChatOpen(false); openCitation(value); }} />, chatTarget)}
    </>
  );
}
