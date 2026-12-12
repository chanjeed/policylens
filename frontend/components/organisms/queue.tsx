"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type ColumnDef } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown, ClipboardCheck, Clock3, Copy, Inbox, Zap } from "lucide-react";
import { toast } from "sonner";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import Badge from "@/components/atoms/badge";
import Icon from "@/components/atoms/icon";
import { deadline, errorText, label, remaining, timestamp } from "@/lib/presentation";
import { api } from "@/services/api";
import type { ReviewCase } from "@/types/workbench";
import Intake from "./intake";
import { useWorkbenchSession } from "./workbench";
import "./queue.css";

const closedStatuses = new Set(["approved", "denied", "partial", "partially_approved", "withdrawn"]);
const isOpen = ({ status }: ReviewCase) => !closedStatuses.has(status);
const isExpedited = ({ urgency }: ReviewCase) => urgency === "expedited" || urgency === "urgent";
const hour = 3_600_000;
const caseId = (entry: ReviewCase) => entry.external_id || entry.id;
const casePath = (entry: ReviewCase) => `/cases/${encodeURIComponent(entry.id)}`;

async function copyId(id: string) {
  try {
    await navigator.clipboard.writeText(id);
    toast.success("Case ID copied");
  } catch {
    toast.error("Clipboard unavailable. Open the case to copy its full ID.");
  }
}

function CaseTable({ cases, now }: { cases: ReviewCase[]; now: number }) {
  const router = useRouter();
  const columns: ColumnDef<ReviewCase>[] = [
    {
      id: "case", header: "Case", accessorFn: caseId,
      cell: ({ row }) => {
        const id = caseId(row.original);
        return (
          <div className="queue-id">
            <Link className="case-link" href={casePath(row.original)} title={id} aria-label={id}>
              {id.length > 18 ? `${id.slice(0, 9)}…${id.slice(-5)}` : id}
            </Link>
            <button type="button" aria-label={`Copy case ID ${id}`} title="Copy full case ID" onClick={() => void copyId(id)}>
              <Copy size={14} aria-hidden />
            </button>
          </div>
        );
      },
    },
    { id: "service", header: "Service", accessorFn: (entry) => entry.service_name || entry.service_code || "Pending extraction" },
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
    { id: "action", header: "Next action", accessorFn: (entry) => entry.reason || "—", enableSorting: false },
  ];
  const table = useReactTable({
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
              if ((event.target as Element).closest("a, button") || window.getSelection()?.toString()) return;
              router.push(casePath(row.original));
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
  const [search, setSearch] = useState("");
  const [urgency, setUrgency] = useState("all");
  const [status, setStatus] = useState("all");
  const [metric, setMetric] = useState("");
  const [intakeOpen, setIntakeOpen] = useState(false);
  const [intakeNotice, setIntakeNotice] = useState<{ id?: string } | null>(null);
  const [now, setNow] = useState(Date.now);
  const query = useQuery({
    queryKey: ["cases", session.account],
    queryFn: ({ signal }) => api<{ cases: ReviewCase[] }>("/api/cases", { signal }),
    refetchInterval: 15_000,
  });

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const cases = query.data?.cases ?? [];
  const caseStatuses = Array.from(new Set(cases.map((entry) => entry.status))).sort();
  const open = cases.filter(isOpen);
  const expedited = open.filter(isExpedited);
  const risk = open.filter((entry) => deadline(entry.due_at) <= now + 24 * hour);
  const metrics = [
    { name: "Open requests", items: open, icon: Inbox },
    { name: "Expedited", items: expedited, icon: Zap },
    { name: "Due within 24h or overdue", items: risk, icon: Clock3 },
    { name: "Needs review", items: open.filter((entry) => entry.status === "needs_review"), icon: ClipboardCheck },
  ];
  const subset = metrics.find(({ name }) => name === metric)?.items ?? cases;
  const lookup = search.trim().toLowerCase();
  const visible = subset.filter((entry) => (
    [entry.external_id, entry.id, entry.service_code, entry.service_name]
      .some((value) => value?.toLowerCase().includes(lookup)) &&
    (urgency === "all" || (urgency === "expedited" ? isExpedited(entry) : entry.urgency === urgency)) &&
    (status === "all" || entry.status === status)
  )).sort((a, b) => Number(isOpen(b)) - Number(isOpen(a)) || deadline(a.due_at) - deadline(b.due_at));

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Review queue</h1>
          <p>Prior authorization requests</p>
        </div>
        <div className="button-row">
          <button type="button" className="button" disabled={query.isFetching} onClick={() => void query.refetch()}>
            <Icon name="refresh" /> Refresh
          </button>
          {session.capabilities.includes("intake") && (
            <button type="button" className="button primary" aria-expanded={intakeOpen} onClick={() => setIntakeOpen((open) => !open)}>
              <Icon name="plus" /> New intake
            </button>
          )}
        </div>
      </section>
      {intakeOpen && <Intake intakeCoordinator={session.role === "intake"} close={() => setIntakeOpen(false)} complete={(id) => {
        setIntakeOpen(false);
        setIntakeNotice({ id });
        void query.refetch();
      }} />}
      {intakeNotice && <p className="notice" role="status">Request received.{intakeNotice.id && <> <Link href={`/cases/${encodeURIComponent(intakeNotice.id)}`}>View case</Link></>}</p>}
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
              {(metric || search || urgency !== "all" || status !== "all") && (
                <button type="button" className="queue-clear" onClick={() => {
                  setMetric(""); setSearch(""); setUrgency("all"); setStatus("all");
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
            </div>
            {visible.length === 0 ? (
              <p className="blank">{cases.length ? "No cases match these filters." : "No requests in this queue yet."}</p>
            ) : (
              <CaseTable cases={visible} now={now} />
            )}
          </section>
        </>
      )}
    </>
  );
}
