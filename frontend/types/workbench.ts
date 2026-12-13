export const accounts = [
  { id: "intake", label: "Intake coordinator" },
  { id: "nurse", label: "Nurse reviewer" },
  { id: "physician", label: "Physician reviewer" },
  { id: "second-physician", label: "Second physician" },
  { id: "provider", label: "Provider" },
  { id: "other-provider", label: "Second provider" },
  { id: "systemadmin", label: "System Admin" },
] as const;

export type Account = typeof accounts[number]["id"];
export type Capability = "intake" | "upload" | "review_documents" | "decide" | "copilot" | "unmask" | "manage_policies";

export interface Session {
  account: Account;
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
  description?: string;
  reason?: string;
  required_documents?: string[];
}

export interface CaseDocument {
  id: string;
  name?: string;
  filename?: string;
  page_count?: number | null;
}

export interface CaseEvent {
  event: string;
  at: string;
  reason?: string | null;
  actor?: string | null;
  outcome?: string | null;
}

export interface ReviewCase {
  id: string;
  external_id?: string | null;
  status: string;
  urgency?: string | null;
  due_at?: string | null;
  received_at: string;
  service_code?: string | null;
  service_name?: string | null;
  policy_id?: string | null;
  policy_version?: string | number | null;
  document_version: number;
  reason?: string | null;
  ai_recommendation?: string | null;
  final_decision?: string | null;
  second_review_pending?: boolean;
  missing_fields?: string[];
  fields?: Record<string, unknown>;
  documents?: CaseDocument[];
  criteria?: Criterion[];
  history?: CaseEvent[];
}

export interface CopilotAnswer {
  answer: string;
  citations?: Citation[];
}
