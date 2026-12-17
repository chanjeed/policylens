"use client";

import { skipToken, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import Icon from "@/components/atoms/icon";
import { AnswerMode, copilotNotice, CopilotQuestion } from "@/components/molecules/copilot-fields";
import { errorText } from "@/lib/presentation";
import { useCopilotStream } from "@/hooks/use-copilot-stream";
import type { PolicyRecord } from "@/types/policy";
import type { WorkspaceAnswer } from "@/types/workbench";

type ChatProps = {
  scope: "queue" | "library" | "policy" | "operations";
  policyId?: string;
  description: string;
  prompts: string[];
};

function Chat({ scope, policyId, description, prompts }: ChatProps) {
  const stream = useCopilotStream(scope + policyId);
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [history, setHistory] = useState<{ question: string; response: WorkspaceAnswer }[]>([]);

  const latest = history.at(-1)?.response;
  const suggestions = scope === "queue" && latest?.context ? ["Only expedited ones", "How many?", ...prompts] : prompts;
  const log = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (scope === "queue") log.current?.lastElementChild?.scrollIntoView({ block: "start" });
  }, [history, scope]);

  async function ask(nextPage = false) {
    const text = nextPage ? "Next page" : question.trim();
    if (!text || pending) return;
    setPending(true);
    setNotice("");
    try {
      const response = await stream.ask<WorkspaceAnswer>("/api/copilot", {
        scope, policy_id: policyId, question: text, previous: latest?.context || undefined,
        next_page: nextPage || undefined,
        timezone: scope === "queue" ? Intl.DateTimeFormat().resolvedOptions().timeZone : undefined,
      });
      if (!response) return;
      const issue = copilotNotice(response);
      if (issue) {
        setNotice(issue);
        return;
      }
      setHistory(turns => [...turns, { question: text, response }]);
      if (!nextPage) setQuestion("");
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setPending(false);
    }
  }

  return <section className="detail-panel copilot">
    {!latest && <h3 className="mb-1 text-lg font-semibold">How can I help?</h3>}
    <p className="muted text-sm">{description}</p>
    <div ref={log} className="exchanges" role="log" aria-live="polite">
      {history.map(({ question, response }, index) => <article className="exchange scroll-mt-16" key={index}>
        <p className="exchange-question">{question}</p>
        <AnswerMode mode={response.mode} provider={response.provider} fallback_reason={response.fallback_reason} />
        <div className="exchange-answer">
          {response.answer}
          {response.links.length > 0 && (
            <ul className="mt-2 grid gap-2">
              {response.links.map(({ id, label }) => <li key={id}>
                <Link className={scope === "queue" ? "flex items-center gap-2 rounded-md border border-slate-200 p-2 hover:bg-slate-50" : "case-link"}
                  href={`/${scope === "queue" ? "cases" : "policies"}/${encodeURIComponent(id)}`}>
                  {label}
                  {scope === "queue" && <Icon name="arrow" className="ml-auto shrink-0" />}
                </Link>
              </li>)}
            </ul>
          )}
        </div>
      </article>)}
    </div>
    {scope === "queue" && latest && <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      {latest.more && latest.context && (
        <button type="button" className="button" disabled={pending} onClick={() => void ask(true)}>Next page <Icon name="arrow" /></button>
      )}
      <button type="button" className="button" disabled={pending} onClick={() => {
        setHistory([]);
        setQuestion("");
        setNotice("");
      }}>New conversation</button>
    </div>}
    <p className="sr-only">Suggested questions</p>
    <div className="prompt-options">
      {suggestions.map(prompt => <button type="button" key={prompt} disabled={pending} onClick={() => setQuestion(prompt)}>{prompt}</button>)}
    </div>
    <form className="stack" onSubmit={event => { event.preventDefault(); void ask(); }}>
      {stream.progress}
      <CopilotQuestion question={question} setQuestion={setQuestion} pending={pending} />
      {notice && <p className="error-panel" role="alert">{notice}</p>}
      <button className="button primary" disabled={pending || !question.trim()}>{pending ? "Checking records…" : "Ask copilot"} <Icon name="arrow" /></button>
    </form>
  </section>;
}

export default function ContextChat({ pathname }: { pathname: string }) {
  const id = pathname.startsWith("/policies/") ? decodeURIComponent(pathname.slice(10)) : "";
  const policy = useQuery<PolicyRecord>({ queryKey: ["policies", id], queryFn: skipToken });
  if (pathname === "/") return <Chat scope="queue" description="Search all cases you can access, regardless of table filters."
    prompts={["Which cases have 6d left before deadline?", "Count cases by status",
      "Which cases should I review first?", "Which cases are overdue?", "Which expedited cases are at risk?"]} />;
  if (pathname === "/operations") return <Chat scope="operations" description="Operations dashboard"
    prompts={["What is the current backlog?", "How is analysis volume trending?"]} />;
  if (pathname === "/policies") return <Chat scope="library" description="Search by title, plan ID, status or service code."
    prompts={["Show published policies", "List draft policies"]} />;
  if (policy.isError) return <p role="alert">Page data unavailable. Retry loading the page.</p>;
  if (policy.data && id) return <Chat key={policy.data.revision} scope="policy" policyId={id} description={policy.data.definition.title || policy.data.filename}
    prompts={["What does this policy cover?", "What are the criteria?", "What limitations apply?"]} />;
  return <p role="status">Loading page data…</p>;
}
