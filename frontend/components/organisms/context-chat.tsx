"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent, type ReactNode } from "react";
import Icon from "@/components/atoms/icon";
import { AnswerMode, CopilotQuestion } from "@/components/molecules/copilot-fields";
import { closedStatuses, deadline, errorText, label, remaining, timestamp } from "@/lib/presentation";
import { api, post } from "@/services/api";
import type { PolicyRecord, PolicySummary } from "@/types/policy";
import type { ReviewCase, WorkspaceAnswer } from "@/types/workbench";
import { useWorkbenchSession } from "./workbench";

function Chat({ scope, policyId, description, prompts, fallback }: {
  scope: "queue" | "library" | "policy" | "operations";
  policyId?: string;
  description: string;
  prompts: string[];
  fallback: (question: string) => ReactNode;
}) {
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [history, setHistory] = useState<{ question: string; response: WorkspaceAnswer; result: ReactNode }[]>([]);

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = question.trim();
    if (!text || pending) return;
    setPending(true);
    setNotice("");
    try {
      const response = await post<WorkspaceAnswer>("/api/copilot", {
        scope, policy_id: policyId, question: text, previous: history.at(-1)?.response.context || undefined,
      });
      const result = response.mode === "fallback" ? fallback(text) : response.answer;
      setHistory(turns => [...turns, { question: text, response, result }]);
      setQuestion("");
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setPending(false);
    }
  }

  return <section className="detail-panel copilot">
    <p className="muted text-sm">{description}</p>
    <div className="exchanges" role="log" aria-live="polite">
      {history.map(({ question, response, result }, index) => <article className="exchange" key={index}>
        <p className="exchange-question">{question}</p>
        <AnswerMode mode={response.mode} provider={response.provider} />
        <div className="exchange-answer">
          {result}
          {response.mode === "agent" && response.links.length > 0 && (
            <ul className="mt-2 grid gap-2">
              {response.links.map(({ id, label }) => <li key={id}>
                <Link className="case-link" href={`/${scope === "queue" ? "cases" : "policies"}/${encodeURIComponent(id)}`}>{label}</Link>
              </li>)}
            </ul>
          )}
        </div>
      </article>)}
    </div>
    <p className="muted mb-1 text-sm">Suggested questions</p>
    <div className="prompt-options">
      {prompts.map(prompt => <button type="button" key={prompt} disabled={pending} onClick={() => setQuestion(prompt)}>{prompt}</button>)}
    </div>
    <form className="stack" onSubmit={ask}>
      <CopilotQuestion question={question} setQuestion={setQuestion} pending={pending} />
      {notice && <p className="error-panel" role="alert">{notice}</p>}
      <button className="button primary" disabled={pending || !question.trim()}>{pending ? "Checking records…" : "Ask copilot"} <Icon name="arrow" /></button>
    </form>
  </section>;
}

function queueAnswer(cases: ReviewCase[], question: string) {
  if (!/priorit|first|next|risk|due|deadline|expedit|urgent|open|queue|soon/i.test(question)) {
    return "Ask about open cases, expedited reviews or upcoming deadlines.";
  }
  const now = Date.now();
  const expedited = /expedit|urgent/i.test(question);
  const overdue = /overdue/i.test(question);
  const upcoming = /(?:next|within)\s+24|due soon/i.test(question);
  const atRisk = /risk|24|soon/i.test(question);
  const rows = cases.filter(item => {
    if (closedStatuses.has(item.status)) return false;
    if (expedited && item.urgency !== "expedited" && item.urgency !== "urgent") return false;
    const due = deadline(item.due_at);
    if (overdue) return due <= now;
    if (upcoming && due <= now) return false;
    return !atRisk || due <= now + 86_400_000;
  }).sort((a, b) => deadline(a.due_at) - deadline(b.due_at));
  if (!rows.length) return "No open cases match that request.";
  return <>
    {rows.length} open {expedited && "expedited "}{rows.length === 1 ? "case" : "cases"}
    {overdue ? " overdue" : upcoming ? " due within 24 hours" : atRisk ? " overdue or due within 24 hours" : ""}. Earliest deadlines first{rows.length > 5 ? " (first 5)" : ""}.
    <ol className="mt-2 grid gap-2">{rows.slice(0, 5).map(item => <li key={item.id}>
      <Link className="case-link" href={`/cases/${encodeURIComponent(item.id)}`}>{item.external_id || item.id}</Link>
      {" · "}{remaining(item.due_at, now)} · {label(item.status)}
    </li>)}</ol>
  </>;
}

