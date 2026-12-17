"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type ColumnDef, type OnChangeFn, type SortingState } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown, ClipboardCheck, Clock3, Copy, Inbox, Zap } from "lucide-react";
import { toast } from "sonner";
import { skipToken, useQuery, useQueryClient } from "@tanstack/react-query";
import { useContext, useEffect, useRef, useState } from "react";
import Badge from "@/components/atoms/badge";
import Icon from "@/components/atoms/icon";
import { closedStatuses, deadline, errorText, label, remaining, caseId, caseReference, caseService, timestamp } from "@/lib/presentation";
import { reviewAction } from "@/lib/review-action";
import { assigneeLabel } from "@/lib/assignment";
import { api, casePath as caseApiPath } from "@/services/api";
import type { ReviewCase } from "@/types/workbench";
import Intake from "./intake";
import { LeaveContext, useWorkbenchSession } from "./workbench";
import "./queue.css";

const isOpen = ({ status }: ReviewCase) => !closedStatuses.has(status);
const isExpedited = ({ urgency }: ReviewCase) => urgency === "expedited" || urgency === "urgent";
const hour = 3_600_000;
const casePath = (id: string) => `/cases/${encodeURIComponent(id)}`;

async function copyId(id: string) {
  try {
    await navigator.clipboard.writeText(id);
    toast.success("Case ID copied");
  } catch {
    toast.error("Clipboard unavailable. Open the case to copy its full ID.");
  }
}

export interface QueueView {
  order: string[];
  assignment: string;
  search: string;
  urgency: string;
  status: string;
  metric: string;
  inbox: boolean;
  actionable: boolean;
  sorting: SortingState;
  scrollY: number;
}

