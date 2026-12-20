"use client";

import FileInput from "@/components/atoms/file-input";
import type { LeaveGuard } from "./workbench";
import { useCopilotStream } from "@/hooks/use-copilot-stream";
import { useEffect, useImperativeHandle, useRef, useState, type FormEvent, type ReactNode, type Ref } from "react";
import Icon from "@/components/atoms/icon";
import { caseId, caseService, errorText, label } from "@/lib/presentation";
import { api, ApiError, casePath, post } from "@/services/api";
import { CopilotChanged } from "@/services/copilot-stream";
import { feedbackCategories, type Citation, type CopilotAnswer, type ReviewCase } from "@/types/workbench";
import { AnswerMode, copilotNotice, CopilotQuestion, SuggestedQuestions } from "@/components/molecules/copilot-fields";
import { CaseAnswer } from "@/components/molecules/case-answer";

export function DocumentUpload({ caseId, onComplete }: { caseId: string; onComplete: () => void }) {
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setPending(true);
    setNotice("");
    setFailed(false);
    try {
      await post(`${casePath(caseId)}/documents`, new FormData(form));
      form.reset();
      setNotice("Supporting document received.");
      onComplete();
    } catch (error) {
      setNotice(errorText(error));
      setFailed(true);
    } finally {
      setPending(false);
    }
  }

  return (
    <form className="stack action-form" onSubmit={upload}>
      <label htmlFor="supporting-document">Add supporting document</label>
      <FileInput id="supporting-document" name="file" accept="application/pdf,.pdf" required />
      <button type="submit" className="button" disabled={pending}><Icon name="plus" /> {pending ? "Uploading…" : "Upload PDF"}</button>
      {notice && <p className={failed ? "error-panel" : "notice"} role={failed ? "alert" : "status"}>{notice}</p>}
    </form>
  );
}

export const editableFields = {
  plan_id: "Plan ID",
  service_code: "Service code",
  urgency: "Urgency",
  diagnosis_codes: "Diagnosis codes",
  service_date: "Service date",
  member_id: "Member ID",
  provider_npi: "Provider NPI",
} as const;

type EditableField = keyof typeof editableFields;
type Edits = Partial<Record<EditableField, string>>;
const fieldNames = Object.keys(editableFields) as EditableField[];

function intakeValue(entry: ReviewCase, key: EditableField) {
  const raw = entry.fields?.[key];
  const extracted = raw && typeof raw === "object" && "value" in raw ? raw.value : raw;
  const value = key === "urgency" ? (entry.urgency_review ? "" : entry.urgency) : key === "service_code" ? entry.service_code || extracted : extracted;
  const text = Array.isArray(value) ? value.join(", ") : typeof value === "string" ? value : "";
  // Identifiers are masked and dates are relative to receipt. Neither is a replacement value.
  const hidden = !!text && (["member_id", "provider_npi", "service_date"].includes(key) || text.includes("[redacted]"));
  return { hidden, initial: hidden ? "" : text };
}

