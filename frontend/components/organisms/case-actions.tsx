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
  diagnosis_codes: "Diagnosis codes",
  urgency: "Urgency",
  service_date: "Service date",
  member_id: "Member ID",
  provider_npi: "Provider NPI",
} as const;

type EditableField = keyof typeof editableFields;

export function IntakeCorrection({ caseId, onComplete }: { caseId: string; onComplete: () => void }) {
  const [field, setField] = useState<EditableField>("service_code");
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const value = String(new FormData(form).get("value") ?? "").trim();
    setPending(true);
    setNotice("");
    setFailed(false);
    try {
      const correction = field === "diagnosis_codes" ? value.split(",").map((code) => code.trim()).filter(Boolean) : value;
      await api(`${casePath(caseId)}/intake-fields`, {
        method: "PATCH",
        body: JSON.stringify({ [field]: correction }),
      });
      form.reset();
      setField("service_code");
      setNotice("Intake correction recorded.");
      onComplete();
    } catch (error) {
      setNotice(errorText(error));
      setFailed(true);
    } finally {
      setPending(false);
    }
  }

  return (
    <details className="panel detail-panel correction">
      <summary>Correct an intake field</summary>
      <form className="stack" onSubmit={save}>
        <label htmlFor="correction-field">Field</label>
        <select id="correction-field" value={field} onChange={(event) => setField(event.target.value as EditableField)} disabled={pending}>
          {Object.entries(editableFields).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select>
        <label htmlFor="correction-value">{field === "diagnosis_codes" ? "Corrected codes (comma separated)" : "Corrected value"}</label>
        {field === "urgency"
          ? <select id="correction-value" name="value"><option value="standard">Standard</option><option value="expedited">Expedited</option></select>
          : <input key={field} id="correction-value" name="value" type={field === "service_date" ? "date" : "text"} autoComplete="off" maxLength={field === "diagnosis_codes" ? 350 : 128} required />}
        {notice && <p className={failed ? "error-panel" : "notice"} role={failed ? "alert" : "status"}>{notice}</p>}
        <button className="button" type="submit" disabled={pending}>{pending ? "Saving…" : "Save correction"}</button>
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