function CaseTable({ cases, now, sorting, setSorting, remember }: {
  cases: ReviewCase[];
  now: number;
  sorting: SortingState;
  setSorting: OnChangeFn<SortingState>;
  remember: (order: string[]) => void;
}) {
  const router = useRouter();
  const guard = useContext(LeaveContext);
  const session = useWorkbenchSession();
  const columns: ColumnDef<ReviewCase>[] = [
    {
      id: "case", header: "Case", accessorFn: caseReference,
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
    { id: "service", header: "Service", accessorFn: caseService,
      cell: ({ row }) => <span title={row.original.service_code ?? undefined}>{caseService(row.original)}</span>,
    },
    {
      id: "urgency", header: "Urgency", accessorFn: item => item.urgency_review ?? item.urgency,
      cell: ({ row }) => <Badge value={row.original.urgency_review ?? row.original.urgency} fallback="Pending" />,
    },
    {
      id: "deadline", header: "Decision deadline", accessorFn: (entry) => deadline(entry.due_at),
      sortDescFirst: false,
      cell: ({ row }) => {
        const entry = row.original;
        if (entry.status === "withdrawn") return "—";
        return (
          <>
            <strong className={isOpen(entry) && deadline(entry.due_at) <= now + 24 * hour ? "deadline-risk" : ""}>
              {isOpen(entry) ? remaining(entry.due_at, now) : "Completed"}
            </strong>
            {entry.due_at && <small><time dateTime={entry.due_at}>{timestamp(entry.due_at)}</time></small>}
          </>
        );
      },
    },
    {
      accessorKey: "status", header: "Status",
      cell: ({ row }) => <Badge value={row.original.status} />,
    },
    {
      id: "action", header: "Next action", enableSorting: false,
      cell: ({ row: { original: item } }) => {
        const action = reviewAction(item, session);
        const path = casePath(item.id);
        return (
          <>
            <Link className="case-link" href={action ? `${path}?panel=${action.tab}` : path}>
              {action?.label ?? "View"}
            </Link>
            {item.reason && <small>{item.reason}</small>}
            {isOpen(item) && item.response_due_at && <small className={deadline(item.response_due_at) <= now ? "deadline-risk" : ""}>
              Response due · {timestamp(item.response_due_at)}
            </small>}
          </>
        );
      },
    },
  ];
  if (session.role !== "provider") {
    columns.splice(-1, 0, {
      id: "assignment", header: "Assigned to", accessorFn: entry => assigneeLabel(session.accounts, entry.assigned_to),
      cell: ({ row }) => assigneeLabel(session.accounts, row.original.assigned_to),
    });
  }
  const table = useReactTable({
    state: { sorting }, onSortingChange: setSorting,
    columns, data: cases, getRowId: (entry) => entry.id, enableMultiSort: false,
    getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(),
  });
  return (
    <div className="table-overflow">
      <label className="queue-mobile queue-sort">
        Sort by
        <select value={sorting[0] ? sorting[0].id + (sorting[0].desc ? ":desc" : ":asc") : ""}
          onChange={event => {
            const [id, direction] = event.target.value.split(":");
            setSorting(id ? [{ id, desc: direction === "desc" }] : []);
          }}>
          <option value="">Default order</option>
          {table.getFlatHeaders().filter(({ column }) => column.getCanSort()).map(({ column }) => (
            <optgroup key={column.id} label={String(column.columnDef.header)}>
              <option value={column.id + ":asc"}>{String(column.columnDef.header)} ↑</option>
              <option value={column.id + ":desc"}>{String(column.columnDef.header)} ↓</option>
            </optgroup>
          ))}
        </select>
      </label>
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
              remember(table.getRowModel().rows.map(item => item.id));
              if (!target.closest("a")) router.push(casePath(row.original.id));
            }}>
              {row.getVisibleCells().map((cell) => (
                <td key={cell.id} data-field={cell.column.id}>
                  {["deadline", "assignment", "action"].includes(cell.column.id) && (
                    <span className="queue-mobile card-label">{String(cell.column.columnDef.header)}</span>
                  )}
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

export default function Queue() {
  const session = useWorkbenchSession();
  // Workbench clears this in-memory cache on account changes and sign-out.
  const client = useQueryClient();
  const viewKey = ["queue-view", session.account];
  const { data: saved } = useQuery<QueueView>({ queryKey: viewKey, queryFn: skipToken, gcTime: Infinity });
  const [search, setSearch] = useState(saved?.search ?? "");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const searchInput = useRef<HTMLInputElement>(null);
  const shortcutKey = ["queue-search-shortcut", session.account];
  const { data: savedShortcut } = useQuery<boolean>({ queryKey: shortcutKey, queryFn: skipToken, gcTime: Infinity });
  const [shortcut, setShortcut] = useState(savedShortcut ?? true);
  const [sorting, setSorting] = useState<SortingState>(saved?.sorting ?? []);
  const [urgency, setUrgency] = useState(saved?.urgency ?? "all");
  const [status, setStatus] = useState(saved?.status ?? "all");
  const [metric, setMetric] = useState(saved?.metric ?? "");
  const [inbox, setInbox] = useState(saved?.inbox ?? false);
  const [assignment, setAssignment] = useState(saved?.assignment ?? "all");
  const [actionable, setActionable] = useState(saved?.actionable ?? false);
  const [restoreY, setRestoreY] = useState(saved?.scrollY);
  const inboxName = session.role === "provider" ? "Provider inbox" : "Request drafts";
  const [intakeOpen, setIntakeOpen] = useState(false);
  const intake = useContext(LeaveContext);
  const [receivedCaseId, setReceivedCaseId] = useState<string | null>(null);
  const [now, setNow] = useState(Date.now);
  const query = useQuery({
    queryKey: ["cases", session.account, inbox, assignment],
    queryFn: ({ signal }) => {
      const filter = inbox ? "?inbox=true" : assignment === "all" ? "" : `?assignment=${assignment}`;
      return api<{ cases: ReviewCase[] }>(`/api/cases${filter}`, { signal });
    },
    refetchInterval: 15_000,
  });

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
    const timer = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    if (!query.isSuccess || !restoreY) return;
    const frame = requestAnimationFrame(() => {
      window.scrollTo(0, restoreY);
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
  const statuses = new Set<string>(cases.map(entry => entry.status));
  if (status !== "all") statuses.add(status);
  const caseStatuses = Array.from(statuses).sort();
  const filterCount = [urgency, status, assignment].filter(value => value !== "all").length;
  const filtered = Boolean(metric || search || actionable || filterCount);
  function clearFilters() {
    setAssignment("all");
    setMetric("");
    setSearch("");
    setUrgency("all");
    setStatus("all");
    setActionable(false);
  }
  const open = cases.filter(isOpen);
  const expedited = open.filter(isExpedited);
  const upcoming = open.filter(entry => {
    const due = deadline(entry.due_at);
    return due > now && due <= now + 24 * hour;
  });
  const metrics = [
    { name: "Open requests", items: open, icon: Inbox },
    { name: "Expedited", items: expedited, icon: Zap },
    { name: "Overdue", items: open.filter(entry => deadline(entry.due_at) <= now), icon: Clock3 },
    { name: "Due within 24h", items: upcoming, icon: Clock3 },
    { name: label("needs_review"), items: open.filter((entry) => entry.status === "needs_review"), icon: ClipboardCheck },
  ];
  const subset = metrics.find(({ name }) => name === metric)?.items ?? cases;
  const lookup = search.trim().toLowerCase();
  const visible = subset.filter((entry) => (
    (!actionable || reviewAction(entry, session)) &&
    [entry.external_id, entry.id, caseReference(entry), entry.service_code, caseService(entry)]
      .some((value) => value?.toLowerCase().includes(lookup)) &&
    (urgency === "all" || (entry.urgency_review ? urgency === "unverified"
      : urgency === "expedited" ? isExpedited(entry) : entry.urgency === urgency)) &&
    (status === "all" || entry.status === status)
  )).sort((a, b) => inbox ? 0 : Number(isOpen(b)) - Number(isOpen(a)) || deadline(a.due_at) - deadline(b.due_at));

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>{inbox ? inboxName : "Review queue"}</h1>
          <p>{!inbox ? "Prior authorization requests" : session.role === "provider"
            ? "Open a case to respond. The earliest response deadline comes first."
            : "Review saved drafts here. To start a new request, open the case overview."}</p>
        </div>
        <div className="button-row">
          <button type="button" className="button" onClick={() => {
            if (intake?.current && !intake.current.canDiscard()) return;
            setInbox(!inbox);
            clearFilters();
            setSorting([]);
            setIntakeOpen(false); setReceivedCaseId(null);
          }}>
            <Inbox size={16} aria-hidden />{inbox ? "Review queue" : inboxName}
          </button>
          <button type="button" className="button" disabled={query.isFetching} onClick={() => void query.refetch()}>
            <Icon name="refresh" /> {query.isFetching ? "Refreshing…" : query.isError ? "Retry queue" : "Refresh"}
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
          <div className="queue-context">
            <details className="workflow-help">
              <summary>Queue help</summary>
              <p>Counts show open requests before search and local filters. Select a count to filter the list. Select it again to remove that filter.</p>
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
          <div role="group" className="queue-summary" aria-label="Filter open requests">
            {metrics.map(({ name, items, icon: MetricIcon }) => (
              <button type="button" key={name} aria-pressed={metric === name}
                onClick={() => setMetric(metric === name ? "" : name)}>
                <span><MetricIcon size={18} aria-hidden /></span>
                <span>{name}</span>
                <strong>{items.length}</strong>
              </button>
            ))}
          </div>
          <section className="panel queue-panel" aria-label="Prior authorization cases">
            <div className="queue-toolbar">
              <span className="queue-total" role="status">{visible.length} of {cases.length} cases</span>
              {!inbox && session.role !== "provider" && (
                <button type="button" aria-pressed={actionable} className={actionable ? "button primary" : "button"}
                  onClick={() => setActionable(!actionable)}>Available to review</button>
              )}
              {filtered && visible.length > 0 && (
                <button type="button" className="queue-clear" onClick={clearFilters}>Clear filters</button>
              )}
              <label className="search-field">
                <Icon name="search" /><span className="sr-only">Find a case</span>
                <input ref={searchInput} placeholder="Find a case or service" value={search}
                  aria-keyshortcuts={shortcut && !intakeOpen ? "/ Escape" : "Escape"}
                  onKeyDown={event => {
                    if (event.key === "Escape" && !event.nativeEvent.isComposing) setSearch("");
                  }}
                  onChange={(event) => setSearch(event.target.value)} />
                {shortcut && !intakeOpen && !search && <kbd aria-hidden="true">/</kbd>}
              </label>
              <button type="button" className="button queue-mobile" aria-expanded={filtersOpen}
                aria-controls="queue-filters" onClick={() => setFiltersOpen(!filtersOpen)}>
                Filters ({filterCount})
              </button>
              <div id="queue-filters" className="queue-filters" data-open={filtersOpen}>
                <label>
                  <span className="filter-label">Urgency</span>
                  <select value={urgency} onChange={(event) => setUrgency(event.target.value)}>
                    <option value="all">All urgency levels</option><option value="expedited">Expedited</option><option value="standard">Standard</option>
                    <option value="unverified">Unverified urgency</option>
                  </select>
                </label>
                <label>
                  <span className="filter-label">Status</span>
                  <select value={status} onChange={(event) => setStatus(event.target.value)}>
                    <option value="all">All statuses</option>
                    {caseStatuses.map((value) => <option key={value} value={value}>{label(value)}</option>)}
                  </select>
                </label>
                {!inbox && session.role !== "provider" && (
                  <label>
                    <span className="filter-label">Assignment</span>
                    <select value={assignment} onChange={event => setAssignment(event.target.value)}>
                      <option value="all">All assignments</option>
                      {session.role !== "intake" && <option value="mine">My cases</option>}
                      <option value="unassigned">Unassigned</option>
                    </select>
                  </label>
                )}
              </div>
              {!filtersOpen && filterCount > 0 && (
                <div className="queue-mobile filter-chips">
                  {urgency !== "all" && <button type="button" onClick={() => setUrgency("all")}>
                    <span className="sr-only">Remove urgency </span>{urgency === "unverified" ? "Unverified urgency" : label(urgency)} ×
                  </button>}
                  {status !== "all" && <button type="button" onClick={() => setStatus("all")}>
                    <span className="sr-only">Remove status </span>{label(status)} ×
                  </button>}
                  {assignment !== "all" && <button type="button" onClick={() => setAssignment("all")}>
                    <span className="sr-only">Remove assignment </span>{assignment === "mine" ? "My cases" : "Unassigned"} ×
                  </button>}
                </div>
              )}
            </div>
            {visible.length === 0 ? (
              <div className="blank">
                {filtered ? <>No cases match these filters. <button type="button" className="queue-clear" onClick={clearFilters}>Clear filters</button></>
                  : "No requests in this queue yet."}
              </div>
            ) : (
              <CaseTable cases={visible} now={now} sorting={sorting} setSorting={setSorting}
                remember={order => client.setQueryData<QueueView>(viewKey, {
                  search, urgency, status, metric, inbox, actionable, assignment, sorting, order, scrollY: window.scrollY,
                })} />
            )}
          </section>
        </>
      )}
    </>
  );
}
