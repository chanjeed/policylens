"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { flexRender, getCoreRowModel, useReactTable, type ColumnDef, type OnChangeFn, type SortingState } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown, ClipboardCheck, Clock3, Copy, Inbox, Zap } from "lucide-react";
import { toast } from "sonner";
import { keepPreviousData, skipToken, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContext, useEffect, useRef, useState } from "react";
import Pagination from "@/components/molecules/pagination";
import { queueQuery, queueView, type QueueView, type QueueFilters } from "@/services/queue";
import Badge from "@/components/atoms/badge";
import Icon from "@/components/atoms/icon";
import { closedStatuses, deadline, deadlineDisplay, errorText, label, caseId, caseReference, caseService, timestamp } from "@/lib/presentation";
import { useDeadlineClock } from "@/hooks/use-deadline-clock";
import { reviewAction } from "@/lib/review-action";
import { assigneeLabel } from "@/lib/assignment";
import { api, casePath as caseApiPath } from "@/services/api";
import type { ReviewCase } from "@/types/workbench";
import Intake from "./intake";
import { LeaveContext, useWorkbenchSession } from "./workbench";
import "./queue.css";

const isOpen = ({ status }: ReviewCase) => !closedStatuses.has(status);
const casePath = (id: string) => `/cases/${encodeURIComponent(id)}`;

async function copyId(id: string) {
  try {
    await navigator.clipboard.writeText(id);
    toast.success("Case ID copied");
  } catch {
    toast.error("Clipboard unavailable. Open the case to copy its full ID.");
  }
}

const metrics = [
  { id: "open", name: "Open requests", icon: Inbox },
  { id: "expedited", name: "Expedited", icon: Zap },
  { id: "overdue", name: "Overdue", icon: Clock3 },
  { id: "upcoming", name: "Due within 24h", icon: Clock3 },
  { id: "needs_review", name: label("needs_review"), icon: ClipboardCheck },
];

const sortLabels = {
  case: "Case", service: "Service", urgency: "Urgency", deadline: "Decision deadline",
  status: "Status", assignment: "Assigned to",
};