export function IntakeCorrection({ entry, onComplete, fieldPreview }: {
  entry: ReviewCase; onComplete: () => Promise<unknown>; fieldPreview: (name: EditableField) => ReactNode;
}) {
  const [draft, setDraft] = useState<{ version: number; edits: Edits } | null>(null);
  const [reviewOnly, setReviewOnly] = useState(false);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  const stale = !pending && draft && draft.version !== entry.document_version;
  const changes: Partial<Record<EditableField, string | string[]>> = {};
  let invalid = "";
  const fields = fieldNames.map(key => {
    const { hidden, initial } = intakeValue(entry, key);
    const value = draft?.edits[key] ?? initial;
    const trimmed = value.trim();
    const raw = entry.fields?.[key];
    const lowConfidence = !!raw && typeof raw === "object" && "needs_review" in raw && raw.needs_review === true;
    const verifyUrgency = key === "urgency" && lowConfidence && draft?.edits[key] !== undefined;
    const verifyPlan = key === "plan_id" && lowConfidence && draft?.edits[key] !== undefined;
    if (trimmed !== initial.trim() || verifyUrgency || verifyPlan) {
      if (!trimmed) {
        invalid = verifyUrgency ? "Select the verified urgency." : "Enter a replacement or discard your changes. Saved values cannot be cleared.";
      } else if (key === "diagnosis_codes") {
        const codes = trimmed.split(",").map(code => code.trim());
        if (codes.length > 30 || codes.some(code => !code || code.length > 24)) {
          invalid = "Enter up to 30 diagnosis codes, each up to 24 characters, separated by commas.";
        } else if (codes.join(", ") !== initial) {
          changes[key] = codes;
        }
      } else {
        changes[key] = trimmed;
      }
    }
    const confidence = raw && typeof raw === "object" && "confidence" in raw && typeof raw.confidence === "number"
      ? raw.confidence : null;
    const possibleExpedited = key === "urgency" && entry.urgency_review === "possible_expedited";
    return { key, hidden, value, confidence, lowConfidence, possibleExpedited };
  });
  const lowConfidenceFields = fields.filter(field => field.lowConfidence);
  const showLowConfidence = reviewOnly && lowConfidenceFields.length > 0 && !stale;
  const visibleFields = showLowConfidence ? lowConfidenceFields : fields;
  const canSave = !pending && !stale && !invalid && Object.keys(changes).length > 0;

  function edit(key: EditableField, value: string) {
    setNotice("");
    setDraft(previous => ({
      version: previous?.version ?? entry.document_version,
      edits: { ...previous?.edits, [key]: value },
    }));
  }

  function cancel(key: EditableField) {
    setNotice("");
    setDraft(previous => {
      if (!previous) return null;
      const edits = { ...previous.edits };
      delete edits[key];
      return Object.keys(edits).length ? { ...previous, edits } : null;
    });
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSave) return;
    setPending(true);
    setNotice("");
    setFailed(false);
    try {
      await api(`${casePath(entry.id)}/intake-fields`, {
        method: "PATCH", body: JSON.stringify(changes),
      });
      await onComplete();
      setDraft(null);
      setReviewOnly(false);
      setNotice("Intake correction recorded.");
    } catch (error) {
      setNotice(errorText(error));
      setFailed(true);
    } finally {
      setPending(false);
    }
  }

  return (
    <form className="stack" onSubmit={save} autoComplete="off" aria-label="Intake corrections">
      <div className="segmented" role="group" aria-label="Filter editable fields">
        <button type="button" aria-pressed={!showLowConfidence} onClick={() => setReviewOnly(false)}>
          All editable ({fields.length})
        </button>
        <button type="button" aria-pressed={showLowConfidence}
          disabled={!lowConfidenceFields.length || !!draft} onClick={() => setReviewOnly(true)}>
          Low confidence ({lowConfidenceFields.length})
        </button>
      </div>
      <p className="muted text-sm">Choose Edit beside each field you need to correct. Only changed values are saved.</p>
      <fieldset disabled={pending} className="grid min-w-0 gap-3 @min-[30rem]:grid-cols-2 @min-[54rem]:grid-cols-3">
        {visibleFields.map(({ key, hidden, value, confidence, lowConfidence, possibleExpedited }) => {
          const id = `correction-${key}`;
          const editing = draft?.edits[key] !== undefined;
          const title = editableFields[key];
          return (
            <div key={key} className="min-w-0 rounded-lg border border-slate-200 p-3 focus-within:border-indigo-500">
              <div className="mb-1 flex items-center justify-between gap-2">
                {editing ? <label htmlFor={id}>{title}</label> : <span className="muted text-sm">{title}</span>}
                <button type="button" className="citation-link" aria-label={`${editing ? "Cancel" : "Edit"} ${title}`}
                  onClick={() => editing ? cancel(key) : edit(key, key === "urgency" && lowConfidence ? "" : value)}>
                  {editing ? "Cancel" : "Edit"}
                </button>
              </div>
              {possibleExpedited && <p className="deadline-risk">Possible expedited request. Check the fax and confirm urgency before saving.</p>}
              {hidden && <span id={id + "-status"} className="block text-sm font-medium">On file</span>}
              {!editing ? (
                !hidden && <p className="font-medium [overflow-wrap:anywhere]">{key === "urgency" && entry.urgency_review
                  ? label(entry.urgency_review) : value || "Not supplied"}</p>
              ) : key === "urgency" ? (
                <select autoFocus id={id} name={key} value={value} onChange={event => edit(key, event.target.value)}>
                  {(lowConfidence || entry.urgency_review) && <option value="" disabled>Confirm urgency</option>}
                  <option value="standard" disabled={entry.urgency === "expedited"}>Standard</option>
                  <option value="expedited">Expedited</option>
                </select>
              ) : (
                <input autoFocus id={id} name={key} className="min-w-0 w-full" value={value}
                  type={key === "service_date" ? "date" : "text"}
                  aria-describedby={hidden ? id + "-status" : undefined}
                  placeholder={hidden ? "Enter a new value" : key === "diagnosis_codes" ? "Separate codes with commas" : ""}
                  maxLength={{ plan_id: 64, service_code: 64, diagnosis_codes: 778, service_date: 10, member_id: 128, provider_npi: 24 }[key]}
                  onChange={event => edit(key, event.target.value)} />
              )}
              {editing && key === "plan_id" && <small className="muted">Saving a new plan reruns policy matching and analysis.</small>}
              {!editing && confidence !== null && <small className={lowConfidence ? "deadline-risk" : "muted"}>
                {Math.round(confidence * 100)}% confidence{lowConfidence ? " · review" : ""}
              </small>}
              {fieldPreview(key)}
            </div>
          );
        })}
      </fieldset>
      {stale && <p className="error-panel" role="alert">This case changed. Discard your edits and check the latest values before saving.</p>}
      {invalid && <p className="error-panel" role="alert">{invalid}</p>}
      {notice && <p className={failed ? "error-panel" : "notice"} role={failed ? "alert" : "status"}>{notice}</p>}
      <div className="flex flex-wrap gap-2">
        <button className="button primary" type="submit" disabled={!canSave}>{pending ? "Saving…" : "Save changes"}</button>
        {draft && <button className="button" type="button" disabled={pending} onClick={() => {
          setDraft(null);
          setNotice("");
        }}>Discard changes</button>}
      </div>
    </form>
  );
}

