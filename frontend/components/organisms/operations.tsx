"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, RefreshCw } from "lucide-react";
import Badge from "@/components/atoms/badge";
import { Button } from "@/components/ui/button";
import { errorText, label, timestamp } from "@/lib/presentation";
import { api } from "@/services/api";
import AiQuality from "./ai-quality";
import AiUsage from "./ai-usage";

type Snapshot = {
  generated_at: string;
  worker: "active" | "stalled" | "unknown";
  ollama: "online" | "unreachable";
  cases_24h: number;
  success_rate: number | null;
  avg_analysis_seconds: number | null;
  jobs: Record<"queued" | "running" | "completed" | "failed", number>;
  overdue: number;
  due_24h: number;
  needs_review: number;
  trend: number[];
  errors: { at: string; action: string; code: string; outcome: string }[];
};

function Health({ name, status }: { name: string; status: string }) {
  const tone = status === "unknown" ? "neutral" : ["online", "active"].includes(status) ? "ok" : "critical";
  return <div className="flex items-center gap-2">
    <dt>{name}</dt><dd className={`badge badge-${tone}`}>{label(status)}</dd>
  </div>;
}

function Metric({ name, value, warn }: { name: string; value: number | string; warn?: boolean }) {
  return <div>
    <dt className="muted text-sm">{name}</dt>
    <dd className={`mt-1 text-2xl font-semibold tabular-nums ${warn ? "text-red-700" : ""}`}>{value}</dd>
  </div>;
}

function Trend({ counts }: { counts: number[] }) {
  const peak = Math.max(1, ...counts);
  return <figure className="panel min-w-0 p-5">
    <figcaption className="flex flex-wrap items-center justify-between gap-2">
      <h2>Completed analyses per hour</h2>
      <span className="text-sm font-medium">{counts.reduce((sum, n) => sum + n, 0)} total</span>
    </figcaption>
    <ol className="mt-4 flex h-32 items-end gap-1 border-b border-slate-200">
      {counts.map((count, i) => (
        <li key={i} className="flex h-full min-w-0 flex-1 flex-col justify-end text-center text-xs"
          title={`${24 - i}–${23 - i} hours ago · ${count} completed`}>
          <span className="sr-only">{24 - i} to {23 - i} hours ago, {count} completed</span>
          <span aria-hidden className="hidden sm:block">{count || ""}</span>
          <div className="rounded-t-sm bg-indigo-500" style={{ height: `${count * 80 / peak}%` }} />
        </li>
      ))}
    </ol>
    <div className="muted mt-2 flex justify-between text-xs"><span>24h ago</span><span>12h ago</span><span>Now</span></div>
  </figure>;
}

function Overview({ data }: { data: Snapshot }) {
  return <div className="grid gap-4">
    <section className="panel grid gap-3 p-5">
      <h2>System health</h2>
      <dl className="flex flex-wrap gap-x-10 gap-y-3 text-sm">
        <Health name="API" status="online" />
        <Health name="Database" status="online" />
        <Health name="Worker" status={data.worker} />
        <Health name="Ollama" status={data.ollama} />
      </dl>
      <p className="muted text-sm">Worker status is inferred from analysis job leases and queue delays. Unknown can mean the worker is idle.</p>
    </section>
    <AiUsage />
    <div className="grid gap-4 lg:grid-cols-2">
      <section className="panel grid content-start gap-4 p-5">
        <h2>Processing · Last 24 hours</h2>
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <Metric name="Cases received" value={data.cases_24h} />
          <Metric name="Analysis success" value={data.success_rate === null ? "—" : `${data.success_rate}%`} />
          <Metric name="Avg. time to completion" value={data.avg_analysis_seconds === null ? "—" : `${data.avg_analysis_seconds}s`} />
        </dl>
        <p className="muted text-sm">Success covers completed and failed analyses. Time includes the queue. A dash means no samples.</p>
      </section>
      <Trend counts={data.trend} />
      <section className="panel grid gap-4 p-5">
        <h2>Analysis jobs · All time</h2>
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          {Object.entries(data.jobs).map(([name, value]) => (
            <Metric key={name} name={label(name)} value={value} warn={name === "failed" && value > 0} />
          ))}
        </dl>
      </section>
      <section className="panel grid gap-4 p-5">
        <h2>Open cases · Current risk</h2>
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <Metric name="Overdue" value={data.overdue} warn={data.overdue > 0} />
          <Metric name="Due in next 24h" value={data.due_24h} />
          <Metric name="Needs review" value={data.needs_review} />
        </dl>
      </section>
    </div>
    <section className="panel min-w-0 overflow-hidden">
      <h2 className="p-5">Recent errors · Latest 5 in 24 hours</h2>
      {data.errors.length ? <div className="table-overflow">
        <table aria-label="Recent errors">
          <thead><tr><th>Time</th><th>Operation</th><th>Error code</th><th>Outcome</th></tr></thead>
          <tbody>{data.errors.map((item, i) => (
            <tr key={i}><td>{timestamp(item.at)}</td><td>{label(item.action)}</td>
              <td><code>{item.code}</code></td><td><Badge value={item.outcome} /></td></tr>
          ))}</tbody>
        </table>
      </div> : <p className="muted px-5 pb-5 text-sm">No recent errors.</p>}
    </section>
  </div>;
}

export default function Operations({ phoenixPort }: { phoenixPort: number }) {
  const [view, setView] = useState("Overview");
  const client = useQueryClient();
  const query = useQuery({
    queryKey: ["operations"],
    enabled: view === "Overview",
    queryFn: ({ signal }) => api<Snapshot>("/api/operations", {
      signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
    }),
    refetchInterval: 30000,
  });
  return <>
    <div className="page-heading">
      <div>
        <h1>Operations dashboard</h1>
        {view === "Overview" ?
          <p>Refreshes every 30 seconds{query.data && ` · Last updated ${timestamp(query.data.generated_at)}`}</p> :
          <p>Saved synthetic evaluations. A passing gate alone does not authorize release.</p>}
      </div>
      {view === "Overview" && <div className="button-row">
        <Button variant="outline" onClick={() => void client.invalidateQueries({ queryKey: ["operations"] })} disabled={query.isFetching}>
          <RefreshCw size={16} /> Refresh
        </Button>
        <Button asChild>
          <a href={`http://127.0.0.1:${phoenixPort}/`} target="_blank" rel="noopener noreferrer">
            Open Phoenix <ExternalLink size={16} />
          </a>
        </Button>
      </div>}
    </div>
    <div className="tab-row" role="group" aria-label="Operations view">
      {["Overview", "AI Quality"].map(name => <button key={name} type="button"
        aria-pressed={view === name} onClick={() => setView(name)}>{name}</button>)}
    </div>
    {view === "AI Quality" ? <AiQuality /> : query.isError || query.isPaused ? <p className="error-panel" role="alert">
      Live status unavailable. {query.isPaused ? "Check your connection." : errorText(query.error)}
    </p> : query.data ? <Overview data={query.data} /> : <p role="status" className="panel blank">Loading operations…</p>}
  </>;
}
