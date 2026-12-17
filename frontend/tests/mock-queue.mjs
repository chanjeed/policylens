import assert from "node:assert/strict";

// Model only the filters and records exercised by the browser fixtures.
export function queuePage(request, entries) {
  const params = new URL(request.url()).searchParams;
  const size = Number(params.get("page_size"));
  const requested = Number(params.get("page"));
  assert([10, 25, 50].includes(size));
  assert(Number.isInteger(requested) && requested >= 1);
  assert(!params.has("search"));
  const search = decodeURIComponent(request.headers()["x-queue-search"] ?? "").toLowerCase();
  const now = Date.now();
  const open = row => row.status !== "approved";
  const predicates = {
    open,
    expedited: row => open(row) && row.urgency === "expedited",
    overdue: row => open(row) && Date.parse(row.due_at) <= now,
    upcoming: row => open(row) && Date.parse(row.due_at) > now && Date.parse(row.due_at) <= now + 86400000,
    needs_review: row => row.status === "needs_review",
  };
  const metric = params.get("metric");
  const urgency = params.get("urgency");
  const rows = entries.filter(row =>
    (!metric || predicates[metric](row)) &&
    (!params.has("status") || params.get("status") === row.status) &&
    (!urgency || urgency === (row.urgency_review ? "unverified" : row.urgency)) &&
    (params.get("actionable") !== "true" || row.status === "needs_review") &&
    [row.id, row.external_id, row.case_number].some(value => value?.toLowerCase().includes(search))
  );
  if (params.get("sort") === "deadline") {
    rows.sort((a, b) => Date.parse(a.due_at) - Date.parse(b.due_at));
    if (params.get("direction") === "desc") rows.reverse();
  }
  const page = Math.min(requested, Math.max(1, Math.ceil(rows.length / size)));
  const offset = (page - 1) * size;
  return {
    cases: rows.slice(offset, offset + size),
    page, page_size: size, total: rows.length, unfiltered_total: entries.length,
    statuses: [...new Set(entries.map(row => row.status))],
    metrics: Object.fromEntries(Object.entries(predicates).map(([key, test]) => [key, entries.filter(test).length])),
    previous_id: rows[offset - 1]?.id ?? null,
    next_id: rows[offset + size]?.id ?? null,
  };
}