export function DecisionForm({ entry, nurse, onComplete, ref, refreshFailed }: {
  entry: ReviewCase; nurse: boolean; onComplete: () => void; refreshFailed: boolean;
  ref?: Ref<LeaveGuard>;
}) {
  const [draftVersion, setDraftVersion] = useState<number | null>(null);
  const stale = draftVersion !== null && draftVersion !== entry.document_version;
  const decision = useRef<HTMLFormElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [preview, setPreview] = useState({ outcome: "", reason: "", version: 0, id: "" });
  const confirmation = (
    <dialog ref={dialog} aria-labelledby="confirm-decision"
      className="m-auto w-[min(30rem,92vw)] rounded-xl bg-white p-5 text-slate-900 shadow-xl backdrop:bg-slate-900/40">
      <div className="stack break-words">
        <h2 id="confirm-decision">Confirm review decision</h2>
        {entry.policy_change && <p className="deadline-warning">Verify the policy before signing. {entry.policy_change.reason === "new_match"
          ? "The previous analysis did not evaluate the newly available policy."
          : `The previous analysis used version ${entry.policy_version}.`}</p>}
        <dl className="decision-summary">
          <dt>Case ID</dt><dd>{caseId(entry)}</dd>
          <dt>Service</dt><dd>{caseService(entry)}</dd>
          <dt>Document version</dt><dd>{preview.version}</dd>
          <dt>Decision</dt>
          <dd><strong className={`badge badge-${preview.outcome === "Denial" ? "critical" :
            preview.outcome === "Partial approval" ? "attention" : "ok"}`}>{preview.outcome}</strong></dd>
        </dl>
        {preview.reason && <div>
          <strong>Reason</strong>
          <p className="max-h-[35vh] overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere]">{preview.reason}</p>
        </div>}
        <div className="button-row">
          <button type="button" className="button" onClick={() => dialog.current?.close()}>Back to editing</button>
          <button type="submit" name="confirm-decision" className={preview.outcome === "Denial" ? "button danger" : "button primary"}>
            Confirm {preview.outcome.toLowerCase()}
          </button>
        </div>
      </div>
    </dialog>
  );
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  const [reasonError, setReasonError] = useState("");
  const [selectedOutcome, setSelectedOutcome] = useState("");
  const first = entry.second_review_pending ? entry.first_outcome : undefined;
  const optional = entry.approval_reason_optional && (first ?? selectedOutcome) === "approved";

  const blocked = refreshFailed || stale || (nurse && entry.nurse_approval_blocker !== null);
  useEffect(() => {
    if (blocked || preview.version !== entry.document_version) dialog.current?.close();
  }, [blocked, preview.version, entry.document_version]);
  function hasChanges() {
    if (pending) return true;
    if (!decision.current) return false;
    const data = new FormData(decision.current);
    return Boolean(data.get("reason") || data.get("outcome") || data.get("feedback_code"));
  }
  useImperativeHandle(ref, () => ({
    hasChanges,
    canDiscard: () => !pending && (!hasChanges() || window.confirm("Discard your unsaved decision and leave this case?")),
  }));
  const refreshWarning = refreshFailed && <p className="error-panel">Refresh the case before submitting. Your input is still here.</p>;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    if (pending || blocked) return;
    const reason = String(data.get("reason") ?? "").trim();
    if (!nurse && ((!optional && !reason) || (reason && Array.from(reason).length < 8))) {
      setReasonError(reason ? "Enter at least 8 characters." : "Enter a reason for your decision.");
      form.querySelector<HTMLTextAreaElement>("#decision-reason")?.focus();
      return;
    }
    const outcome = nurse ? "Approval" : data.get("outcome") === "denied" ? "Denial"
      : data.get("outcome") === "partial" ? "Partial approval" : "Approval";
    if ((event.nativeEvent as SubmitEvent).submitter?.getAttribute("name") !== "confirm-decision") {
      setPreview({ outcome, reason, version: entry.document_version, id: entry.id });
      dialog.current?.showModal();
      return;
    }
    dialog.current?.close();
    if (entry.id !== preview.id || entry.document_version !== preview.version || reason !== preview.reason || outcome !== preview.outcome) {
      setFailed(true);
      setNotice("The case or decision changed. Review it again before submitting.");
      return;
    }
    const category = nurse ? null : data.get("feedback_code");
    setPending(true);
    setNotice("");
    setFailed(false);
    try {
      const result = await post<ReviewCase>(`${casePath(entry.id)}/decisions`, {
        outcome: nurse ? "approved" : data.get("outcome"),
        reason: nurse ? "" : String(data.get("reason") ?? "").trim(),
        ...(category && { feedback_code: category }),
        document_version: entry.document_version,
      });
      form.reset();
      setDraftVersion(null);
      setNotice(result.second_review_pending ? "First decision recorded. A second reviewer must sign." : "Decision recorded.");
      onComplete();
    } catch (error) {
      setNotice(errorText(error));
      setFailed(true);
    } finally {
      setPending(false);
    }
  }

  if (nurse) {
    return (
      <aside className="panel detail-panel" aria-labelledby="decision-heading">
        <div className="section-heading"><h2 id="decision-heading" tabIndex={-1}>Nurse approval</h2><span className="muted">Document version {entry.document_version}</span></div>
        <form className="stack" onSubmit={submit}>
          {refreshWarning}
          <p id="approval-help" className="muted">{entry.nurse_approval_blocker !== null
            ? entry.nurse_approval_blocker || "Approval eligibility is unavailable. Refresh the case."
            : "Review the criteria and supporting evidence before confirming final approval."}</p>
          {notice && <p className={failed ? "error-panel" : "notice"} role={failed ? "alert" : "status"}>{notice}</p>}
          <button type="submit" className="button primary" aria-describedby="approval-help" disabled={blocked || pending || (Boolean(notice) && !failed)}>
            {pending ? "Recording…" : "Approve"}
          </button>
          {confirmation}
        </form>
      </aside>
    );
  }

  return (
    <aside className="panel detail-panel" aria-labelledby="decision-heading">
      <div className="section-heading"><h2 id="decision-heading" tabIndex={-1}>{entry.second_review_pending ? "Second reviewer decision" : "Reviewer decision"}</h2><span className="muted">Document version {entry.document_version}</span></div>
      {entry.second_review_pending && <p className="muted">
        {first && <>First decision · {label(first)}. </>}A different physician must record the same outcome.
      </p>}
      <form ref={decision} className="stack" onSubmit={submit}
        onChange={() => setDraftVersion(hasChanges() ? draftVersion ?? entry.document_version : null)}>
        <label htmlFor="outcome">Outcome</label>
        <select id="outcome" name="outcome" required defaultValue=""
          onChange={event => { setSelectedOutcome(event.target.value); setReasonError(""); }}>
          <option value="" disabled>Select an outcome</option>
          {(!first || first === "approved") && <option value="approved">Approve</option>}
          {(!first || first === "denied") && <option value="denied">Deny</option>}
          {(!first || first === "partial") && <option value="partial">Partially approve</option>}
        </select>
        <label htmlFor="decision-reason">Reason</label>
        <p id="reason-help" className="muted">{optional ? "Optional for this recommended approval." : "Required."} 8–3,000 characters if provided.</p>
        <textarea id="decision-reason" name="reason" rows={3} maxLength={3000} required={!optional}
          aria-invalid={!!reasonError || undefined} aria-describedby={reasonError ? "decision-reason-error" : "reason-help"}
          onInvalid={() => setReasonError("Enter a reason for your decision.")}
          onChange={() => setReasonError("")} />
        {reasonError && <p id="decision-reason-error" className="deadline-risk" role="alert">{reasonError}</p>}
        <label htmlFor="feedback-code">Feedback category (optional)</label>
        <select id="feedback-code" name="feedback_code" defaultValue="" aria-describedby="feedback-help">
          <option value="">Unclassified</option>
          {Object.entries(feedbackCategories).map(([code, text]) => <option key={code} value={code}>{text}</option>)}
        </select>
        <p id="feedback-help" className="muted text-sm">A category on the final signature flags this case for evaluation review. The written reason stays separate.</p>
        {notice && <p className={failed ? "error-panel" : "notice"} role={failed ? "alert" : "status"}>{notice}</p>}
        {refreshWarning}
        {stale && !refreshFailed && (
          <div role="alert" className="error-panel">
            <p>Documents changed from version {draftVersion} to {entry.document_version}. Review the updated evidence before using this draft.</p>
            <button type="button" className="button" onClick={() => setDraftVersion(entry.document_version)}>
              I reviewed version {entry.document_version}
            </button>
          </div>
        )}
        <button type="submit" className="button primary" disabled={pending || blocked}>{pending ? "Recording…" : "Record decision"} <Icon name="arrow" /></button>
        {confirmation}
      </form>
    </aside>
  );
}