function libraryAnswer(policies: PolicySummary[], question: string) {
  const terms = question.toLowerCase().replace(/\b(find|show|list|me|which|what|are|all|the|policies|policy|for|about|on|in|is|code|service|plan|with)\b|[?,]/g, " ").trim().split(/\s+/);
  const matches = policies.filter(({ definition: d, filename, status }) => {
    const index = [d.title, filename, d.policy_id, d.plan_id, d.service_type, ...d.service_codes, status].join(" ").toLowerCase();
    return terms.every(term => /^(draft|published|retired|failed|pending|extracting)$/.test(term)
      ? status === term : index.includes(term));
  });
  if (!matches.length) return "No matches. Try a title keyword, plan ID or service code.";
  return <>
    {matches.length} {matches.length === 1 ? "match" : "matches"}{matches.length > 5 && " (first 5)"}.
    <ul className="mt-2 grid gap-2">{matches.slice(0, 5).map(({ id, definition, filename, status }) => <li key={id}>
      <Link className="case-link" href={`/policies/${encodeURIComponent(id)}`}>{definition.title || filename}</Link> · {label(status)}
    </li>)}</ul>
  </>;
}

function policyAnswer({ definition: d, status }: PolicyRecord, question: string) {
  const prefix = `${label(status)} · ${d.policy_id} ${d.version}\n`;
  if (/criteria|require|document|evidence/i.test(question)) {
    return prefix + (d.criteria.slice(0, 5).map(c =>
      `p. ${c.page} · ${c.text}${c.required_documents.length ? "\nDocuments: " + c.required_documents.join(", ") : ""}`
    ).join("\n\n") || "No criteria recorded.") + (d.criteria.length > 5 ? "\nSee the policy for the remaining criteria." : "");
  }
  if (/limit|exclu/i.test(question)) return prefix + (d.limitations || "No limitations recorded.");
  if (/scope|appl|cover|plan|code|effective|summar/i.test(question)) {
    return prefix + `Plan: ${d.plan_id || "—"} · Effective: ${d.effective_date || "—"}\nService codes: ${d.service_codes.join(", ") || "—"}\n${d.scope}`;
  }
  return "Ask about coverage, criteria or limitations in this policy.";
}

type Metrics = {
  generated_at: string;
  overdue: number;
  due_24h: number;
  needs_review: number;
  jobs: { queued: number; running: number; failed: number };
  trend: number[];
};

function operationsAnswer(data: Metrics, question: string) {
  const { jobs, trend } = data;
  const asOf = `As of ${timestamp(data.generated_at)}\n`;
  if (/trend|complet|volume|throughput/i.test(question)) {
    const total = (counts: number[]) => counts.reduce((sum, n) => sum + n, 0);
    return asOf + `${total(trend)} analyses completed in 24 hours. The latest 12 hours accounted for ${total(trend.slice(-12))}, compared with ${total(trend.slice(0, 12))} in the preceding 12 hours.`;
  }
  if (/backlog|risk|queue|due|job|review|fail|stuck/i.test(question)) {
    return asOf + `Overdue: ${data.overdue} · Due within 24 hours: ${data.due_24h} · Needs review: ${data.needs_review}\nAnalysis jobs: ${jobs.queued} queued, ${jobs.running} running, ${jobs.failed} failed across all time.`;
  }
  return "Ask about the current backlog or the analysis completion trend.";
}

export default function ContextChat({ pathname, open }: { pathname: string; open: boolean }) {
  const { account } = useWorkbenchSession();
  const id = pathname.startsWith("/policies/") ? decodeURIComponent(pathname.slice(10)) : "";
  // Observe page queries. The queue can display an inbox instead, so load the full queue if needed.
  const queue = useQuery({
    queryKey: ["cases", account, false],
    queryFn: ({ signal }) => api<{ cases: ReviewCase[] }>("/api/cases", { signal }),
    enabled: open && pathname === "/",
    staleTime: 15_000,
    refetchInterval: 15_000,
  });
  const library = useQuery<{ policies: PolicySummary[] }>({ queryKey: ["policies"], enabled: false });
  const policy = useQuery<PolicyRecord>({ queryKey: ["policies", id], enabled: false });
  const operations = useQuery<Metrics>({ queryKey: ["operations"], enabled: false });
  const current = pathname === "/" ? queue : pathname === "/operations" ? operations : id ? policy : library;
  if (current.isError) return <p role="alert">Page data unavailable. Retry loading the page.</p>;
  if (queue.data && pathname === "/") return <Chat scope="queue" description="All cases available to you, regardless of table filters."
    prompts={["Which cases should I review first?", "Which cases are overdue?", "Which expedited cases are at risk?"]}
    fallback={q => queueAnswer(queue.data.cases, q)} />;
  if (operations.data && pathname === "/operations") return <Chat scope="operations" description="Operations dashboard"
    prompts={["What is the current backlog?", "How is analysis volume trending?"]}
    fallback={q => operationsAnswer(operations.data, q)} />;
  if (policy.data && id) return <Chat key={policy.data.revision} scope="policy" policyId={id} description={policy.data.definition.title || policy.data.filename}
    prompts={["What does this policy cover?", "What are the criteria?", "What limitations apply?"]}
    fallback={q => policyAnswer(policy.data, q)} />;
  if (library.data && pathname === "/policies") return <Chat scope="library" description="Search by title, plan ID, status or service code."
    prompts={["Show published policies", "List draft policies"]}
    fallback={q => libraryAnswer(library.data.policies, q)} />;
  return <p role="status">Loading page data…</p>;
}
