"use client";

import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Pagination from "@/components/molecules/pagination";
import { Button } from "@/components/ui/button";
import { label, timestamp } from "@/lib/presentation";
import { api } from "@/services/api";

type Run = {
  id: string; started_at: string; state: "running" | "saved" | "failed";
  completed: number; total: number; criteria: number; generator: string; judge: string;
  means: Record<string, number>; error: string | null;
  score_counts?: Record<string, number[]> | null;
};
type Overview = {
  generator: string; judge: string | null; blocked: string | null; history: Run[];
  active: Run | null; page: number; page_size: number; total: number;
};
type Request = { case_limit: number; confirmed_generator: string; confirmed_judge: string };
const url = "/api/operations/quality/deepeval";
const queryKey = ["operations", "deepeval"];
const metrics = [
  ["faithfulness", "Faithfulness"], ["contextual_precision", "Contextual precision"],
  ["contextual_recall", "Contextual recall"], ["answer_relevancy", "Answer relevancy"],
  ["contextual_relevancy", "Contextual relevancy"],
] as const;

function RunDetails({ run }: { run: Run }) {
  const partial = run.state === "failed" && run.completed > 0 && run.criteria > 0;
  const [thresholds, setThresholds] = useState<Record<string, string>>({});
  return <div className="grid min-w-0 gap-3">
    <p className="break-words text-sm">
      {timestamp(run.started_at)} · {run.completed}/{run.total} cases · {run.criteria} criteria
      {" · Review: "}{run.generator} · Judge: {run.judge}
    </p>
    {run.state === "failed" && <p role="alert" className="error-panel">
      DeepEval failed. {run.error} Charges may apply to completed requests.
    </p>}
    {partial && <p className="text-sm font-medium">
      Partial results · Only the {run.completed} completed cases are included. A new run starts from case 1.
    </p>}
    {(run.state === "saved" || partial) && <>
      <div className="table-overflow">
        <table aria-label="DeepEval criterion scores" className="w-full whitespace-nowrap text-sm tabular-nums">
          <thead><tr>
            {["Metric", "Average", "Threshold (%)", "Pass rate", "Passed", "Below threshold"].map(
              title => <th scope="col" key={title}>{title}</th>)}
          </tr></thead>
          <tbody>{metrics.map(([key, title]) => {
            const bins = run.score_counts?.[key];
            const value = thresholds[key] ?? "50";
            const cutoff = Number(value);
            const valid = value !== "" && Number.isInteger(cutoff) && cutoff >= 0 && cutoff <= 100;
            const passed = bins && valid && run.criteria > 0
              ? bins.slice(cutoff).reduce((sum, count) => sum + count, 0) : null;
            return <tr key={key}>
              <th scope="row">{title}</th>
              <td>{Number.isFinite(run.means[key]) ? (100 * run.means[key]).toFixed(1) + "%" : "N/A"}</td>
              <td>{bins ? <>
                <input type="number" min={0} max={100} step={1} required aria-label={title + " threshold (%)"}
                  className="w-20 rounded-md border px-2 py-1" value={value} aria-invalid={!valid}
                  onChange={event => setThresholds({ ...thresholds, [key]: event.target.value })} />
                {!valid && <span role="alert"> Enter a whole number from 0 to 100.</span>}
              </> : "—"}</td>
              <td>{passed === null ? "—" : (100 * passed / run.criteria).toFixed(1) + "%"}</td>
              <td>{passed ?? "—"}</td>
              <td>{passed === null ? "—" : run.criteria - passed}</td>
            </tr>;
          })}</tbody>
        </table>
      </div>
      {run.score_counts ? <p className="muted text-sm">Each criterion passes at or above the threshold.
        Adjust the 50% defaults for this view without rerunning the judge.</p>
        : <p className="muted text-sm">This run saved averages only. Pass counts and rates are unavailable.</p>}
      <p className="muted text-sm">Contextual relevancy measures how much of the retrieved information relates to the question. N/A means the metric was not scored in this run.</p>
      <p className="muted text-sm">Scores are averages across criteria. These diagnostics do not affect the release gate.</p>
    </>}
  </div>;
}

