import type { ReviewCase, Session } from "@/types/workbench";

type ReviewAction = { label: string; tab: "overview" | "evidence" };

// The queue only has summary fields. A link opens a review panel, never a decision.
export function reviewAction(entry: ReviewCase, session: Session): ReviewAction | null {
  if (entry.final_decision || entry.already_signed) return null;
  const canReview = session.capabilities.includes("review_documents");
  switch (entry.status) {
    case "needs_review":
      if (session.role === "intake") return { label: "Review fields", tab: "overview" };
      if (entry.review_panel === "overview" || entry.analysis_status === "failed" ||
          entry.missing_fields?.length || entry.information_requests?.some(request => !request.sent_at)) {
        return canReview ? { label: "Review case details", tab: "overview" } : null;
      }
      return canReview ? { label: "Review criteria", tab: "evidence" } : null;
    case "ready":
    case "in_review":
      return canReview ? { label: "Review criteria", tab: "evidence" } : null;
    case "awaiting_second_review":
    case "pending_second_review":
      return canReview && session.capabilities.includes("decide")
        ? { label: "Review for second sign-off", tab: "evidence" }
        : null;
    default:
      return null;
  }
}
