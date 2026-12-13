"use client";

import { useRef, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { errorText, timestamp } from "@/lib/presentation";
import { casePath, post } from "@/services/api";
import type { InformationRequest, RequestSuggestion, ReviewCase } from "@/types/workbench";
import { useWorkbenchSession } from "./workbench";

function Exchange({ item }: { item: InformationRequest }) {
  return (
    <div className="space-y-2">
      <p className="muted">Sent {timestamp(item.sent_at)}{item.sent_by && ` by ${item.sent_by}`}</p>
      {item.message ? <p className="whitespace-pre-wrap">{item.message}</p>
        : <p className="muted">Message content is hidden from intake staff.</p>}
      <p className={!item.answered_at && Date.parse(item.due_at) < Date.now() ? "deadline-risk" : ""}>
        <strong>Response due</strong> · {timestamp(item.due_at)} · {item.requires_pdf ? "PDF required" : "PDF optional"}
      </p>
      {item.answered_at && (
        <div className="mt-3 rounded-lg bg-slate-50 p-3">
          <strong>Response received</strong> · {timestamp(item.answered_at)}
          {item.response && <p className="mt-1 whitespace-pre-wrap">{item.response}</p>}
          {item.pdf_received && <p>Supporting PDF received · Version {item.document_version + 1}</p>}
        </div>
      )}
    </div>
  );
}

export function RequestHistory({ entry }: { entry: ReviewCase }) {
  const sent = entry.information_requests?.filter(item => item.sent_at) ?? [];
  if (!sent.length) return null;
  return (
    <section className="panel detail-panel" aria-label="Request history">
      <div className="section-heading"><h2>Request history</h2></div>
      <ol className="divide-y divide-slate-200">
        {sent.map(item => <li key={item.id} className="py-3"><Exchange item={item} /></li>)}
      </ol>
    </section>
  );
}

function utcInput(value: number) {
  return new Date(value).toISOString().slice(0, 16);
}

function Source({ item }: { item: RequestSuggestion }) {
  const source = item.source === "analysis" ? "AI-assisted analysis"
    : item.source === "policy" ? "Policy template"
    : item.kind === "administrative" ? "Administrative template" : null;
  return <span className="muted block">{[source, item.policy_id].filter(Boolean).join(" · ")}
    {item.policy_page && ` · p. ${item.policy_page}`}{item.criterion_id && ` · ${item.criterion_id}`}
  </span>;
}

function suggestedMessage(items: RequestSuggestion[]) {
  return items.map(item => item.message).join("\n");
}

function Suggestions({ items, onCreate, append = false }: {
  items: RequestSuggestion[];
  onCreate: (selected: RequestSuggestion[]) => void;
  append?: boolean;
}) {
  const [checked, setChecked] = useState<string[]>([]);
  const choices = items.filter(item => item.kind !== "internal" && item.message);
  const checks = items.filter(item => item.kind === "internal");
  const selected = choices.filter(item => checked.includes(item.message));
  const preview = suggestedMessage(selected);
  return (
    <form className="stack mt-3" onSubmit={event => {
      event.preventDefault();
      if (!append && preview.length > 2000) {
        toast.error("Select fewer items. The message limit is 2,000 characters.");
        return;
      }
      onCreate(selected);
      setChecked([]);
    }}>
      {checks.length > 0 && <div className="notice">
        <strong>Verify internally</strong>
        <ul>{checks.map(item => <li key={item.criterion_id ?? item.label}>{item.label}<Source item={item} /></li>)}</ul>
      </div>}
      {choices.length > 0 ? <fieldset className="stack">
        <legend className="font-semibold">Suggested items</legend>
        <p className="muted">Check the submission first. Select only information you still need.</p>
        {choices.map(item => (
          <label className="flex items-start gap-2" key={item.message}>
            <input className="mt-1" type="checkbox" name="suggestion" value={item.message}
              checked={checked.includes(item.message)}
              onChange={event => setChecked(event.target.checked
                ? [...checked, item.message] : checked.filter(value => value !== item.message))} />
            <span>{item.label}<Source item={item} /></span>
          </label>
        ))}
        <section aria-label="Suggested message" aria-live="polite" className="space-y-1 rounded-lg bg-slate-50 p-3">
          <strong>{preview ? "Selected wording" : `Example wording · ${choices[0].label}`}</strong>
          <p className="whitespace-pre-wrap">{preview || choices[0].message}</p>
          {!preview && <p className="muted">{append
            ? "Select items to add their wording to the saved draft."
            : "With no items selected, Create draft opens a blank message."}</p>}
        </section>
      </fieldset> : <p className="muted">
        {checks.length ? "Only internal checks are suggested. They stay out of the provider message."
          : "No items were suggested for this submission."}
        {!append && " If you verify a gap, create a blank draft and describe what is missing."}
      </p>}
      {(!append || choices.length > 0) && <button className="button" type="submit" disabled={append && !selected.length}>
        {append ? "Add selected items" : "Create draft"}
      </button>}
    </form>
  );
}

export default function RequestPanel({ entry }: { entry: ReviewCase }) {
  const { role, account } = useWorkbenchSession();
  const client = useQueryClient();
  const [selection, setSelection] = useState<RequestSuggestion[] | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const message = useRef<HTMLTextAreaElement>(null);
  const pdf = useRef<HTMLInputElement>(null);
  const path = casePath(entry.id) + "/information-requests";
  const latest = entry.information_requests?.[0];
  const draft = latest && !latest.sent_at ? latest : null;
  const waiting = entry.status === "pended_info" && latest?.sent_at && !latest.answered_at;
  const attachments = entry.information_request_fields?.includes("attachments");
  const reviewer = role === "nurse" || role === "physician";
  const mutation = useMutation({
    mutationFn: ({ url, data }: { url: string; data: FormData | Record<string, unknown> }) => post<ReviewCase>(url, data),
    onSuccess: (result, { data }) => {
      client.setQueryData(["case", account, entry.id], result);
      void client.invalidateQueries({ queryKey: ["cases"] });
      setSelection(null);
      setConfirmed(false);
      toast.success(data instanceof FormData ? "Response submitted. Review has resumed." : data.action === "send"
        ? "Information request sent to the provider." : "Draft saved for clinical review.");
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (waiting && latest) {
      const file = data.get("file");
      if (!(file instanceof File) || !file.name) data.delete("file");
      mutation.mutate({ url: path + "/" + latest.id + "/responses", data });
    } else {
      const send = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "send";
      if (send && (!reviewer || !confirmed)) return;
      mutation.mutate({ url: path, data: {
        action: send ? "send" : "save", confirmed: send && confirmed,
        document_version: entry.document_version, revision: draft?.revision ?? 0,
        message: data.get("message"), due_at: new Date(String(data.get("deadline")) + "Z").toISOString(),
        requires_pdf: data.has("requires_pdf"),
      } });
    }
  }

  const error = mutation.isError && <p className="error-panel" role="alert">{errorText(mutation.error)}</p>;
  if (waiting && latest) return (
    <section className="panel detail-panel request-panel" aria-label="Information request">
      <div className="section-heading"><h2>Information request</h2></div>
      <Exchange item={latest} />
      {role === "provider" ? (
        <form className="stack mt-4 border-t border-slate-200 pt-3" onSubmit={submit}>
          <label htmlFor="response-note">Response to reviewer</label>
          <textarea id="response-note" name="message" rows={3} maxLength={2000} placeholder="Explain what you are providing. Omit personal identifiers." />
          <label htmlFor="response-file">Supporting PDF {latest.requires_pdf ? "(required)" : "(optional)"}</label>
          <input id="response-file" name="file" type="file" accept="application/pdf,.pdf" required={latest.requires_pdf} />
          <p className="muted">{latest.requires_pdf ? "Attach the requested PDF." : "Write a response or attach a new PDF."} A reviewer reads your note. Only documents enter automated analysis.</p>
          {error}
          <button className="button primary" disabled={mutation.isPending}>Submit response</button>
        </form>
      ) : <p className="notice mt-3">Awaiting the provider’s response. The decision deadline still applies.</p>}
    </section>
  );

  const intakeCanDraft = role === "intake" && (draft || attachments || !entry.intake_review_fields?.length);
  const canDraft = (intakeCanDraft || reviewer) && !entry.clinical_draft_pending &&
    ["received", "analyzing", "needs_review", "ready", "in_review"].includes(entry.status);
  const suggestions = (entry.information_request_suggestions ?? []).filter(item => reviewer || item.kind !== "clinical");
  const showForm = Boolean(draft && reviewer) || selection !== null;
  const deadline = Date.parse(entry.due_at ?? "");
  const earliest = Math.floor(Date.now() / 60000) * 60000 + 60000;
  const start = draft?.due_at ? Date.parse(draft.due_at) : Math.min(Date.now() + 48 * 3600000, deadline);
  function appendItems(selected: RequestSuggestion[]) {
    if (!message.current || !pdf.current || !selected.length) return;
    const text = message.current.value.trim();
    const extra = selected.filter(item => !text.includes(item.message)).map(item => item.message);
    const updated = [text, ...extra].filter(Boolean).join("\n");
    if (updated.length > message.current.maxLength) {
      toast.error("Shorten the draft or select fewer items. The message limit is 2,000 characters.");
      return;
    }
    setConfirmed(false);
    message.current.value = updated;
    if (selected.some(item => item.requires_pdf)) pdf.current.checked = true;
    message.current.focus();
  }
  return (
    <>
      {latest?.answered_at && (
        <section className="panel detail-panel" aria-label="Provider response">
          <div className="section-heading"><h2>Provider response</h2></div>
          <Exchange item={latest} />
          {reviewer && <p className="muted mt-3">Review the latest version under Documents and Policy &amp; evidence.</p>}
        </section>
      )}
      {entry.clinical_draft_pending && role === "intake" && <p className="notice">A clinician is preparing a request. It has not been sent.</p>}
      {canDraft && (
        <section className="panel detail-panel request-panel" aria-label="Information request draft">
          <div className="section-heading"><h2>Information request draft</h2></div>
          {draft && <p className="muted">Awaiting clinical sign-off · The provider cannot see this draft.</p>}
          {!draft && <p className="muted">{reviewer
            ? "Prepare and send a request directly, or save it for later review."
            : "Prepare administrative requests only. A nurse or physician must review and send them."}</p>}
          {!draft && attachments && <ul className="missing-list"><li>Attachments</li></ul>}
          {draft && reviewer && suggestions.length > 0 && deadline >= earliest && (
            <details className="my-3" open>
              <summary className="cursor-pointer">Review suggested items</summary>
              <Suggestions items={suggestions} onCreate={appendItems} append />
            </details>
          )}
          {!(deadline >= earliest) ? <p role="alert" className="notice">No future response time is available. Check the decision deadline.</p> : showForm ? (
            <form className="stack" onSubmit={submit}>
              <label htmlFor="request-message">Message to provider</label>
              <textarea ref={message} id="request-message" name="message" required rows={4} maxLength={2000}
                onChange={() => setConfirmed(false)}
                defaultValue={draft?.message ?? suggestedMessage(selection ?? [])}
                placeholder="Describe the missing information and why it is needed." />
              {selection && selection.length > 0 && <p className="muted">
                Selected items · {selection.map(item => item.label).join(" · ")}
              </p>}
              <p className="muted">Omit identifiers and internal notes. Personal identifiers may be masked.</p>
              <label htmlFor="request-due">Response due (UTC)</label>
              <input type="datetime-local" name="deadline" id="request-due" required
                onChange={() => setConfirmed(false)} min={utcInput(earliest)} defaultValue={utcInput(start)} max={utcInput(deadline)} />
              <p className="muted">Decision deadline · {timestamp(entry.due_at)}. Sending a request does not extend it.</p>
              <label className="flex items-center gap-2"><input ref={pdf} type="checkbox" name="requires_pdf" onChange={() => setConfirmed(false)}
                defaultChecked={draft?.requires_pdf ?? (selection?.length ? selection.some(item => item.requires_pdf) : Boolean(attachments))} />Require a new PDF</label>
              {reviewer && <label className="flex items-center gap-2"><input type="checkbox" checked={confirmed}
                onChange={event => setConfirmed(event.target.checked)} />I reviewed the message, response deadline and PDF requirement and authorize release to the assigned provider.</label>}
              {error}
              <div className="button-row">
                <button className={reviewer ? "button" : "button primary"} value="save" disabled={mutation.isPending}>Save draft</button>
                {reviewer && <button className="button primary" value="send" disabled={!confirmed || mutation.isPending}>Send information request</button>}
                {(!reviewer || !draft) && <button type="button" className="button" disabled={mutation.isPending} onClick={() => {
                  setSelection(null);
                  setConfirmed(false);
                  mutation.reset();
                }}>Cancel</button>}
              </div>
            </form>
          ) : draft ? (
            <>
              <p className="my-2 whitespace-pre-wrap">{draft.message}</p>
              <p>Response due · {timestamp(draft.due_at)} · {draft.requires_pdf ? "PDF required" : "PDF optional"}</p>
              <button type="button" className="button mt-3" onClick={() => setSelection([])}>Edit draft</button>
            </>
          ) : <Suggestions items={suggestions} onCreate={setSelection} />}
        </section>
      )}
    </>
  );
}
