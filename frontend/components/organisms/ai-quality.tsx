"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { errorText, label, timestamp } from "@/lib/presentation";
import { api } from "@/services/api";
import { feedbackCategories } from "@/types/workbench";
import DeepEvalPanel from "./deepeval-panel";

type Score = { passed: number; total: number; rate: number | null };
type Metrics = {
  cases: number; recommendation_agreement: Score; approval_recall: Score;
  false_pends: number; unsupported_approvals: number;
};
type Slice = Metrics & { key: string };
type Summary = Metrics & {
  stopped?: boolean; requested_cases?: number; complete?: boolean;
  run_id: string; evaluated_at: string; dataset: string; dataset_version: string;
  search_mode: string; search_backend: string; scoring_version: string; config_version: string; trials: number;
  models: string[]; fallback_cases: number; cases_evaluated: number; error_count: number;
  gate: "pass" | "fail" | "not_applicable"; criterion_agreement: Score;
  gold_citation_agreement: Score; valid_met_citations: Score; invalid_recommendations: number;
  case_p95_seconds: number | null; estimated_cost_nano_usd: number | null;
  by_policy: Slice[]; by_service: Slice[];
};
type Comparison = {
  baseline_id: string; baseline_models: string[]; status: "ok" | "warning" | "incomparable";
  reasons: string[]; warnings: string[]; deltas: Record<string, number | null>;
};
type Feedback = {
  total: number; reasons: Record<string, number>; candidates: Record<string, number>;
  matrix: { recommendation: string; outcome: string; count: number }[];
};
type Quality = { history: Summary[]; selected: Summary | null; comparison: Comparison | null; feedback: Feedback };

const feedbackLabels: Record<string, string> = {
  ...feedbackCategories, legacy: "Historical analysis unknown", no_analysis: "No analysis at signing",
  unknown: "Recommendation unknown", approve: "Approve", pend_for_review: "Pend for review",
  manual_review: "Manual review", unclassified: "Unclassified",
};

function PhysicianFeedback({ feedback }: { feedback: Feedback }) {
  const groups = [["Feedback categories", feedback.reasons], ["Evaluation candidates", feedback.candidates]] as const;
  return <section className="panel grid min-w-0 gap-4 p-5" aria-labelledby="feedback-heading">
    <h2 id="feedback-heading">Physician feedback</h2>
    <p className="muted text-sm">Final signatures on current documents · {feedback.total} case versions. These counts can include scripted cases and reviews without a model call. Model evaluation results are reported separately.</p>
    {feedback.total > 0 ? <>
      <div className="grid gap-5 md:grid-cols-2">
        {groups.map(([title, counts]) =>
          <div key={title}>
            <h3 className="mb-2 font-medium">{title}</h3>
            <dl className="grid gap-1 text-sm">
              {Object.entries(counts).map(([name, count]) => <div key={name} className="flex justify-between gap-2">
                <dt>{feedbackLabels[name] ?? label(name)}</dt><dd className="font-medium tabular-nums">{count}</dd>
              </div>)}
            </dl>
            {!Object.keys(counts).length && <p className="muted text-sm">None recorded.</p>}
          </div>)}
      </div>
      <div className="table-overflow">
        <table aria-label="Final physician decisions">
          <thead><tr><th>Recommendation at signing</th><th>Final decision</th><th>Case versions</th></tr></thead>
          <tbody>{feedback.matrix.map(({ recommendation, outcome, count }) =>
            <tr key={recommendation + "/" + outcome}>
              <td>{feedbackLabels[recommendation] ?? label(recommendation)}</td><td>{label(outcome)}</td><td>{count}</td>
            </tr>)}</tbody>
        </table>
      </div>
    </> : <p className="muted text-sm">No final signatures recorded.</p>}
  </section>;
}

const messages: Record<string, string> = {
  dataset: "Different evaluation sets", dataset_version: "Different dataset versions",
  scoring_version: "Different scoring rules", search_mode: "Different search modes",
  search_backend: "Different search backends",
  trials: "Different trial counts", incomplete_cohort: "Case coverage is incomplete",
  runtime_errors: "Evaluation errors recorded", missing_models: "Missing model information",
  false_pends: "False holds increased", approval_recall: "Approval recall decreased",
  case_p95_seconds: "Case P95 increased by more than 20%",
  estimated_cost_nano_usd: "Estimated cost increased by more than 15%",
};

