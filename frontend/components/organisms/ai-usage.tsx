"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";

type Totals = {
  inputs: number; outputs: number; cached: number | null;
  measured: number; records: number; priced: number; cost: number;
};
type Usage = {
  current: Totals; previous: Totals; buckets: Totals[];
  per_job: number | null; priced_jobs: number; total_jobs: number;
};
const number = (n: number | null) => n == null ? "N/A" : n.toLocaleString("en-US");
const money = (n: number | null) => n == null ? "N/A" : n > 0 && n < 1000 ? "<$0.000001" :
  (n / 1e9).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 6 });
const tokens = (row: Totals) => row.measured ? row.inputs + row.outputs : null;
const cost = (row: Totals) => row.priced ? row.cost : null;

function change(value: number | null, prior: number | null) {
  if (value == null || !prior) return "";
  return ((value - prior) / prior).toLocaleString("en-US", {
    style: "percent", signDisplay: "exceptZero", maximumFractionDigits: 1,
  }) + " vs prior period";
}

function Summary({ data, days }: { data: Usage; days: string }) {
  const { current: c, previous: p, buckets } = data;
  const metrics = [
    ["Estimated cost", money(cost(c)), c.priced === c.records && p.priced === p.records && change(cost(c), cost(p))],
    ["Total tokens", number(tokens(c)), c.measured === c.records && p.measured === p.records && change(tokens(c), tokens(p))],
    ["Input", number(c.measured ? c.inputs : null)],
    ["Output", number(c.measured ? c.outputs : null)],
    ["Cached input", number(c.cached)],
    ["Cost per analysis", money(data.per_job), `${data.priced_jobs} of ${data.total_jobs} analyses fully priced`],
  ];
  return <>
    <dl className="grid grid-cols-2 gap-4 md:grid-cols-3">
      {metrics.map(([name, value, delta]) => <div key={String(name)}>
        <dt className="muted text-sm">{name}</dt>
        <dd className="break-all text-xl font-semibold tabular-nums">{value}</dd>
        {delta && <dd className="muted text-xs">{delta}</dd>}
      </div>)}
    </dl>
    <p className="muted text-sm">{!c.records ? "No recorded generation usage." :
      "Recorded generation only · Tokens " + c.measured + "/" + c.records + " records · Cost " + c.priced + "/" + c.records +
      " records. Cached tokens are part of input. The average includes only analyses with costs for every recorded call, including retries. Missing GPT-6 Luna costs use OpenAI Standard rates when usage is available."}</p>
    <div className="grid gap-5 md:grid-cols-2">
      {[tokens, cost].map(read => {
        const peak = Math.max(1, ...buckets.map(row => read(row) ?? 0));
        const unit = days === "1" ? "h" : "d";
        return <figure key={read === tokens ? "tokens" : "cost"}>
          <figcaption className="text-sm">{read === tokens ? "Tokens" : "Estimated cost"} per {unit === "h" ? "hour" : "day"}</figcaption>
          <ol className="mt-2 flex h-16 items-end gap-1 border-b">
            {buckets.map((row, i) => {
              const n = read(row);
              const text = (buckets.length - i) + unit + " ago · " + (read === tokens ? number(n) : money(n));
              return <li key={i} title={text} className="flex-1 rounded-t-sm bg-teal-600"
                style={{ height: n ? Math.max(2, 100 * n / peak) + "%" : 0 }}>
                <span className="sr-only">{text}</span>
              </li>;
            })}
          </ol>
          <div className="muted flex justify-between text-xs"><span>{days === "1" ? "24h" : days + "d"} ago</span><span>Now</span></div>
        </figure>;
      })}
    </div>
  </>;
}

export default function AiUsage() {
  const [days, setDays] = useState("1");
  const query = useQuery({
    queryKey: ["operations", "usage", days],
    queryFn: ({ signal }) => api<Usage>("/api/operations/usage?days=" + days, {
      signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
    }),
    refetchInterval: 30000,
  });
  return <section className="panel grid gap-4 p-5">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2>AI Usage &amp; Cost</h2>
      <select aria-label="AI usage period" className="rounded-md border p-2 text-sm"
        value={days} onChange={event => setDays(event.target.value)}>
        <option value="1">Last 24 hours</option>
        <option value="7">Last 7 days</option>
        <option value="30">Last 30 days</option>
      </select>
    </div>
    {query.isError ? <p role="alert">AI usage unavailable.</p> : query.data ?
      <Summary data={query.data} days={days} /> : <p>Loading AI usage…</p>}
  </section>;
}
