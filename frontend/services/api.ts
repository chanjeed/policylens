export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

const errors: Record<string, string> = {
  duplicate_candidate_changed: "The possible match changed. Review the latest case before deciding.",
  case_merged: "This request has been merged. Open the combined case to continue.",
  analysis_retry_unavailable: "Analysis or case status changed. Check the latest case before retrying.",
  invalid_fhir_bundle: "Check the Bundle identifiers, coverage, dates and coded fields.",
  invalid_fhir_claim: "Include one active Claim with use set to preauthorization.",
  invalid_fhir_reference: "Check the Bundle references, patient, provider and coverage links.",
  invalid_fhir_priority: "Use the processpriority code normal or stat.",
  fhir_single_service_required: "Include exactly one service with no sub-items. Use a single service date.",
  fhir_inline_pdf_required: "Embed each PDF as base64 data. PolicyLens cannot retrieve linked files.",
  provider_scope_required: "Use a request for your signed-in provider.",
  submission_key_reused: "This submission ID was already used for different data. Check the original request.",
  request_identity_conflict: "The member, plan or service differs from the existing case. Check the request ID.",
  account_unavailable: "This demo account is unavailable.",
  provider_inbox_unavailable: "No provider inbox is linked to this case. Check the submitting provider.",
  stale_request: "This request changed. Refresh the case to review the latest version.",
  case_changed: "The case changed. Refresh the case before asking Copilot again.",
  stale_suggestions: "The suggested records changed. Refresh the case and select the records again.",
  draft_too_long: "Select fewer records to keep the message within 2,000 characters.",
  review_required: "Complete the required review and confirm before proceeding.",
  request_not_allowed: "This case cannot accept a new request. Refresh to check its status.",
  invalid_response_deadline: "Choose a future response time at or before the decision deadline.",
  information_response_pending: "This case is waiting for a provider response. Open Overview to see the request.",
  response_pdf_required: "Attach a new supporting PDF to answer this request.",
  empty_response: "Write a response or attach a new supporting PDF.",
  duplicate_response_pdf: "That PDF is already on this case. Choose a new supporting document.",
  authentication_required: "Sign in again to continue.",
  case_already_decided: "This case already has a final decision.",
  case_not_found: "This case is unavailable for the current account.",
  database_unavailable: "The workbench could not reach the database. Try again.",
  decision_reason_required: "Enter a reason for this decision.",
  distinct_second_reviewer_required: "A different physician must complete the second review.",
  intake_editor_cannot_sign: "A reviewer who edited intake cannot sign this case.",
  second_review_outcome_conflict: "The second reviewer must confirm the first outcome.",
  stale_document_version: "The supporting documents changed. Review the latest version before signing again.",
  stale_revision: "This version changed. Reload and review it before continuing.",
  policy_in_use: "A case analysis uses this version. It must be kept for review.",
  policy_identity_changed: "A new version must keep the original source, plan ID and policy ID.",
  policy_not_found: "This version is no longer available. Return to the policy library.",
  duplicate_version: "This plan already has that policy version. Enter a different version.",
  duplicate_effective_date: "Another published version uses this effective date. Choose a different date or retire that version.",
  invalid_policy: "Check the policy fields, unique criterion IDs, and page numbers against the PDF.",
  invalid_pdf: "Choose a readable, unencrypted PDF up to 40 MB and 200 pages.",
  invalid_policy_state: "This action is unavailable for the current policy status. Reload and try again.",
  search_unavailable: "Search is unavailable. Check the local model and try again.",
};

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (typeof init.body === "string" && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(path, {
    ...init, headers, cache: "no-store", credentials: "same-origin",
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail = body && typeof body === "object" && "detail" in body ? body.detail : null;
    const fallback = response.status === 422
      ? "Check the required fields and file format."
      : `The request could not be completed (${response.status}).`;
    const message = typeof detail === "string" ? errors[detail] : undefined;
    throw new ApiError(response.status, message || fallback);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function post<T>(path: string, data: unknown) {
  return api<T>(path, {
    method: "POST",
    body: data instanceof FormData ? data : JSON.stringify(data),
  });
}

export function casePath(id: string) {
  return `/api/cases/${encodeURIComponent(id)}`;
}

export function documentPath(caseId: string, documentId: string, page?: number) {
  return `${casePath(caseId)}/documents/${encodeURIComponent(documentId)}${page ? `#page=${page}` : ""}`;
}