function score({ passed, total, rate }: Score) {
  return total && rate !== null ? `${(rate * 100).toFixed(1)}% (${passed}/${total})` : "N/A";
}

function quantity(value: number | null, unit: string, signed = false) {
  if (value == null) return "N/A";
  const scale = unit === "USD" ? 1e-9 : unit === "pp" ? 100 : 1;
  return (value * scale).toLocaleString("en-US", {
    maximumFractionDigits: unit === "USD" ? 9 : 2, signDisplay: signed ? "exceptZero" : "auto",
  }) + (unit ? " " + unit : "");
}

function Results({ run, comparison }: { run: Summary; comparison: Comparison | null }) {
  const delta = comparison && comparison.status !== "incomparable" ? comparison.deltas : null;
  const metrics = [
    ["Unsupported approvals", run.unsupported_approvals],
    ["False holds", run.false_pends, delta && quantity(delta.false_pends, "", true)],
    ["Approval recall", score(run.approval_recall), delta && quantity(delta.approval_recall, "pp", true)],
    ["Recommendation agreement", score(run.recommendation_agreement)],
    ["Criterion agreement", score(run.criterion_agreement)],
    ["Gold citation agreement", score(run.gold_citation_agreement)],
    ["Valid met citations", score(run.valid_met_citations)],
    ["Invalid recommendations", run.invalid_recommendations],
    ["Case P95", quantity(run.case_p95_seconds, "s"), delta && quantity(delta.case_p95_seconds, "s", true)],
    ["Estimated cost", quantity(run.estimated_cost_nano_usd, "USD"), delta && quantity(delta.estimated_cost_nano_usd, "USD", true)],
  ] as const;
  const tone = { pass: "ok", fail: "critical", not_applicable: "neutral" }[run.gate];
  return <section className="panel grid min-w-0 gap-4 p-5">
    <div className="flex flex-wrap items-center gap-3">
      <h2>{label(run.dataset)} · {run.search_mode.toUpperCase()} · {timestamp(run.evaluated_at)}</h2>
      <span className={`badge badge-${tone}`}>Gate · {label(run.gate)}</span>
    </div>
    {run.dataset === "feedback" && <p className="text-sm">Reviewed synthetic examples · Separate from the 200-case core gate.</p>}
    {run.stopped && <p className="text-sm">Stopped after {run.cases} of {run.requested_cases} cases. Metrics cover processed cases only.</p>}
    {run.complete === false && run.dataset === "core" && <p className="text-sm">Diagnostic results only. The core gate requires all 200 cases.</p>}
    <p className="break-words text-sm">{run.cases_evaluated}/{run.cases} evaluated · {run.error_count} errors · {run.models.join(", ") || "Model unknown"} · {run.fallback_cases} fallback cases</p>
    <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
      {metrics.map(([name, value, change]) => <div key={name}>
        <dt className="muted text-sm">{name}</dt>
        <dd className="break-all text-lg font-semibold tabular-nums">{value}</dd>
        {change && <dd className="muted text-sm">{change} vs baseline</dd>}
      </div>)}
    </dl>
    <p className="muted text-sm">Approval recall uses cases labeled for approval. N/A means unavailable. Changes in recall use percentage points (pp).</p>
    {comparison ? <div className="grid gap-2 border-t pt-3 text-sm">
      <p><strong>{{ ok: "No comparison warnings", warning: "Review changes", incomparable: "Runs cannot be compared" }[comparison.status]}</strong></p>
      <p className="muted break-all">Baseline {comparison.baseline_id} · {comparison.baseline_models.join(", ") || "Model unknown"}</p>
      {[...comparison.reasons, ...comparison.warnings].map(reason =>
        <p key={reason} className="text-amber-800">{messages[reason] ?? label(reason)}</p>)}
    </div> : <p className="muted text-sm">No baseline selected.</p>}
    <details className="break-all text-sm">
      <summary className="cursor-pointer font-medium">Run details</summary>
      <p>Run ID · {run.run_id}</p>
      <p>Dataset · {run.dataset_version}</p>
      <p>Configuration · {run.config_version}</p>
      <p>Search backend · {run.search_backend}</p>
      <p>Scoring · {run.scoring_version} · Trials · {run.trials}</p>
    </details>
  </section>;
}

