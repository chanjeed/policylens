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
  if (value === "draft" || value === "extracting" || value === "pending") return "attention";
  if (value === "failed") return "critical";
  if (["approved", "met", "satisfied", "approve", "approval_recommended", "approve_recommended"].includes(value ?? "")) return "ok";
  if (["denied", "not_met", "expedited", "urgent"].includes(value ?? "")) return "critical";
  if (["pended_info", "unclear", "needs_review", "pending_second_review", "awaiting_second_review", "pend_for_review", "pend"].includes(value ?? "")) return "attention";
  return "neutral";
}

export function deadline(value: string | null | undefined) {
  return value ? Date.parse(value) : Number.POSITIVE_INFINITY;
}

export function remaining(value: string | null | undefined, now: number) {
  if (!value) return "Unassigned";
  const delta = deadline(value) - now;
  if (!Number.isFinite(delta)) return "Unassigned";
  if (delta <= 0) return "Overdue";
  const minutes = Math.ceil(delta / 60_000);
  if (minutes < 60) return `${minutes}m left`;
  const hours = Math.floor(minutes / 60);
  return hours < 24 ? `${hours}h ${minutes % 60}m left` : `${Math.floor(hours / 24)}d ${hours % 24}h left`;
}

export function timestamp(value: string | null | undefined) {
  if (!value || !Number.isFinite(Date.parse(value))) return "—";
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium", timeStyle: "short", timeZone: "UTC",
  }).format(new Date(value)) + " UTC";
}

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : "The action could not be completed.";
}
