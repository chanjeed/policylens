"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type ColumnDef, type SortingState } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown, ClipboardCheck, Clock3, Copy, Inbox, Zap } from "lucide-react";
import { toast } from "sonner";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import Badge from "@/components/atoms/badge";
import Icon from "@/components/atoms/icon";
import { closedStatuses, deadline, errorText, label, remaining, serviceLabel, timestamp } from "@/lib/presentation";
import { reviewAction } from "@/lib/review-action";
import { assigneeLabel } from "@/lib/assignment";
import { api, casePath as caseApiPath } from "@/services/api";
import type { ReviewCase } from "@/types/workbench";
import Intake from "./intake";
import { useWorkbenchSession } from "./workbench";
import "./queue.css";

const isOpen = ({ status }: ReviewCase) => !closedStatuses.has(status);
const isExpedited = ({ urgency }: ReviewCase) => urgency === "expedited" || urgency === "urgent";
const hour = 3_600_000;
const caseId = (entry: ReviewCase) => entry.external_id || entry.id;
const caseReference = (entry: ReviewCase) => {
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

function queueService(entry: ReviewCase) {
  return entry.service_name?.trim() || demoServices.get(entry.service_code ?? "") || serviceLabel(entry);
}
const casePath = (id: string) => `/cases/${encodeURIComponent(id)}`;

async function copyId(id: string) {
  try {
    await navigator.clipboard.writeText(id);
    toast.success("Case ID copied");
  } catch {
    toast.error("Clipboard unavailable. Open the case to copy its full ID.");
  }
}

interface QueueView {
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

function CaseTable({ cases, now, sorting, remember }: {
  cases: ReviewCase[];
  now: number;
  sorting: SortingState;
  remember: (sorting: SortingState) => void;
}) {
  const router = useRouter();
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
    { id: "service", header: "Service", accessorFn: queueService,
      cell: ({ row }) => <span title={row.original.service_code ?? undefined}>{queueService(row.original)}</span>,
    },
    {
      accessorKey: "urgency", header: "Urgency",
      cell: ({ row }) => <Badge value={row.original.urgency} fallback="Pending" />,
    },
    {
      id: "deadline", header: "Decision deadline", accessorFn: (entry) => deadline(entry.due_at),
      sortDescFirst: false,
      cell: ({ row }) => {
        const entry = row.original;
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
            {item.response_due_at && <small className={deadline(item.response_due_at) <= now ? "deadline-risk" : ""}>
              Response due · {timestamp(item.response_due_at)}
            </small>}
          </>
        );
      },
    },
  ];
  if (session.role !== "provider") {
    columns.splice(-1, 0, {
      id: "assignment", header: "Assigned to", accessorFn: entry => assigneeLabel(entry.assigned_to),
    });
  }
  const table = useReactTable({
    initialState: { sorting },
    columns, data: cases, getRowId: (entry) => entry.id, enableMultiSort: false,
    getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(),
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
              remember(table.getState().sorting);
              if (!target.closest("a")) router.push(casePath(row.original.id));
            }}>
              {row.getVisibleCells().map((cell) => (
                <td key={cell.id} data-field={cell.column.id}>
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
  const { data: saved } = useQuery<QueueView>({ queryKey: viewKey, enabled: false, gcTime: Infinity });
  const [search, setSearch] = useState(saved?.search ?? "");
  const [urgency, setUrgency] = useState(saved?.urgency ?? "all");
  const [status, setStatus] = useState(saved?.status ?? "all");
  const [metric, setMetric] = useState(saved?.metric ?? "");
  const [inbox, setInbox] = useState(saved?.inbox ?? false);
  const [assignment, setAssignment] = useState(saved?.assignment ?? "all");
  const [actionable, setActionable] = useState(saved?.actionable ?? false);
  const [restoreY, setRestoreY] = useState(saved?.scrollY);
  const inboxName = session.role === "provider" ? "Provider inbox" : "Request drafts";
  const [intakeOpen, setIntakeOpen] = useState(false);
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
  const caseStatuses = Array.from(new Set(cases.map((entry) => entry.status))).sort();
  const open = cases.filter(isOpen);
  const expedited = open.filter(isExpedited);
  const risk = open.filter((entry) => deadline(entry.due_at) <= now + 24 * hour);
  const metrics = [
    { name: "Open requests", items: open, icon: Inbox },
    { name: "Expedited", items: expedited, icon: Zap },
    { name: "Due within 24h or overdue", items: risk, icon: Clock3 },
    { name: label("needs_review"), items: open.filter((entry) => entry.status === "needs_review"), icon: ClipboardCheck },
  ];
  const subset = metrics.find(({ name }) => name === metric)?.items ?? cases;
  const lookup = search.trim().toLowerCase();
  const visible = subset.filter((entry) => (
    (!actionable || reviewAction(entry, session)) &&
    [entry.external_id, entry.id, caseReference(entry), entry.service_code, queueService(entry)]
      .some((value) => value?.toLowerCase().includes(lookup)) &&
    (urgency === "all" || (urgency === "expedited" ? isExpedited(entry) : entry.urgency === urgency)) &&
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
            setInbox(!inbox); setSearch(""); setUrgency("all"); setStatus("all"); setMetric(""); setActionable(false);
            setAssignment("all");
            setIntakeOpen(false); setReceivedCaseId(null);
          }}>
            <Inbox size={16} aria-hidden />{inbox ? "Review queue" : inboxName}
          </button>
          <button type="button" className="button" disabled={query.isFetching} onClick={() => void query.refetch()}>
            <Icon name="refresh" /> Refresh
          </button>
          {!inbox && session.capabilities.includes("intake") && (
            <button type="button" className="button primary" aria-expanded={intakeOpen} onClick={() => setIntakeOpen((open) => !open)}>
              <Icon name="plus" /> {session.role === "provider" ? "New Authorization Request" : "New intake"}
            </button>
          )}
        </div>
      </section>
      {intakeOpen && <Intake intakeCoordinator={session.role === "intake"} close={() => setIntakeOpen(false)} complete={(id) => {
        setIntakeOpen(false);
        setReceivedCaseId(id);
        void query.refetch();
      }} />}
      {receivedCaseId && (
        <p className="notice" role="status">
          Request received. <Link href={casePath(receipt.data?.id ?? receivedCaseId)}>View case</Link>
        </p>
      )}
      {query.isError ? (
        <p className="error-panel" role="alert">{errorText(query.error)}</p>
      ) : query.isPending ? (
        <p className="panel blank" role="status">Loading requests…</p>
      ) : (
        <>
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
              {(metric || search || actionable || urgency !== "all" || status !== "all" || assignment !== "all") && (
                <button type="button" className="queue-clear" onClick={() => {
                  setAssignment("all");
                  setMetric(""); setSearch(""); setUrgency("all"); setStatus("all"); setActionable(false);
                }}>Clear filters</button>
              )}
              <label className="search-field">
                <Icon name="search" /><span className="sr-only">Find a case</span>
                <input placeholder="Find a case or service" value={search} onChange={(event) => setSearch(event.target.value)} />
              </label>
              <label>
                <span className="sr-only">Urgency</span>
                <select value={urgency} onChange={(event) => setUrgency(event.target.value)}>
                  <option value="all">All urgency levels</option><option value="expedited">Expedited</option><option value="standard">Standard</option>
                </select>
              </label>
              <label>
                <span className="sr-only">Status</span>
                <select value={status} onChange={(event) => setStatus(event.target.value)}>
                  <option value="all">All statuses</option>
                  {caseStatuses.map((value) => <option key={value} value={value}>{label(value)}</option>)}
                </select>
              </label>
              {!inbox && session.role !== "provider" && (
                <label>
                  <span className="sr-only">Assignment</span>
                  <select value={assignment} onChange={event => {
                    setAssignment(event.target.value);
                    setStatus("all");
                  }}>
                    <option value="all">All assignments</option>
                    {session.role !== "intake" && <option value="mine">My cases</option>}
                    <option value="unassigned">Unassigned</option>
                  </select>
                </label>
              )}
            </div>
            {visible.length === 0 ? (
              <p className="blank">{cases.length ? "No cases match these filters." : "No requests in this queue yet."}</p>
            ) : (
              <CaseTable cases={visible} now={now} sorting={saved?.sorting ?? []}
                remember={sorting => client.setQueryData<QueueView>(viewKey, {
                  search, urgency, status, metric, inbox, actionable, assignment, sorting, scrollY: window.scrollY,
                })} />
            )}
          </section>
        </>
      )}
    </>
  );
}