function Breakdown({ run }: { run: Summary }) {
  const [group, setGroup] = useState("Policy version");
  const rows = group === "Policy version" ? run.by_policy : run.by_service;
  return <section className="panel min-w-0 overflow-hidden">
    <div className="flex flex-wrap items-center justify-between gap-2 p-5">
      <h2>Performance by group</h2>
      <select aria-label="Group results by" value={group} onChange={e => setGroup(e.target.value)}>
        <option>Policy version</option><option>Service code</option>
      </select>
    </div>
    {rows.length ? <div className="table-overflow">
      <table aria-label={group} className="tabular-nums">
        <thead><tr><th>{group}</th><th>Cases</th><th>Recommendation agreement</th>
          <th>Approval recall</th><th>False holds</th><th>Unsupported approvals</th></tr></thead>
        <tbody>{rows.map(row => <tr key={row.key}>
          <th scope="row">{row.key}</th><td>{row.cases}</td><td>{score(row.recommendation_agreement)}</td>
          <td>{score(row.approval_recall)}</td><td>{row.false_pends}</td><td>{row.unsupported_approvals}</td>
        </tr>)}</tbody>
      </table>
    </div> : <p className="muted p-5">No group results available.</p>}
  </section>;
}

type Job = {
  state: "idle" | "running" | "stopping" | "saving" | "stopped" | "saved" | "failed";
  job_id: string | null; local_model: string;
  settings: { dataset: string; search_mode: string };
  completed: number; total: number; run_id: string | null; external_model: string | null;
};
const jobKey = ["operations", "evaluation-job"];
const jobUrl = "/api/operations/quality/job";
const active = (job?: Job) => !!job && ["running", "stopping", "saving"].includes(job.state);

