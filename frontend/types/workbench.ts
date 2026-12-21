export type DemoAccount = { id: string; label: string };

export const feedbackCategories = {
  missing_evidence: "Missing clinical evidence",
  policy_interpretation: "Policy interpretation",
  criterion_assessment: "Criterion assessment",
  additional_documentation: "Additional documentation",
  clinical_judgment: "Clinical judgment",
  other: "Other",
} as const;

type Capability = "intake" | "upload" | "review_documents" | "view_case_ids" | "decide" | "approve_clear" | "copilot" | "unmask" | "manage_policies" | "retry_analysis";

export interface Session {
  account: string;
  role: "intake" | "nurse" | "physician" | "provider" | "systemadmin";
  capabilities: Capability[];
}

export interface Citation {
  document_id: string;
  page: number;
  text?: string;
}

export interface Criterion {
  criterion_id: string;
  status: string;
  citation?: Citation | null;
  policy_page?: number | null;
  supporting_policy_pages?: number[];
  description?: string;
  reason?: string;
  required_documents?: string[];
}

export interface CaseDocument {
  id: string;
  fax_preview?: boolean;
  name?: string;
  filename?: string;
  page_count?: number | null;
}

export interface CaseEvent {
  event: string;
  first_decision?: string;
  at: string;
  reason?: string | null;
  actor?: string | null;
  outcome?: string | null;
}

export interface RequestSuggestion {
  suggestion_id?: string;
  source?: "administrative" | "policy" | "analysis" | "demo";
  kind: "administrative" | "clinical" | "internal";
  label: string;
  message: string;
  requires_pdf: boolean;
  policy_id: string | null;
  policy_page: number | null;
  criterion_id: string | null;
}

export interface InformationRequest {
  id: string;
  revision: number;
  document_version: number;
  message: string;
  requires_pdf: boolean;
  due_at: string;
  sent_at: string | null;
  sent_by?: string;
  answered_at: string | null;
  response?: string | null;
  pdf_received: boolean;
  document_id?: string | null;
}

export interface ReviewCase {
  id: string;
  estimated_cost?: number | null;
  second_review?: { threshold: number; reason: "high_cost" | "first_signature" };
  case_number?: string;
  assigned_to?: string | null;
  external_id?: string | null;
  duplicate_candidates?: string[];
  duplicate_case_numbers?: Record<string, string>;
  status: string;
  urgency?: string | null;
  urgency_review?: "possible_expedited" | "needs_review" | "pending" | "not_detected";
  due_at?: string | null;
  received_at: string;
  patient_context?: {
    age: number | null;
    gender: string;
    total: number;
    decisions: {
      decision_date: string;
      service_name: string;
      decision: string;
      reason: string;
    }[];
  } | null;
  service_code?: string | null;
  service_name?: string | null;
  policy_id?: string | null;
  policy_version?: string | number | null;
  policy_change?: {
    can_reanalyze: boolean;
    reason: string;
    previous_status: string | null;
    current: { record_id: string; id: string; version: string; title: string; effective_date: string } | null;
  };
  applied_policy?: {
    title: string;
    id: string;
    version: string;
    record_id: string;
  } | null;
  document_version: number;
  reason?: string | null;
  analysis_status?: "queued" | "running" | "failed" | "completed";
  can_retry_analysis?: boolean;
  ai_recommendation?: string | null;
  recommendation_source?: "scripted" | "model" | "no_model" | "unknown" | null;
  local_fallback?: boolean;
  clinical_summary?: Citation[];
  final_decision?: string | null;
  nurse_approval_blocker?: string | null;
  second_review_pending?: boolean;
  first_outcome?: "approved" | "denied" | "partial";
  already_signed?: boolean;
  review_panel?: "overview" | "evidence";
  approval_reason_optional?: boolean;
  missing_fields?: string[];
  intake_review_fields?: string[];
  policy_diagnostic?: {
    code: string;
    message: string;
    next_step: string;
    plan_id: string | null;
    service_code: string | null;
    received_date: string | null;
  };
  information_request_fields?: string[];
  information_request_suggestions?: RequestSuggestion[];
  clinical_draft_pending?: boolean;
  information_requests?: InformationRequest[];
  response_due_at?: string;
  fields?: Record<string, unknown>;
  documents?: CaseDocument[];
  criteria?: Criterion[];
  history?: CaseEvent[];
}

export interface CopilotAnswer {
  mode: "agent" | "fallback";
  provider?: "openai" | "ollama" | null;
  fallback_reason?: string | null;
  answer: string;
  citations?: Citation[];
}

export interface WorkspaceAnswer extends Pick<CopilotAnswer, "provider" | "answer" | "fallback_reason"> {
  mode: CopilotAnswer["mode"] | "page" | "clarify";
  context: string;
  links: { id: string; label: string }[];
  more?: boolean;
}
