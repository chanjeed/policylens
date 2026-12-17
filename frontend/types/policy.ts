export const policySources = { public: "Public", cms: "CMS", synthetic: "Synthetic" };
export const policyStatuses = ["pending", "extracting", "draft", "published", "retired", "failed"] as const;

export interface PolicyCriterion {
  category?: "Coverage" | "Limitation" | "Documentation" | "Context" | "Unclassified";
  id: string;
  text: string;
  page: number;
  required_documents: string[];
  supporting_pages: number[];
  any_of: string[];
}

export interface PolicyDefinition {
  review_summary?: {
    pages_scanned: number;
    candidate_count: number;
    unclassified_count: number;
    batch_count: number;
    skipped_batches: number;
  };
  source: keyof typeof policySources;
  policy_id: string;
  title: string;
  version: string;
  plan_id: string;
  service_type: string;
  service_codes: string[];
  effective_date: string;
  scope: string;
  limitations: string;
  criteria: PolicyCriterion[];
}

export interface PolicySummary {
  base_edition_id?: string;
  id: string;
  filename: string;
  status: typeof policyStatuses[number];
  revision: number;
  created_at: string;
  error_code: string | null;
  extraction_started_at?: string | null;
  extraction_stage?: "reading" | "analyzing" | "retrying" | null;
  extraction_stage_started_at?: string | null;
  extraction_timeout_seconds?: number | null;
  extraction_batch?: number | null;
  extraction_batch_count?: number | null;
  estimated_duration_seconds?: number | null;
  definition: PolicyDefinition;
}

export interface PolicyRecord extends PolicySummary {
  pages: string[];
  index_status: "inactive" | "queued" | "building" | "retrying" | "ready";
  history: { action: string; actor: string; at: string }[];
}

export function processing({ status }: PolicySummary) {
  return status === "pending" || status === "extracting";
}