function CaseTable({ cases, now, sorting, setSorting, remember }: {
  cases: ReviewCase[];
  now: number;
  sorting: SortingState;
  setSorting: OnChangeFn<SortingState>;
  remember: () => void;
}) {
  const router = useRouter();
  const guard = useContext(LeaveContext);
  const session = useWorkbenchSession();
  const columns: ColumnDef<ReviewCase>[] = [
    {
      id: "case", header: sortLabels.case, accessorFn: caseReference,
      cell: ({ row }) => {
        const id = caseId(row.original);
        return (
          <div className="queue-id">
            <Link className="case-link" href={casePath(row.original.id)} title={id}>
              {caseReference(row.original)}
            </Link>
            <button type="button" aria-label={`Copy case ID ${id}`} title="Copy full case ID" onClick={() => void copyId(id)}>
              <Copy size={14} aria-hidden />
            </button>
          </div>
        );
      },
    },
    { id: "service", header: sortLabels.service, accessorFn: caseService,
      cell: ({ row }) => <span title={row.original.service_code ?? undefined}>{caseService(row.original)}</span>,
    },
    {
      id: "urgency", header: sortLabels.urgency, accessorFn: item => item.urgency_review ?? item.urgency,
      cell: ({ row }) => <Badge value={row.original.urgency_review ?? row.original.urgency} fallback="Pending" />,
    },
    {
      id: "deadline", header: sortLabels.deadline, accessorFn: (entry) => deadline(entry.due_at),
      sortDescFirst: false,
      cell: ({ row }) => {
        const entry = row.original;
        if (entry.status === "withdrawn") return "—";
        const due = deadlineDisplay(entry.due_at, now);
        return (
          <>
            <strong className={isOpen(entry) ? due.className : ""}>
              {isOpen(entry) ? due.text : "Completed"}
            </strong>
            {entry.due_at && <small><time dateTime={entry.due_at}>{timestamp(entry.due_at)}</time></small>}
          </>
        );
      },
    },
    {
      accessorKey: "status", header: sortLabels.status,
      cell: ({ row }) => <Badge value={row.original.status} />,
    },
    {
      id: "action", header: "Next action", enableSorting: false,
      cell: ({ row: { original: item } }) => {
        const action = reviewAction(item, session);
        const path = casePath(item.id);
        return (
          <>
            <Link className="case-link" aria-description={`Case ${caseId(item)}`}
              href={action ? `${path}?panel=${action.tab}` : path}>
              {action?.label ?? "View"}
            </Link>
            {item.reason && <small>{item.reason}</small>}
            {isOpen(item) && item.response_due_at && <small className={deadlineDisplay(item.response_due_at, now).className}>
              Response due · {timestamp(item.response_due_at)}
            </small>}
          </>
        );
      },
    },
  ];
  if (session.role !== "provider") {
    columns.splice(-1, 0, {
      id: "assignment", header: sortLabels.assignment, accessorFn: entry => assigneeLabel(session.accounts, entry.assigned_to),
      cell: ({ row }) => assigneeLabel(session.accounts, row.original.assigned_to),
    });
  }
  const table = useReactTable({
    state: { sorting }, onSortingChange: setSorting,
    columns, data: cases, getRowId: (entry) => entry.id, enableMultiSort: false,
    getCoreRowModel: getCoreRowModel(), manualSorting: true,
  });
  return (
    <div className="table-overflow">
      <table className="case-table">
        <caption className="sr-only">Prior authorization review queue</caption>
        <thead><tr>
          {table.getFlatHeaders().map(({ column }) => {
            const sort = column.getIsSorted();
            const SortIcon = sort === "asc" ? ArrowUp : sort === "desc" ? ArrowDown : ArrowUpDown;
            const title = column.columnDef.header as string;
            return (
              <th key={column.id} scope="col" aria-sort={sort ? (sort === "asc" ? "ascending" : "descending") : undefined}>
                {column.getCanSort() ? (
                  <button type="button" onClick={column.getToggleSortingHandler()}>
                    {title} <SortIcon aria-hidden size={13} />
                  </button>
                ) : title}
              </th>
            );
          })}
        </tr></thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id} onClick={(event) => {
              const target = event.target as Element;
              if (target.closest("button") || window.getSelection()?.toString()) return;
              if (!target.closest("a") && guard?.current && !guard.current.canDiscard()) return;
              remember();
              if (!target.closest("a")) router.push(casePath(row.original.id));
            }}>
              {row.getVisibleCells().map((cell) => (
                <td key={cell.id} data-field={cell.column.id}>
                  <span className={["deadline", "assignment", "action"].includes(cell.column.id)
                    ? "queue-mobile card-label" : "queue-mobile sr-only"}>{String(cell.column.columnDef.header)}</span>
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Queue({ inbox }: { inbox: boolean }) {
  const session = useWorkbenchSession();
  // Workbench clears this in-memory cache on account changes and sign-out.
  const client = useQueryClient();
  const viewKey = ["queue-view", session.account];
  const { data: previous } = useQuery<QueueView>({ queryKey: viewKey, queryFn: skipToken, gcTime: Infinity });
  const saved = previous?.inbox === inbox ? previous : undefined;
  const [search, setSearch] = useState(saved?.search ?? "");
  const sheet = useRef<HTMLDialogElement>(null);
  const compactKey = ["queue-compact", session.account];
  const { data: compact = true } = useQuery<boolean>({ queryKey: compactKey, queryFn: skipToken, gcTime: Infinity });
  const searchInput = useRef<HTMLInputElement>(null);
  const shortcutKey = ["queue-search-shortcut", session.account];
  const { data: savedShortcut } = useQuery<boolean>({ queryKey: shortcutKey, queryFn: skipToken, gcTime: Infinity });
  const [shortcut, setShortcut] = useState(savedShortcut ?? true);
  const [page, setPage] = useState(saved?.page ?? 1);
  const panel = useRef<HTMLElement>(null);
  const [filters, setFilters] = useState<QueueFilters>({
    inbox, search, sorting: saved?.sorting ?? [], urgency: saved?.urgency ?? "all",
    status: saved?.status ?? "all", metric: saved?.metric ?? "", assignment: saved?.assignment ?? "all",
    actionable: saved?.actionable ?? false, pageSize: saved?.pageSize ?? 10,
  });
  const { sorting, urgency, status, metric, assignment, actionable, pageSize } = filters;
  function update(values: Partial<QueueFilters>) {
    setPage(1);
    setFilters(current => ({ ...current, ...values }));
  }
  useEffect(() => {
    if (search === filters.search) return;
    const timer = window.setTimeout(() => update({ search }), 250);
    return () => window.clearTimeout(timer);
  }, [search, filters.search]);
  const [restoreY, setRestoreY] = useState(saved?.scrollY);
  const inboxName = session.role === "provider" ? "Provider inbox" : "Request drafts";
  const [intakeOpen, setIntakeOpen] = useState(false);
  const intake = useContext(LeaveContext);
  const [receivedCaseId, setReceivedCaseId] = useState<string | null>(null);
  const now = useDeadlineClock();
  const query = useQuery({
    ...queueQuery(session.account, filters, page),
    placeholderData: keepPreviousData,
    refetchInterval: 15_000,
  });
  const changing = query.isPlaceholderData || filters.search !== search;
  const currentPage = query.data?.page ?? page;
  useEffect(() => {
    if (!query.isPlaceholderData && currentPage !== page) setPage(currentPage);
  }, [currentPage, page, query.isPlaceholderData]);

  useEffect(() => {
    if (!shortcut || intakeOpen) return;
    function focusSearch(event: KeyboardEvent) {
      if (event.key !== "/" || event.defaultPrevented || event.isComposing || event.repeat ||
        event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || !searchInput.current) return;
      if (event.target instanceof HTMLElement && (event.target.isContentEditable ||
        event.target.closest("input, textarea, select, dialog, #copilot-drawer, [role=textbox]"))) return;
      event.preventDefault();
      searchInput.current.focus();
      searchInput.current.select();
    }
    document.addEventListener("keydown", focusSearch);
    return () => document.removeEventListener("keydown", focusSearch);
  }, [shortcut, intakeOpen]);

  useEffect(() => {
    if (!query.isSuccess || !restoreY) return;
    const frame = requestAnimationFrame(() => {
      panel.current?.closest(".workbench-scroll")?.scrollTo(0, restoreY);
      setRestoreY(undefined);
    });
    return () => cancelAnimationFrame(frame);
  }, [query.isSuccess, restoreY]);

  const cases = query.data?.cases ?? [];
  // Resolve a receipt that disappeared from the queue after asynchronous OCR.
  const receipt = useQuery({
    queryKey: ["case", session.account, receivedCaseId],
    queryFn: ({ signal }) => api<ReviewCase>(caseApiPath(receivedCaseId!), { signal }),
    enabled: !!receivedCaseId && !inbox && !query.isFetching && !cases.some(item => item.id === receivedCaseId),
  });
  const receivedCase = receipt.data ?? cases.find(entry => entry.id === receivedCaseId);
  const statuses = new Set<string>(query.data?.statuses);
  if (status !== "all") statuses.add(status);
  const caseStatuses = Array.from(statuses).sort();
  const filterCount = [urgency, status, assignment].filter(value => value !== "all").length;
  const filtered = Boolean(metric || search || actionable || filterCount);
  const filterFields = (
    <>
      <label>
        <span className="filter-label">Urgency</span>
        <select value={urgency} onChange={(event) => update({ urgency: event.target.value })}>
          <option value="all">All urgency levels</option><option value="expedited">Expedited</option><option value="standard">Standard</option>
          <option value="unverified">Unverified urgency</option>
        </select>
      </label>
      <label>
        <span className="filter-label">Status</span>
        <select value={status} onChange={(event) => update({ status: event.target.value })}>
          <option value="all">All statuses</option>
          {caseStatuses.map((value) => <option key={value} value={value}>{label(value)}</option>)}
        </select>
      </label>
      {!inbox && session.role !== "provider" && (
        <label>
          <span className="filter-label">Assignment</span>
          <select value={assignment} onChange={event => update({ assignment: event.target.value })}>
            <option value="all">All assignments</option>
            {session.role !== "intake" && <option value="mine">My cases</option>}
            <option value="unassigned">Unassigned</option>
          </select>
        </label>
      )}
    </>
  );
  function clearFilters() {
    setSearch("");
    update({ assignment: "all", metric: "", search: "", urgency: "all", status: "all", actionable: false });
  }

  return (
    <>
      <section className="page-heading queue-heading">
        <div>
          <h1>{inbox ? inboxName : "Review queue"}</h1>
          {inbox && <p>{session.role === "provider"
            ? "Open a case to respond. The earliest response deadline comes first."
            : "Review saved drafts here. To start a new request, open the case overview."}</p>}
        </div>
        {query.isSuccess && (
          <div className="queue-context">
            <details className="workflow-help">
              <summary>Queue help</summary>
              <p>Counts show open requests before search and filters. Select a count to filter the list. Select it again to remove that filter.</p>
              <p>Overdue includes deadlines already reached. Due within 24h covers the next 24 hours.</p>
              <p>Search by PA number, external ID, service name or code. Press <kbd>Esc</kbd> in search to clear only the search text.</p>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={shortcut} onChange={event => {
                  setShortcut(event.target.checked);
                  client.setQueryData(shortcutKey, event.target.checked);
                }} />
                Use <kbd>/</kbd> to focus search when intake is closed
              </label>
            </details>
            {query.dataUpdatedAt > 0 && <span>Last updated <time dateTime={new Date(query.dataUpdatedAt).toISOString()}>
              {timestamp(new Date(query.dataUpdatedAt).toISOString(), true)}
            </time></span>}
          </div>
        )}
        <div className="button-row">
          <button type="button" className="button queue-density" aria-pressed={compact}
            onClick={() => client.setQueryData(compactKey, !compact)}>Compact rows</button>
          <button type="button" className="button queue-refresh" disabled={query.isFetching} onClick={() => void query.refetch()}>
            <Icon name="refresh" /> <span>{query.isFetching ? "Refreshing…" : query.isError ? "Retry queue" : "Refresh"}</span>
          </button>
          {!inbox && session.capabilities.includes("intake") && (
            <button type="button" className="button primary" aria-expanded={intakeOpen} onClick={() => {
              if (!intake?.current || intake.current.canDiscard()) setIntakeOpen(!intakeOpen);
            }}>
              <Icon name="plus" /> {session.role === "provider" ? "New Authorization Request" : "New intake"}
            </button>
          )}
        </div>
      </section>
      {intakeOpen && <Intake ref={intake} intakeCoordinator={session.role === "intake"} close={() => setIntakeOpen(false)} complete={(id) => {
        setIntakeOpen(false);
        setReceivedCaseId(id);
        void query.refetch();
      }} />}
      {receivedCaseId && (
        <p className="notice" role="status">
          Request received{receivedCase?.case_number && ` · ${receivedCase.case_number}`}. <Link href={casePath(receivedCase?.id ?? receivedCaseId)}>View case</Link>
        </p>
      )}
      {query.isError ? (
        <div className="error-panel" role="alert">
          <p>Could not load the queue. {errorText(query.error)}</p>
          {filtered && <button type="button" className="queue-clear" onClick={clearFilters}>Clear filters</button>}
        </div>
      ) : query.isPending ? (
        <p className="panel blank" role="status">Loading requests…</p>
      ) : (
        <>
          <div role="group" className="queue-summary" aria-label="Filter open requests">
            {metrics.map(({ id, name, icon: MetricIcon }) => (
              <button type="button" key={id} aria-pressed={metric === id}
                onClick={() => update({ metric: metric === id ? "" : id })}>
                <span><MetricIcon size={18} aria-hidden /></span>
                <span>{name}</span>
                <strong>{query.data.metrics?.[id] ?? 0}</strong>
              </button>
            ))}
          </div>
          <section ref={panel} tabIndex={-1} className="panel queue-panel" data-compact={compact} aria-label="Prior authorization cases">
            <div className="queue-toolbar">
              <span className="queue-total" role="status" aria-atomic="true">{query.data.total} of {query.data.unfiltered_total} cases</span>
              {!inbox && session.role !== "provider" && (
                <button type="button" aria-pressed={actionable} className="button"
                  onClick={() => update({ actionable: !actionable })}>Available to review</button>
              )}
              {filtered && cases.length > 0 && (
                <button type="button" className="queue-clear" onClick={clearFilters}>Clear filters</button>
              )}
              <label className="search-field">
                <Icon name="search" /><span className="sr-only">Find a case</span>
                <input ref={searchInput} maxLength={200} placeholder="Find a case or service" value={search}
                  aria-keyshortcuts={shortcut && !intakeOpen ? "/ Escape" : "Escape"}
                  onKeyDown={event => {
                    if (event.key === "Escape" && !event.nativeEvent.isComposing) setSearch("");
                  }}
                  onChange={(event) => setSearch(event.target.value)} />
                {shortcut && !intakeOpen && !search && <kbd aria-hidden="true">/</kbd>}
              </label>
              <button type="button" className="button queue-mobile queue-filter-toggle" aria-haspopup="dialog"
                aria-controls="queue-filters" onClick={() => sheet.current?.showModal()}>
                Filters ({filterCount})
              </button>
              <div className="queue-filters">{filterFields}</div>
              <dialog ref={sheet} id="queue-filters" className="queue-sheet" aria-labelledby="queue-filter-title">
                <h2 id="queue-filter-title">Filter and sort cases</h2>
                <p className="muted text-sm" role="status">{changing ? "Updating…" : `${query.data.total} matching cases`}</p>
                {filterFields}
                <label className="queue-sort">
                  Sort by
                  <select value={sorting[0] ? sorting[0].id + (sorting[0].desc ? ":desc" : ":asc") : ""}
                    onChange={event => {
                      const [id, direction] = event.target.value.split(":");
                      update({ sorting: id ? [{ id, desc: direction === "desc" }] : [] });
                    }}>
                    <option value="">Default order</option>
                    {Object.entries(sortLabels).map(([id, title]) => id === "assignment" && session.role === "provider" ? null : (
                      <optgroup key={id} label={title}>
                        <option value={id + ":asc"}>{title} ascending</option>
                        <option value={id + ":desc"}>{title} descending</option>
                      </optgroup>
                    ))}
                  </select>
                </label>
                <div className="button-row">
                  <button type="button" className="button" onClick={() => update({
                    urgency: "all", status: "all", assignment: "all", sorting: [],
                  })}>Reset filters and sort</button>
                  <button type="button" className="button primary" onClick={() => sheet.current?.close()}>Done</button>
                </div>
              </dialog>
              {(filterCount > 0 || sorting.length > 0) && (
                <div className="queue-mobile filter-chips">
                  {sorting.map(({ id, desc }) => (
                    <button key={id} type="button" onClick={() => update({ sorting: [] })}>
                      <span className="sr-only">Remove sorting by </span>
                      {sortLabels[id as keyof typeof sortLabels]} {desc ? "descending" : "ascending"} ×
                    </button>
                  ))}
                  {urgency !== "all" && <button type="button" onClick={() => update({ urgency: "all" })}>
                    <span className="sr-only">Remove urgency </span>{urgency === "unverified" ? "Unverified urgency" : label(urgency)} ×
                  </button>}
                  {status !== "all" && <button type="button" onClick={() => update({ status: "all" })}>
                    <span className="sr-only">Remove status </span>{label(status)} ×
                  </button>}
                  {assignment !== "all" && <button type="button" onClick={() => update({ assignment: "all" })}>
                    <span className="sr-only">Remove assignment </span>{assignment === "mine" ? "My cases" : "Unassigned"} ×
                  </button>}
                </div>
              )}
            </div>
            {cases.length === 0 ? (
              <div className="blank">
                {filtered ? <>No cases match these filters. <button type="button" className="queue-clear" onClick={clearFilters}>Clear filters</button></>
                  : "No requests in this queue yet."}
              </div>
            ) : (
              <div inert={changing} aria-busy={changing} className={changing ? "opacity-60" : undefined}>
                <CaseTable cases={cases} now={now} sorting={sorting}
                  setSorting={next => update({ sorting: typeof next === "function" ? next(sorting) : next })}
                  remember={() => client.setQueryData(viewKey, queueView(filters, query.data,
                    panel.current?.closest(".workbench-scroll")?.scrollTop ?? 0))} />
              </div>
            )}
            <Pagination label="Case pagination" page={currentPage} pageSize={query.data.page_size ?? pageSize}
              total={query.data.total} disabled={changing}
              onPageChange={next => {
                if (next === currentPage) return;
                setPage(next);
                panel.current?.focus({ preventScroll: true });
                panel.current?.scrollIntoView({ block: "start" });
              }}
              onPageSizeChange={size => {
                update({ pageSize: size });
                panel.current?.scrollIntoView({ block: "start" });
              }} />
          </section>
        </>
      )}
    </>
  );
}