function EvaluationControls({ select }: { select: (id: string) => void }) {
  const client = useQueryClient();
  const [dataset, setDataset] = useState("core");
  const [limit, setLimit] = useState("200");
  const max = dataset === "core" ? 200 : 50;
  const count = Number(limit);
  const valid = Number.isInteger(count) && count >= 1 && count <= max;
  const job = useQuery({
    queryKey: jobKey,
    queryFn: ({ signal }) => api<Job>(jobUrl, { signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]) }),
    refetchInterval: query => active(query.state.data) ? 2000 : 15000,
  });
  const start = useMutation({
    mutationFn: (model: string | null) => api<Job>(jobUrl, {
      method: "POST", body: JSON.stringify({ confirmed_paid_model: model, dataset, case_limit: count }),
      signal: AbortSignal.timeout(15000),
    }),
    retry: false,
    onSuccess: async data => {
      await client.cancelQueries({ queryKey: jobKey });
      client.setQueryData(jobKey, data);
      select("");
    },
    onError: () => void job.refetch(),
  });
  const stop = useMutation({
    mutationFn: (id: string) => api<Job>(jobUrl + "/" + encodeURIComponent(id) + "/stop", {
      method: "POST", signal: AbortSignal.timeout(15000),
    }),
    retry: false,
    onSettled: () => job.refetch(),
  });
  const status = job.data;
  const saved = status?.run_id;
  useEffect(() => {
    if (saved) void client.invalidateQueries({ queryKey: ["operations", "quality"] });
  }, [client, saved]);
  const running = active(status);
  const model = status?.external_model;
  function run() {
    if (!status || running || start.isPending || !valid) return;
    if (model && !window.confirm(`Send ${count} synthetic ${dataset} cases to OpenAI (${model}) using BM25? Multiple calls per case may incur charges. The total depends on token usage and is unknown in advance. Accept charges and run?`)) return;
    stop.reset();
    start.mutate(model ?? null);
  }
  return <section className="panel grid gap-3 p-4" aria-label="Evaluation settings">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><strong>Evaluation settings</strong>
        <p className="muted text-sm">BM25 · {status && (model ? `OpenAI ${model} · Charges may apply` : `Local Ollama · ${status.local_model}`)}</p>
      </div>
      {running && status ? <Button variant="outline" disabled={status.state !== "running" || stop.isPending}
        onClick={() => {
          if (status.job_id && window.confirm("Stop after the current case and save processed results? Charges for requests already sent may still apply.")) stop.mutate(status.job_id);
        }}>{status.state === "saving" ? "Saving…" : status.state === "stopping" || stop.isPending ? "Stopping…" : "Stop evaluation"}</Button>
        : <Button onClick={run} disabled={!status || job.isError || !valid || start.isPending}>
          {start.isPending ? "Starting…" : "Run evaluation"}
        </Button>}
    </div>
    {running && status ? <p>{label(status.settings.dataset)} · {status.settings.search_mode.toUpperCase()} · {status.total} synthetic cases</p> :
      <fieldset disabled={start.isPending} className="flex flex-wrap items-end gap-4 text-sm">
        <label className="grid gap-1">Dataset
          <select value={dataset} onChange={e => {
            setDataset(e.target.value);
            setLimit(e.target.value === "core" ? "200" : "50");
          }}><option value="core">Core (200)</option><option value="edge">Edge (50)</option></select>
        </label>
        <label className="grid gap-1">Cases (1–{max})
          <input className="w-28 rounded-md border px-3 py-2" type="number" min={1} max={max}
            value={limit} aria-invalid={!valid} onChange={e => setLimit(e.target.value)} />
        </label>
        <p className="muted text-sm">{!valid ? `Enter a whole number from 1 to ${max}.` :
          count < max ? `First ${count} cases · Diagnostic only` : dataset === "core" ? "Full core gate" : "Edge cases · No release gate"}</p>
      </fieldset>}
    {running && status && <div role="status">
      {status.completed} / {status.total} cases · {Math.floor(status.completed * 100 / status.total)}%
      {status.state === "stopping" && " · Finishing current case…"}
      {status.state === "saving" && " · Saving results…"}
      <progress className="block w-full" aria-label="Cases processed" value={status.completed} max={status.total} />
    </div>}
    {stop.isError && status?.state === "running" && <p role="alert">Stop request failed. Check progress and try again.</p>}
    {status?.state === "stopped" && <p role="status">Stopped after {status.completed} of {status.total} cases. {saved ? "Partial results saved." : "No cases processed."}</p>}
    {saved && <p role="status">{status?.state === "saved" && "Evaluation saved. "}<button className="underline" onClick={() => select(saved)}>View results</button></p>}
    {status?.state === "failed" && <p role="alert">Evaluation failed. No result was saved. Check API logs before retrying.</p>}
    {job.isError ? <p role="alert">Status unavailable. Retrying automatically.</p> :
      start.isError && !running && <p role="alert">Could not confirm start. Check status and history before retrying.</p>}
  </section>;
}

const retrievalMetrics = [
  ["hit", "Hit@5", "Queries with at least one relevant page"],
  ["recall", "Recall@5", "Share of relevant pages found"],
  ["precision", "Precision@5", "Share of the five results that are relevant"],
  ["mrr", "MRR@5", "Mean reciprocal rank of the first relevant page"],
  ["ndcg", "nDCG@5", "Ranking quality relative to the ideal order"],
] as const;

const methods = [
  ["bm25", "BM25"], ["medcpt", "MedCPT"], ["hybrid", "Hybrid"],
  ["reranked", "Hybrid + Reranker"],
] as const;
type Scores = Record<typeof retrievalMetrics[number][0], number>;
type RetrievalComparison = {
  measured_at: string;
  methods: Record<typeof methods[number][0], Scores & { median_ms: number }>;
};
type Retrieval = Scores & { questions: number; excluded: number; comparison: RetrievalComparison | null };

function scoreText(scores: Scores, key: keyof Scores) {
  return key === "mrr" || key === "ndcg" ? scores[key].toFixed(3) : (scores[key] * 100).toFixed(1) + "%";
}

