"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { errorText, label } from "@/lib/presentation";
import { api, ApiError, casePath, post } from "@/services/api";
import { feedbackCategories, type ReviewCase } from "@/types/workbench";

type Fixture = {
  case_id: string; digest: string; plan_id: string; policy_id: string; service_code: string;
  expected_recommendation: string;
  expected_criteria: {
    criterion_id: string; result: string;
    citation: { page: number; excerpt: string; path: string } | null;
  }[];
};
type Review = {
  candidate: {
    decision_id: string; feedback_code: keyof typeof feedbackCategories;
    status: "pending" | "selected" | "dismissed" | "accepted"; synthetic_id: string | null;
  } | null;
  fixtures: Fixture[];
};
type Update = { status: "selected" | "dismissed" } | { status: "accepted"; synthetic_id: string; fixture_digest: string };

function ExampleReview({ fixtures, accept }: { fixtures: Fixture[]; accept: (example: Fixture) => void }) {
  const [id, setId] = useState("");
  const selected = fixtures.find(item => item.case_id === id);
  if (!fixtures.length) return <p>No matching synthetic examples are available for this plan and service.</p>;
  return <div className="grid gap-3">
    <label className="grid gap-1 font-medium">Synthetic example
      <select className="min-w-0" value={selected?.case_id ?? ""} onChange={event => setId(event.target.value)}>
        <option value="">Select an example</option>
        {fixtures.map(item => <option key={item.case_id} value={item.case_id}>{item.case_id}</option>)}
      </select>
    </label>
    {selected && <form key={selected.digest} className="grid gap-3" onSubmit={event => {
      event.preventDefault();
      accept(selected);
    }}>
      <p>{selected.plan_id} · {selected.service_code} · {selected.policy_id} · Expected recommendation · {label(selected.expected_recommendation)}</p>
      <ul className="grid gap-2">
        {selected.expected_criteria.map(({ criterion_id, result, citation }) => <li key={criterion_id} className="border-t pt-2">
          <strong>{criterion_id} · {label(result)}</strong>
          {citation ? <><blockquote>“{citation.excerpt}”</blockquote>
            <p className="muted">{citation.path} · Page {citation.page}</p></> : <p>No citation</p>}
        </li>)}
      </ul>
      <label className="flex items-center gap-2"><input type="checkbox" required />
        I reviewed the synthetic example, criteria and evidence and approve its use in regression testing.
      </label>
      <button className="button primary justify-self-start" type="submit">Accept example</button>
    </form>}
  </div>;
}

export default function EvaluationCandidate({ entry, account }: { entry: ReviewCase; account: string }) {
  const client = useQueryClient();
  const key = ["feedback", account, entry.id, entry.document_version];
  const path = casePath(entry.id) + "/feedback";
  const query = useQuery({ queryKey: key, queryFn: ({ signal }) => api<Review>(path, { signal }) });
  const candidate = query.data?.candidate;
  const mutation = useMutation({
    mutationFn: ({ id, update }: { id: string; update: Update }) =>
      post<Review>(path + "/" + encodeURIComponent(id), { document_version: entry.document_version, ...update }),
    onMutate: () => client.cancelQueries({ queryKey: key }),
    onSuccess: result => client.setQueryData(key, result),
    onError: error => {
      if (error instanceof ApiError && error.status === 409) {
        void query.refetch();
        void client.invalidateQueries({ queryKey: ["case", account, entry.id] });
      }
    },
  });
  if (query.isError) return <div role="alert" className="error-panel">
    Evaluation candidate unavailable. {errorText(query.error)} <button type="button" className="button" onClick={() => void query.refetch()}>Retry</button>
  </div>;
  if (!query.data || !candidate) return null;
  const update = (change: Update) => mutation.mutate({ id: candidate.decision_id, update: change });
  return <section className="panel detail-panel mb-4 grid gap-3 break-words text-sm" aria-labelledby="evaluation-heading">
    <div className="section-heading">
      <h2 id="evaluation-heading">Evaluation candidate</h2>
      <span className="badge badge-neutral">{label(candidate.status)}</span>
    </div>
    <p>{feedbackCategories[candidate.feedback_code]} · The signed decision stays unchanged.</p>
    {candidate.status === "accepted" && <p role="status">Accepted example · {candidate.synthetic_id}</p>}
    {mutation.isError && <p role="alert" className="error-panel">
      {mutation.error instanceof ApiError && mutation.error.status === 409
        ? "The candidate or example changed. Check the latest details before trying again." : errorText(mutation.error)}
    </p>}
    {(candidate.status === "pending" || candidate.status === "selected") &&
      <fieldset disabled={mutation.isPending || query.isFetching} className="grid min-w-0 gap-3">
        {candidate.status === "selected" && <ExampleReview fixtures={query.data.fixtures}
          accept={item => update({ status: "accepted", synthetic_id: item.case_id, fixture_digest: item.digest })} />}
        <div className="button-row">
          {candidate.status === "pending" &&
            <button className="button primary" type="button" onClick={() => update({ status: "selected" })}>Select for evaluation</button>}
          <button type="button" className="button" onClick={() => {
            if (window.confirm("Dismiss this candidate permanently? The signed decision stays unchanged.")) update({ status: "dismissed" });
          }}>Dismiss candidate</button>
        </div>
      </fieldset>}
  </section>;
}