interface Exchange { question: string; answer: CopilotAnswer }

export function Copilot({ entry, openCitation, showPatientHistory, refresh }: {
  entry: ReviewCase;
  refresh: () => void;
  openCitation: (citation: Citation) => void;
  showPatientHistory: boolean;
}) {
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const stream = useCopilotStream(entry.id);
  const prompts = [
    ...(entry.criteria?.length ? [entry.criteria.some(item => item.status === "not_met" || item.status === "unclear")
      ? "Which criteria are not met or unclear, and what documentation is missing?"
      : "What evidence supports the policy criteria?"] : []),
    "Summarize the clinical evidence with source pages.",
    ...(entry.applied_policy ? ["What does the applied policy require for this service?"] : []),
    "What is this case about?",
    ...(showPatientHistory ? ["What prior authorization decisions did this patient have?"] : []),
  ];

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const prompt = question.trim();
    if (pending || !prompt) return;
    setPending(true);
    setNotice("");
    try {
      const answer = await stream.ask<CopilotAnswer>(`${casePath(entry.id)}/copilot`, {
        question: prompt, previous: exchanges.at(-1)?.question, document_version: entry.document_version,
      });
      if (!answer) return;
      const issue = copilotNotice(answer);
      if (issue) {
        setNotice(issue);
        return;
      }
      setExchanges((history) => [...history, { question: prompt, answer }]);
      setQuestion("");
    } catch (error) {
      if (error instanceof CopilotChanged || (error instanceof ApiError && error.status === 409)) {
        setExchanges([]);
        refresh();
      }
      setNotice(errorText(error));
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="panel detail-panel copilot" aria-labelledby="copilot-heading">
      <div className="section-heading"><h2 id="copilot-heading">{entry.case_number || entry.external_id?.trim() ? `Case · ${caseId(entry)}` : "Case Copilot"}</h2></div>
      {exchanges.length > 0 && (
        <div className="exchanges" role="log" aria-live="polite">
          {exchanges.map(({ question, answer }, index) => (
            <article key={index} className="exchange">
              <p className="exchange-question">{question}</p>
              <AnswerMode mode={answer.mode} provider={answer.provider} fallback_reason={answer.fallback_reason} />
              <CaseAnswer text={answer.answer} />
              {answer.citations?.map((entry, citationIndex) => (
                <button key={citationIndex} className="citation-link" type="button" onClick={() => openCitation(entry)}>
                  <Icon name="document" width={15} height={15} /> Open citation · p. {entry.page}
                </button>
              ))}
            </article>
          ))}
        </div>
      )}
      <SuggestedQuestions prompts={prompts} pending={pending} setQuestion={setQuestion} />
      <form className="stack" onSubmit={ask}>
        {stream.progress}
        <CopilotQuestion question={question} setQuestion={setQuestion} pending={pending} />
        {notice && <p className="error-panel" role="alert">{notice}</p>}
        <button type="submit" className="button primary" disabled={pending || !question.trim()}>{pending ? "Reviewing case…" : "Ask copilot"} <Icon name="arrow" /></button>
      </form>
    </section>
  );
}