export default function DeepEvalPanel() {
  const client = useQueryClient();
  const [limit, setLimit] = useState("1");
  const [id, setId] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [confirmation, setConfirmation] = useState<Request | null>(null);
  const query = useQuery({
    queryKey: [...queryKey, page, pageSize],
    queryFn: ({ signal }) => api<Overview>(`${url}?page=${page}&page_size=${pageSize}`, {
      signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
    }),
    placeholderData: keepPreviousData,
    refetchInterval: q => q.state.data?.active ? 2000 : 15000,
  });
  const start = useMutation({
    mutationFn: (request: Request) => api<Run>(url, {
      method: "POST", body: JSON.stringify(request), signal: AbortSignal.timeout(15000),
    }),
    retry: false,
    onSuccess: async run => {
      await client.cancelQueries({ queryKey });
      client.setQueryData<Overview>([...queryKey, 1, pageSize], old => old && {
        ...old, active: run, total: old.total + Number(!old.history.some(other => other.id === run.id)),
        history: [run, ...old.history.filter(other => other.id !== run.id)].slice(0, pageSize),
      });
      setPage(1);
      setId("");
    },
    onSettled: () => client.invalidateQueries({ queryKey }),
  });
  const { generator, judge, blocked, active, history = [] } = query.data ?? {};
  const selected = id ? history.find(run => run.id === id) : history[0];
  const count = Number(limit);
  const valid = Number.isInteger(count) && count >= 1 && count <= 200;
  const request = valid && generator && judge && !blocked && !query.isError && !query.isPaused && !query.isPlaceholderData
    ? { case_limit: count, confirmed_generator: generator, confirmed_judge: judge } : null;
  const confirming = request && confirmation?.case_limit === count &&
    confirmation.confirmed_generator === generator && confirmation.confirmed_judge === judge;

  return <section aria-label="DeepEval" className="panel grid min-w-0 gap-4 p-5">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div><h2>DeepEval · RAG quality</h2>
        <p className="muted text-sm">Synthetic Core · BM25 + MedCPT · Cross-encoder reranking</p>
      </div>
      <Button variant="outline" disabled={query.isFetching} onClick={() => void query.refetch()}>Refresh DeepEval</Button>
    </div>
    {query.isError || query.isPaused ? <p role="alert">DeepEval status unavailable. Refresh to check progress before retrying.</p>
      : !query.data ? <p role="status">Loading DeepEval…</p> : null}
    {active ? <div role="status">
      Evaluating · {active.completed} / {active.total} cases · {Math.floor(100 * active.completed / active.total)}%
      <progress aria-label="DeepEval cases processed" className="block w-full" value={active.completed} max={active.total} />
    </div> : query.data && <>
      <div className="flex flex-wrap items-end gap-3 text-sm">
        <label className="grid gap-1">Core cases (1–200)
          <input type="number" className="w-28 rounded-md border px-3 py-2" min={1} max={200}
            disabled={start.isPending} value={limit} aria-invalid={!valid}
            onChange={event => { setLimit(event.target.value); setConfirmation(null); }} />
        </label>
        {!confirming && <Button disabled={!request || start.isPending} onClick={() => setConfirmation(request)}>
          {start.isPending ? "Starting…" : "Run DeepEval"}
        </Button>}
        {!valid && <p role="alert">Enter a whole number from 1 to 200.</p>}
      </div>
      {blocked && <p role="status" className="text-sm">DeepEval unavailable. {blocked}</p>}
      {confirming && <div className="grid gap-3 rounded-md border p-3 text-sm">
        <p>Send masked synthetic data from {count} Core {count === 1 ? "case" : "cases"} to OpenAI for review
          {" "}({generator}) and scoring ({judge})? Both steps can incur multiple charges per case.
          The five metrics include additional judge calls for contextual relevancy. Total cost depends on token usage.</p>
        <div className="flex flex-wrap gap-2">
          <Button disabled={start.isPending} onClick={() => {
            setConfirmation(null);
            start.mutate(request);
          }}>Accept charges and run</Button>
          <Button variant="outline" onClick={() => setConfirmation(null)}>Cancel</Button>
        </div>
      </div>}
    </>}
    {start.isError && !active && <p role="alert">Could not confirm launch. Check DeepEval history before retrying.</p>}
    {query.data && history.length ? <div className="grid min-w-0 gap-3 border-t pt-3" aria-busy={query.isPlaceholderData}>
      <label className="flex min-w-0 flex-wrap items-center gap-2 text-sm font-medium">DeepEval history
        <select className="max-w-full" disabled={query.isPlaceholderData}
          value={id || (query.data.page === 1 ? "" : history[0].id)} onChange={event => setId(event.target.value)}>
          {query.data.page === 1 && <option value="">Latest DeepEval run</option>}
          {id && !selected && <option value={id}>Selected run unavailable</option>}
          {history.map(run => <option key={run.id} value={run.id}>
            {timestamp(run.started_at)} · {label(run.state)} · {run.completed}/{run.total} · {run.id.slice(0, 8)}
          </option>)}
        </select>
      </label>
      <Pagination label="DeepEval pages" page={query.data.page} pageSize={query.data.page_size}
        total={query.data.total} disabled={query.isPlaceholderData || start.isPending}
        onPageChange={next => { setPage(next); setId(""); }}
        onPageSizeChange={size => { setPageSize(size); setPage(1); setId(""); }} />
      {selected && <RunDetails key={selected.id} run={selected} />}
    </div> : query.data && <p className="muted text-sm">No DeepEval runs yet.</p>}
  </section>;
}