function SearchComparison({ snapshot }: { snapshot: RetrievalComparison }) {
  return <div className="grid min-w-0 gap-2 border-t pt-3">
    <h3 className="font-medium">Search method comparison</h3>
    <p className="muted text-sm">Offline CPU benchmark · {timestamp(snapshot.measured_at)} · Median time per question includes page encoding and excludes model warm-up.</p>
    <div className="table-overflow">
      <table aria-label="Search method comparison" className="w-full whitespace-nowrap text-right text-sm tabular-nums">
        <thead><tr>
          <th scope="col" className="text-left">Method</th>
          {retrievalMetrics.map(([key, name]) => <th scope="col" key={key}>{name}</th>)}
          <th scope="col">Median (ms)</th>
        </tr></thead>
        <tbody>{methods.map(([id, name]) => {
          const row = snapshot.methods[id];
          return <tr key={id}>
            <th scope="row" className="text-left font-medium">{name}</th>
            {retrievalMetrics.map(([key]) => <td key={key}>{scoreText(row, key)}</td>)}
            <td>{row.median_ms.toFixed(2)}</td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    <p className="muted text-xs">Hybrid combines BM25 and MedCPT. The reranker reorders up to six hybrid candidates before scoring the top five.</p>
  </div>;
}

function RetrievalQuality() {
  const { data, isError } = useQuery({
    queryKey: ["operations", "quality", "retrieval"],
    queryFn: ({ signal }) => api<Retrieval>("/api/operations/quality/retrieval", { signal }),
  });
  return <section className="panel grid min-w-0 gap-3 p-5" aria-label="Retrieval Quality">
    <h2 className="font-semibold">Retrieval Quality</h2>
    <p className="muted text-sm">BM25 · Top 5 pages per synthetic chart. This fixed benchmark is independent of evaluation history.</p>
    {data ? <>
      <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {retrievalMetrics.map(([key, name, description]) => <div key={key}>
          <dt className="text-sm font-medium">{name}</dt>
          <dd className="text-xl font-semibold tabular-nums">
            {scoreText(data, key)}
          </dd>
          <dd className="muted text-xs">{description}</dd>
        </div>)}
      </dl>
      <p className="muted text-sm">{data.questions} questions scored · {data.excluded} excluded without reference pages</p>
      {data.comparison ? <SearchComparison snapshot={data.comparison} />
        : <p className="muted text-sm">Search comparison unavailable for this benchmark version.</p>}
    </> : isError ? <p role="alert" className="error-panel">Could not load retrieval scores.</p>
      : <p role="status">Loading retrieval scores…</p>}
  </section>;
}

export default function AiQuality() {
  const [id, setId] = useState("");
  const query = useQuery({
    queryKey: ["operations", "quality", id],
    queryFn: ({ signal }) => api<Quality>("/api/operations/quality" + (id ? "?run_id=" + encodeURIComponent(id) : ""), {
      signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
    }),
  });
  const { selected, history = [], comparison = null } = query.data ?? {};
  return <div className="grid min-w-0 gap-4">
    <RetrievalQuality />
    <DeepEvalPanel />
    <EvaluationControls select={setId} />
    <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
      <label className="flex min-w-0 flex-wrap items-center gap-2 text-sm font-medium">Evaluation history
        <select className="max-w-full" value={id} onChange={e => setId(e.target.value)}>
          <option value="">Latest evaluation</option>
          {id && !history.some(run => run.run_id === id) && <option value={id}>{id}</option>}
          {history.map(run => <option key={run.run_id} value={run.run_id}>
            {timestamp(run.evaluated_at)} · {run.dataset} · {run.search_mode} · {run.stopped ? `Stopped ${run.cases}/${run.requested_cases}` : label(run.gate)} · {run.run_id.slice(0, 8)}
          </option>)}
        </select>
      </label>
      <Button variant="outline" onClick={() => void query.refetch()} disabled={query.isFetching}>
        <RefreshCw size={16} /> Refresh
      </Button>
    </div>
    {query.isError || query.isPaused ? <p className="error-panel" role="alert">
      Evaluation history unavailable. {query.isPaused ? "Check your connection." : errorText(query.error)}
    </p> : !query.data ? <p role="status" className="panel blank">Loading evaluations…</p> :
      !selected ? <p role="status" className="panel blank">{id ? "Selected evaluation unavailable." : "No evaluations imported yet."}</p> :
      <><Results run={selected} comparison={comparison} /><Breakdown run={selected} /></>}
    {!query.isError && !query.isPaused && query.data?.feedback && <PhysicianFeedback feedback={query.data.feedback} />}
  </div>;
}
