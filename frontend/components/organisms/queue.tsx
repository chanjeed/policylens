"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import Badge from "@/components/atoms/badge";
import Icon from "@/components/atoms/icon";
import { deadline, errorText, label, remaining, timestamp } from "@/lib/presentation";
import { api } from "@/services/api";
import type { ReviewCase } from "@/types/workbench";
import Intake from "./intake";
import { useWorkbenchSession } from "./workbench";

const closedStatuses = new Set(["approved", "denied", "partial", "partially_approved", "withdrawn"]);
const isOpen = ({ status }: ReviewCase) => !closedStatuses.has(status);
const isExpedited = ({ urgency }: ReviewCase) => urgency === "expedited" || urgency === "urgent";
const hour = 3_600_000;

export default function Queue() {
  const session = useWorkbenchSession();
  const [search, setSearch] = useState("");
  const [urgency, setUrgency] = useState("all");
  const [status, setStatus] = useState("all");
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
  const lookup = search.trim().toLowerCase();
  const visible = cases.filter((entry) => (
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
          <p>Prior authorization requests ordered by decision deadline.</p>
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
          <dl className="queue-metrics" aria-label="Queue summary">
            <div><dt>Open requests</dt><dd>{open.length}</dd></div>
            <div><dt>Expedited</dt><dd>{expedited.length}</dd></div>
            <div className="risk-metric"><dt>Due within 24h or overdue</dt><dd>{risk.length}</dd></div>
          </dl>
          <section className="panel queue-panel" aria-label="Prior authorization cases">
            <div className="queue-toolbar">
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
              <div className="table-overflow">
                <table>
                  <caption className="sr-only">Prior authorization review queue</caption>
                  <thead><tr><th scope="col">Case</th><th scope="col">Service</th><th scope="col">Urgency</th><th scope="col">Decision deadline</th><th scope="col">Status</th><th scope="col">Next action</th></tr></thead>
                  <tbody>
                    {visible.map((entry) => (
                      <tr key={entry.id}>
                        <td><Link className="case-link" href={`/cases/${encodeURIComponent(entry.id)}`}>{entry.external_id || entry.id} <Icon name="arrow" width={14} height={14} /></Link></td>
                        <td>{entry.service_name || entry.service_code || "Pending extraction"}</td>
                        <td><Badge value={entry.urgency} fallback="Pending" /></td>
                        <td>
                          <strong className={isOpen(entry) && deadline(entry.due_at) <= now + 24 * hour ? "deadline-risk" : ""}>
                            {isOpen(entry) ? remaining(entry.due_at, now) : "Completed"}
                          </strong>
                          {entry.due_at && <small><time dateTime={entry.due_at}>{timestamp(entry.due_at)}</time></small>}
                        </td>
                        <td><Badge value={entry.status} /></td>
                        <td className="reason-cell">{entry.reason || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}
