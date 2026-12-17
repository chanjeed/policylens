import type { SortingState } from "@tanstack/react-table";
import type { ReviewCase } from "@/types/workbench";
import { api } from "./api";

export interface QueueFilters {
  assignment: string;
  search: string;
  urgency: string;
  status: string;
  metric: string;
  inbox: boolean;
  actionable: boolean;
  sorting: SortingState;
  pageSize: number;
}

interface QueuePage {
  cases: ReviewCase[];
  total: number;
  unfiltered_total: number;
  page: number;
  page_size: number;
  previous_id: string | null;
  next_id: string | null;
  statuses: string[];
  metrics: Record<string, number>;
}

export interface QueueView extends QueueFilters {
  page: number;
  scrollY: number;
  order: string[];
  previousId: string | null;
  nextId: string | null;
  total: number;
}

export function queueView(filters: QueueFilters, data: QueuePage, scrollY: number): QueueView {
  return {
    ...filters, scrollY, order: data.cases.map(item => item.id),
    page: data.page, previousId: data.previous_id, nextId: data.next_id, total: data.total,
  };
}

export function queueQuery(account: string, filters: QueueFilters, page: number) {
  const { inbox, assignment, search, urgency, status, actionable, sorting, metric, pageSize } = filters;
  const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  if (inbox) params.set("inbox", "true");
  if (assignment !== "all") params.set("assignment", assignment);
  if (urgency !== "all") params.set("urgency", urgency);
  if (status !== "all") params.set("status", status);
  if (actionable) params.set("actionable", "true");
  if (metric) params.set("metric", metric);
  if (sorting[0]) {
    params.set("sort", sorting[0].id);
    params.set("direction", sorting[0].desc ? "desc" : "asc");
  }
  const path = `/api/cases?${params}`;
  return {
    queryKey: ["cases", account, path, search],
    queryFn: ({ signal }: { signal: AbortSignal }) => api<QueuePage>(path, {
      signal, headers: search ? { "X-Queue-Search": encodeURIComponent(search) } : {},
    }),
  };
}
