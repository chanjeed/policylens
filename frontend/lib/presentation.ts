import type { ReviewCase } from "@/types/workbench";

export const caseId = (entry: ReviewCase) => entry.case_number || entry.external_id || entry.id;
export const caseReference = (entry: ReviewCase) => {
  const id = caseId(entry);
  return id.length > 18 ? `#${id.slice(-8).toUpperCase()}` : id;
};

// Titles from dataset/synthetic_policies/policy_manifest.json.
const demoServices = new Map([
  ["SYN-SVC-001", "Lumbar MRI"],
  ["SYN-SVC-002", "Cataract Extraction"],
  ["SYN-SVC-003", "Total Knee Arthroplasty"],
  ["SYN-SVC-004", "Epidural Steroid Injection"],
  ["SYN-SVC-005", "Botulinum Toxin Injection"],
  ["SYN-SVC-006", "Positive Airway Pressure Device"],
  ["SYN-SVC-007", "Home Oxygen Equipment"],
  ["SYN-SVC-008", "Wheelchair Seating"],
  ["SYN-SVC-009", "Wound Care"],
  ["SYN-SVC-010", "Outpatient Physical Therapy"],
  ["SYN-SVC-011", "Shoulder MRI"],
  ["SYN-SVC-012", "Spinal Fusion"],
  ["SYN-SVC-013", "Knee Brace"],
  ["SYN-SVC-014", "Home Sleep Apnea Test"],
  ["SYN-SVC-015", "Continuous Glucose Monitor"],
  ["SYN-SVC-016", "Outpatient Occupational Therapy"],
  ["SYN-SVC-017", "Outpatient Speech Therapy"],
  ["SYN-SVC-018", "Home Nebulizer"],
  ["SYN-SVC-019", "Compression Garment"],
  ["SYN-SVC-020", "Low Vision Rehabilitation"],
]);

export function caseService(entry: ReviewCase) {
  return entry.service_name?.trim() || demoServices.get(entry.service_code ?? "") || serviceLabel(entry);
}

export const closedStatuses: ReadonlySet<string> = new Set([
  "approved", "denied", "partial", "partially_approved", "withdrawn",
]);

export function serviceLabel(entry: { service_name?: string | null; service_code?: string | null; status: string }) {
  if (entry.service_name || entry.service_code) return entry.service_name || entry.service_code;
  if (closedStatuses.has(entry.status)) return "Service not recorded";
  return entry.status === "received" || entry.status === "analyzing" || entry.status === "queued"
    ? "Pending service extraction"
    : "Service identification required";
}

const labels: Record<string, string> = {
  analysis: "AI Analysis",
  clinical_analysis: "AI Analysis",
  reviewer_note_add: "Reviewer note added",
  received: "Received",
  analyzing: "Analyzing",
  queued: "Queued",
  pended_info: "Awaiting information",
  needs_review: "Manual review required",
  ready: "AI recommends approval",
  in_review: "In review",
  pending_second_review: "Second review",
  awaiting_second_review: "Second review",
  approved: "Approved",
  denied: "Denied",
  partial: "Partially approved",
  partially_approved: "Partially approved",
  withdrawn: "Withdrawn",
  satisfied: "Met",
  met: "Met",
  not_met: "Not met",
  unclear: "Unclear",
  expedited: "Expedited",
  urgent: "Expedited",
  standard: "Standard",
  approve: "Recommend approval",
  approve_recommended: "Recommend approval",
  approval_recommended: "Recommend approval",
  pend_for_review: "Refer for review",
  pend: "Refer for review",
};

export function label(value: string | null | undefined, empty = "Pending") {
  if (!value) return empty;
  const normalized = value.toLowerCase();
  return labels[normalized] || normalized.replaceAll("_", " ").replace(/^./, (char) => char.toUpperCase());
}

export function tone(value: string | null | undefined) {
  if (value === "published") return "ok";
  if (value === "possible_expedited" || value === "not_detected") return "attention";
  if (value === "draft" || value === "extracting" || value === "pending") return "attention";
  if (value === "failed") return "critical";
  if (["approved", "met", "satisfied"].includes(value ?? "")) return "ok";
  if (["ready", "approve", "approval_recommended", "approve_recommended"].includes(value ?? "")) return "recommendation";
  if (["received", "analyzing", "queued", "in_review"].includes(value ?? "")) return "progress";
  if (["partial", "partially_approved"].includes(value ?? "")) return "attention";
  if (["denied", "not_met", "expedited", "urgent"].includes(value ?? "")) return "critical";
  if (["pended_info", "unclear", "needs_review", "pending_second_review", "awaiting_second_review", "pend_for_review", "pend"].includes(value ?? "")) return "attention";
  return "neutral";
}

export function deadline(value: string | null | undefined) {
  return value ? Date.parse(value) : Number.POSITIVE_INFINITY;
}

export function deadlineDisplay(value: string | null | undefined, now: number) {
  const delta = deadline(value) - now;
  if (!Number.isFinite(delta)) return { text: "Deadline unavailable", className: "deadline-soon" };
  const overdue = delta <= 0;
  const minutes = overdue ? Math.floor(-delta / 60_000) : Math.ceil(delta / 60_000);
  const hours = Math.floor(minutes / 60);
  const days = hours >= 48 ? Math.floor(hours / 24) : 0;
  const remainingHours = hours - days * 24;
  const duration = [
    days && `${days}d`,
    remainingHours && `${remainingHours}h`,
    minutes % 60 && `${minutes % 60} min`,
  ].filter(Boolean).join(" ");
  if (overdue) return { text: duration ? `Overdue by ${duration}` : "Overdue", className: "deadline-risk" };
  return { text: `Due in ${duration}`, className: delta <= 86_400_000 ? "deadline-soon" : "" };
}

export function timestamp(value: string | null | undefined, includeSeconds = false) {
  if (!value || !Number.isFinite(Date.parse(value))) return "—";
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium", timeStyle: includeSeconds ? "medium" : "short", timeZone: "UTC",
  }).format(new Date(value)) + " UTC";
}

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : "The action could not be completed.";
}
