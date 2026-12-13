"use client";

import { useState, type FormEvent } from "react";
import Icon from "@/components/atoms/icon";
import { errorText } from "@/lib/presentation";
import { api, casePath, post } from "@/services/api";
import type { Citation, CopilotAnswer, ReviewCase } from "@/types/workbench";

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
      <input id="supporting-document" type="file" name="file" accept="application/pdf,.pdf" required />
      <button type="submit" className="button" disabled={pending}><Icon name="plus" /> {pending ? "Uploading…" : "Upload PDF"}</button>
      {notice && <p className={failed ? "error-panel" : "notice"} role={failed ? "alert" : "status"}>{notice}</p>}
    </form>
  );
}

const editableFields = {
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

export function IntakeCorrection({ entry, onComplete }: { entry: ReviewCase; onComplete: () => Promise<unknown> }) {
  const [draft, setDraft] = useState<{ version: number; edits: Edits } | null>(null);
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
    return { key, hidden, value };
  });
  const canSave = !pending && !stale && !invalid && Object.keys(changes).length > 0;

  function edit(key: EditableField, value: string) {
    setNotice("");
    setDraft(previous => ({
      version: previous?.version ?? entry.document_version,
      edits: { ...previous?.edits, [key]: value },
    }));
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
      setNotice("Intake correction recorded.");
    } catch (error) {
      setNotice(errorText(error));
      setFailed(true);
    } finally {
      setPending(false);
    }
  }

  return (
    <details open className="panel detail-panel correction @container">
      <summary>Correct an intake field</summary>
      <form className="stack" onSubmit={save} autoComplete="off" aria-label="Intake corrections">
        <p className="muted text-sm">Only changed fields will be saved. Leave fields marked “On file” blank to keep their current values.</p>
        <fieldset disabled={pending} className="grid min-w-0 gap-x-4 gap-y-2 @min-[28rem]:grid-cols-2 @min-[54rem]:grid-cols-3">
          {fields.map(({ key, hidden, value }) => {
            const id = `correction-${key}`;
            return (
              <div key={key} className="stack min-w-0 grid-cols-1">
                <div className="flex items-baseline justify-between gap-2">
                  <label htmlFor={id}>{editableFields[key]}</label>
                  {hidden && <small id={id + "-status"} className="muted">On file</small>}
                </div>
                {key === "urgency" ? (
                  <select id={id} name={key} value={value} onChange={event => edit(key, event.target.value)}>
                    <option value="standard" disabled={entry.urgency === "expedited"}>Standard</option>
                    <option value="expedited">Expedited</option>
                  </select>
                ) : (
                  <input id={id} name={key} className="min-w-0 w-full" value={value}
                    type={key === "service_date" ? "date" : "text"}
                    aria-describedby={hidden ? id + "-status" : undefined}
                    placeholder={hidden ? "Enter a new value" : key === "diagnosis_codes" ? "Separate codes with commas" : ""}
                    maxLength={{ service_code: 64, diagnosis_codes: 778, service_date: 10, member_id: 128, provider_npi: 24 }[key]}
                    onChange={event => edit(key, event.target.value)} />
                )}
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
    </details>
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

const prompts = [
  "What information is missing to satisfy the policy for this case?",
  "Which expedited cases are at risk, and what is holding them up?",
];

interface Exchange { question: string; answer: CopilotAnswer }

export function Copilot({ caseId, openCitation }: { caseId: string; openCitation: (citation: Citation) => void }) {
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const prompt = question.trim();
    if (!prompt) return;
    setPending(true);
    setNotice("");
    try {
      const answer = await post<CopilotAnswer>(`${casePath(caseId)}/copilot`, { question: prompt });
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
      <div className="section-heading"><h2 id="copilot-heading"><Icon name="spark" /> Case copilot</h2></div>
      {exchanges.length > 0 && (
        <div className="exchanges" role="log" aria-live="polite">
          {exchanges.map(({ question, answer }, index) => (
            <article key={index} className="exchange">
              <p className="exchange-question">{question}</p>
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
      <div className="prompt-options">
        {prompts.map((prompt) => <button type="button" key={prompt} disabled={pending} onClick={() => setQuestion(prompt)}>{prompt}</button>)}
      </div>
      <form className="stack" onSubmit={ask}>
        <label htmlFor="question">Question</label>
        <textarea id="question" rows={2} maxLength={1000} value={question} onChange={(event) => setQuestion(event.target.value)} required />
        {notice && <p className="error-panel" role="alert">{notice}</p>}
        <button type="submit" className="button primary" disabled={pending || !question.trim()}>{pending ? "Reviewing case…" : "Ask copilot"} <Icon name="arrow" /></button>
      </form>
    </section>
  );
}
