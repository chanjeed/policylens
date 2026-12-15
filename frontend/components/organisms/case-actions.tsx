"use client";

import FileInput from "@/components/atoms/file-input";
import { useCopilotStream } from "@/hooks/use-copilot-stream";
import { useState, type FormEvent, type ReactNode } from "react";
import Icon from "@/components/atoms/icon";
import { errorText } from "@/lib/presentation";
import { api, casePath, post } from "@/services/api";
import type { Citation, CopilotAnswer, ReviewCase } from "@/types/workbench";
import { AnswerMode, copilotNotice, CopilotQuestion } from "@/components/molecules/copilot-fields";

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
  const value = key === "urgency" ? entry.urgency : key === "service_code" ? entry.service_code || extracted : extracted;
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
    if (trimmed !== initial.trim()) {
      if (!trimmed) {
        invalid = "Enter a replacement or discard your changes. Saved values cannot be cleared.";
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
    const raw = entry.fields?.[key];
    const confidence = raw && typeof raw === "object" && "confidence" in raw && typeof raw.confidence === "number"
      ? raw.confidence : null;
    return { key, hidden, value, confidence, lowConfidence: confidence !== null && confidence < .8 };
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
        {visibleFields.map(({ key, hidden, value, confidence, lowConfidence }) => {
          const id = `correction-${key}`;
          const editing = draft?.edits[key] !== undefined;
          const title = editableFields[key];
          return (
            <div key={key} className="min-w-0 rounded-lg border border-slate-200 p-3 focus-within:border-indigo-500">
              <div className="mb-1 flex items-center justify-between gap-2">
                {editing ? <label htmlFor={id}>{title}</label> : <span className="muted text-sm">{title}</span>}
                <button type="button" className="citation-link" aria-label={`${editing ? "Cancel" : "Edit"} ${title}`}
                  onClick={() => editing ? cancel(key) : edit(key, value)}>
                  {editing ? "Cancel" : "Edit"}
                </button>
              </div>
              {hidden && <span id={id + "-status"} className="block text-sm font-medium">On file</span>}
              {!editing ? (
                !hidden && <p className="font-medium [overflow-wrap:anywhere]">{value || "Not supplied"}</p>
              ) : key === "urgency" ? (
                <select autoFocus id={id} name={key} value={value} onChange={event => edit(key, event.target.value)}>
                  <option value="standard" disabled={entry.urgency === "expedited"}>Standard</option>
                  <option value="expedited">Expedited</option>
                </select>
              ) : (
                <input autoFocus id={id} name={key} className="min-w-0 w-full" value={value}
                  type={key === "service_date" ? "date" : "text"}
                  aria-describedby={hidden ? id + "-status" : undefined}
                  placeholder={hidden ? "Enter a new value" : key === "diagnosis_codes" ? "Separate codes with commas" : ""}
                  maxLength={{ service_code: 64, diagnosis_codes: 778, service_date: 10, member_id: 128, provider_npi: 24 }[key]}
                  onChange={event => edit(key, event.target.value)} />
              )}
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

export function Identifiers({ caseId }: { caseId: string }) {
  const [values, setValues] = useState<{ member_id?: string; provider_id?: string } | null>(null);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");

  async function reveal() {
    setPending(true);
    setNotice("");
    try {
      setValues(await api(`${casePath(caseId)}/identifiers`));
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="panel detail-panel" aria-labelledby="identifier-heading">
      <div className="section-heading">
        <h2 id="identifier-heading">Restricted identifiers</h2>
        <button type="button" className="button" disabled={pending} onClick={() => values ? setValues(null) : void reveal()}>
          {pending ? "Checking access…" : values ? "Hide" : "Reveal"}
        </button>
      </div>
      {notice && <p className="error-panel" role="alert">{notice}</p>}
      {values && <dl className="field-grid">
        <div><dt>Member ID</dt><dd>{values.member_id || "—"}</dd></div>
        <div><dt>Provider ID</dt><dd>{values.provider_id || "—"}</dd></div>
      </dl>}
    </section>
  );
}

export function DecisionForm({ entry, onComplete }: { entry: ReviewCase; onComplete: () => void }) {
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setPending(true);
    setNotice("");
    setFailed(false);
    try {
      const result = await post<ReviewCase>(`${casePath(entry.id)}/decisions`, {
        outcome: data.get("outcome"),
        reason: String(data.get("reason") ?? "").trim(),
        document_version: entry.document_version,
      });
      form.reset();
      setNotice(result.second_review_pending ? "First decision recorded. A second reviewer must sign." : "Decision recorded.");
      onComplete();
    } catch (error) {
      setNotice(errorText(error));
      setFailed(true);
    } finally {
      setPending(false);
    }
  }

  return (
    <aside className="panel detail-panel" aria-labelledby="decision-heading">
      <div className="section-heading"><h2 id="decision-heading">{entry.second_review_pending ? "Second reviewer decision" : "Reviewer decision"}</h2><span className="muted">Document version {entry.document_version}</span></div>
      {entry.second_review_pending && <p className="muted">A different physician must record the same outcome.</p>}
      <form className="stack" onSubmit={submit}>
        <label htmlFor="outcome">Outcome</label>
        <select id="outcome" name="outcome" required defaultValue="">
          <option value="" disabled>Select an outcome</option>
          <option value="approved">Approve</option>
          <option value="denied">Deny</option>
          <option value="partial">Partially approve</option>
        </select>
        <label htmlFor="decision-reason">Reason</label>
        <textarea id="decision-reason" name="reason" rows={3} maxLength={3000} required />
        {notice && <p className={failed ? "error-panel" : "notice"} role={failed ? "alert" : "status"}>{notice}</p>}
        <button type="submit" className="button primary" disabled={pending}>{pending ? "Recording…" : "Record decision"} <Icon name="arrow" /></button>
      </form>
    </aside>
  );
}

interface Exchange { question: string; answer: CopilotAnswer }

export function Copilot({ entry, openCitation, showPatientHistory }: {
  entry: ReviewCase;
  openCitation: (citation: Citation) => void;
  showPatientHistory: boolean;
}) {
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const stream = useCopilotStream(entry.id);
  const prompts = [
    "What is this case about?",
    "Summarize the clinical evidence with source pages.",
    ...(showPatientHistory ? ["What prior authorization decisions did this patient have?"] : []),
    entry.criteria?.some(item => item.status === "not_met" || item.status === "unclear")
      ? "Which criteria are not met or unclear, and what documentation is missing?"
      : "What evidence supports the policy criteria?",
    "Which expedited cases are at risk, and what is holding them up?",
  ];

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const prompt = question.trim();
    if (pending || !prompt) return;
    setPending(true);
    setNotice("");
    try {
      const answer = await stream.ask<CopilotAnswer>(`${casePath(entry.id)}/copilot`, {
        question: prompt, previous: exchanges.at(-1)?.question,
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
      setNotice(errorText(error));
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="panel detail-panel copilot" aria-labelledby="copilot-heading">
      <div className="section-heading"><h2 id="copilot-heading">{entry.external_id?.trim() ? `Case · ${entry.external_id}` : "Case Copilot"}</h2></div>
      {exchanges.length > 0 && (
        <div className="exchanges" role="log" aria-live="polite">
          {exchanges.map(({ question, answer }, index) => (
            <article key={index} className="exchange">
              <p className="exchange-question">{question}</p>
              <AnswerMode mode={answer.mode} provider={answer.provider} />
              <p className="exchange-answer">{answer.answer}</p>
              {answer.citations?.map((entry, citationIndex) => (
                <button key={citationIndex} className="citation-link" type="button" onClick={() => openCitation(entry)}>
                  <Icon name="document" width={15} height={15} /> Open citation · p. {entry.page}
                </button>
              ))}
            </article>
          ))}
        </div>
      )}
      <p className="muted mb-1 text-sm">Suggested questions</p>
      <div className="prompt-options">
        {prompts.map((prompt) => <button type="button" key={prompt} disabled={pending} onClick={() => setQuestion(prompt)}>{prompt}</button>)}
      </div>
      <form className="stack" onSubmit={ask}>
        {stream.progress}
        <CopilotQuestion question={question} setQuestion={setQuestion} pending={pending} />
        {notice && <p className="error-panel" role="alert">{notice}</p>}
        <button type="submit" className="button primary" disabled={pending || !question.trim()}>{pending ? "Reviewing case…" : "Ask copilot"} <Icon name="arrow" /></button>
      </form>
    </section>
  );
}
