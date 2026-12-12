"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { Group, Panel, Separator } from "react-resizable-panels";
import Badge from "@/components/atoms/badge";
import Icon from "@/components/atoms/icon";
import { errorText, label, remaining, timestamp } from "@/lib/presentation";
import { api, casePath, documentPath } from "@/services/api";
import type { CaseDocument, CaseEvent, Citation, Criterion, ReviewCase } from "@/types/workbench";
import { Copilot, DecisionForm, DocumentUpload, Identifiers, IntakeCorrection } from "./case-actions";
import { useWorkbenchSession } from "./workbench";
import "./review-panels.css";

const tabs = [
  { id: "overview", label: "Overview" },
  { id: "evidence", label: "Policy & evidence" },
  { id: "documents", label: "Documents" },
  { id: "history", label: "History" },
] as const;

type Tab = typeof tabs[number]["id"];
const closedStatuses = new Set(["approved", "denied", "partial", "partially_approved", "withdrawn"]);

interface Field {
  name: string;
  value: string;
  confidence: number | null;
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) return value.map(displayValue).join(", ") || "—";
  if (typeof value === "object") return "—";
  return String(value);
}

function displayFields(fields: ReviewCase["fields"]): Field[] {
  return Object.entries(fields ?? {}).map(([name, raw]) => {
    if (raw && typeof raw === "object" && !Array.isArray(raw) && "value" in raw) {
      const confidence = "confidence" in raw && typeof raw.confidence === "number" ? raw.confidence : null;
      return { name, value: displayValue(raw.value), confidence };
    }
    return { name, value: displayValue(raw), confidence: null };
  });
}

function Overview({ entry }: { entry: ReviewCase }) {
  const fields = displayFields(entry.fields);
  return (
    <>
      <section className="panel detail-panel">
        <div className="section-heading"><h2>Case overview</h2></div>
        <dl className="field-grid">
          <div><dt>Received</dt><dd>{timestamp(entry.received_at)}</dd></div>
          <div><dt>Decision deadline</dt><dd>{timestamp(entry.due_at)}</dd></div>
          <div><dt>Service</dt><dd>{entry.service_name || entry.service_code || "Pending extraction"}</dd></div>
          <div><dt>Next action</dt><dd>{entry.reason || "—"}</dd></div>
        </dl>
      </section>
      {!!entry.missing_fields?.length && (
        <section className="panel detail-panel" aria-labelledby="information-request">
          <div className="section-heading"><h2 id="information-request">Information request draft</h2></div>
          <p>Please provide the following for this prior authorization request.</p>
          <ul className="missing-list">{entry.missing_fields.map((field) => <li key={field}>{label(field)}</li>)}</ul>
        </section>
      )}
      {fields.length > 0 && (
        <section className="panel detail-panel">
          <div className="section-heading"><h2>Extracted submission fields</h2></div>
          <dl className="field-grid">
            {fields.map((field) => (
              <div key={field.name}>
                <dt>{label(field.name)}</dt>
                <dd>{field.value}</dd>
                {field.confidence !== null && <small className={field.confidence < .8 ? "deadline-risk" : "muted"}>{Math.round(field.confidence * 100)}% confidence{field.confidence < .8 ? " · review" : ""}</small>}
              </div>
            ))}
          </dl>
        </section>
      )}
    </>
  );
}

function Criteria({ criteria, openCitation }: { criteria: Criterion[]; openCitation: (value: Citation) => void }) {
  return criteria.length === 0 ? <p className="blank">No policy criteria are available yet.</p> : (
    <ul className="criterion-list">
      {criteria.map((criterion) => (
        <li key={criterion.criterion_id}>
          <div className="criterion-heading"><h3>{criterion.description || criterion.criterion_id}</h3><Badge value={criterion.status} /></div>
          {criterion.description && <p className="criterion-id">{criterion.criterion_id}</p>}
          {criterion.reason && <p>{criterion.reason}</p>}
          {!!criterion.required_documents?.length && <p className="criterion-id">Expected records: {criterion.required_documents.join(", ")}</p>}
          {criterion.citation?.text && <blockquote>{criterion.citation.text}</blockquote>}
          {criterion.citation && (
            <button className="citation-link" type="button" onClick={() => criterion.citation && openCitation(criterion.citation)}>
              <Icon name="document" width={15} height={15} /> Evidence · p. {criterion.citation.page}
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

function DocumentList({ documents, caseId, review, original }: { documents: CaseDocument[]; caseId: string; review: boolean; original: boolean }) {
  return documents.length === 0 ? <p className="blank">No document is available.</p> : (
    <ul className="document-list">
      {documents.map((document) => {
        const name = document.name || document.filename || document.id;
        return (
          <li key={document.id}>
            <Icon name="document" />
            <div><strong>{name}</strong>{document.page_count && <small>{document.page_count} {document.page_count === 1 ? "page" : "pages"}</small>}</div>
            <div className="document-actions">
              {review && <a href={documentPath(caseId, document.id)} target="_blank" rel="noreferrer">Open masked PDF <span aria-hidden="true">↗</span></a>}
              {original && <a href={`${documentPath(caseId, document.id)}/original`}>Download original</a>}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function History({ history }: { history: CaseEvent[] }) {
  return history.length === 0 ? <p className="blank">No case events recorded.</p> : (
    <ol className="history-list">
      {history.map((item, index) => (
        <li key={`${item.at}-${index}`}>
          <div><strong>{label(item.event)}{item.outcome ? ` · ${label(item.outcome)}` : ""}</strong><time dateTime={item.at}>{timestamp(item.at)}</time></div>
          {item.actor && <small>{item.actor}</small>}
          {item.reason && <p>{item.reason}</p>}
        </li>
      ))}
    </ol>
  );
}

export default function CaseDetail({ caseId }: { caseId: string }) {
  const session = useWorkbenchSession();
  const [tab, setTab] = useState<Tab>("overview");
  const [citation, setCitation] = useState<Citation | null>(null);
  const query = useQuery({
    queryKey: ["case", session.account, caseId],
    queryFn: ({ signal }) => api<ReviewCase>(casePath(caseId), { signal }),
    refetchInterval: 10_000,
  });
  const entry = query.data;

  function openCitation(value: Citation) {
    setCitation(value);
    setTab("evidence");
  }

  const canReview = session.capabilities.includes("review_documents");
  const closed = entry ? closedStatuses.has(entry.status) || Boolean(entry.final_decision) : false;
  const canDecide = session.role === "physician" && session.capabilities.includes("decide") && !closed;
  const canUpload = session.capabilities.includes("upload") && !closed;
  const canCorrect = session.role === "intake" && !closed;

  if (query.isError) return <><Link href="/" className="back-link"><Icon name="back" /> Review queue</Link><p className="error-panel" role="alert">{errorText(query.error)}</p></>;
  if (!entry) return <p className="panel blank" role="status">Loading case…</p>;

  const canAsk = session.capabilities.includes("copilot");
  const showRecommendation = canReview && Boolean(entry.ai_recommendation);
  const showEvidence = canReview && tab === "evidence" && citation !== null;
  const hasAside = canDecide || canAsk || showRecommendation || showEvidence;

  return (
    <>
      <Link href="/" className="back-link"><Icon name="back" /> Review queue</Link>
      <section className="page-heading case-heading">
        <div>
          <h1>{entry.external_id || entry.id}</h1>
          <p>{entry.service_name || entry.service_code || "Pending service extraction"}</p>
        </div>
        <div className="case-timing">
          <div><Badge value={entry.urgency} /><Badge value={entry.final_decision || entry.status} /></div>
          <span><Icon name="clock" /> {closed ? "Review complete" : remaining(entry.due_at, Date.now())}</span>
        </div>
      </section>
      <div className="tab-row" role="group" aria-label="Case panels">
        {tabs.filter(({ id }) => canReview || id !== "evidence").map(({ id, label }) => (
          <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>
        ))}
      </div>
      <Group className="review-panels" orientation="horizontal">
        <Panel id="case-record" defaultSize={hasAside ? "60%" : "100%"} minSize="40%" className="detail-main">
          {tab === "overview" && (
            <>
              <Overview entry={entry} />
              {canCorrect && <IntakeCorrection caseId={entry.id} onComplete={() => void query.refetch()} />}
              {session.capabilities.includes("unmask") && <Identifiers caseId={entry.id} />}
            </>
          )}
          {tab === "evidence" && canReview && (
            <section className="panel detail-panel">
              <div className="section-heading">
                <div>
                  <h2>Policy criteria</h2>
                  {entry.policy_id && <p className="muted">{entry.policy_id}{entry.policy_version ? ` · Version ${entry.policy_version}` : ""}</p>}
                </div>
                <Badge value={entry.ai_recommendation} fallback="Analysis pending" />
              </div>
              <Criteria criteria={entry.criteria ?? []} openCitation={openCitation} />
            </section>
          )}
          {tab === "documents" && (
            <section className="panel detail-panel">
              <div className="section-heading"><h2>Case documents</h2></div>
              <DocumentList documents={entry.documents ?? []} caseId={entry.id} review={canReview} original={session.capabilities.includes("unmask")} />
              {canUpload && <DocumentUpload caseId={entry.id} onComplete={() => void query.refetch()} />}
            </section>
          )}
          {tab === "history" && (
            <section className="panel detail-panel">
              <div className="section-heading"><h2>Case history</h2></div>
              <History history={entry.history ?? []} />
            </section>
          )}
        </Panel>
        {hasAside && <Separator className="review-divider" aria-label="Resize case panels" />}
        {hasAside && (
          <Panel id="case-review" minSize="34%" className="detail-aside">
            {showRecommendation && (
              <aside className="panel detail-panel recommendation">
                <div className="section-heading"><h2>AI recommendation</h2></div>
                <Badge value={entry.ai_recommendation} />
                <p className="muted">A reviewer records the final decision.</p>
              </aside>
            )}
            {showEvidence && (
              <section className="panel detail-panel source-preview" aria-label="Evidence preview">
                <div className="section-heading">
                  <h2>Evidence · page {citation.page}</h2>
                  <a href={documentPath(entry.id, citation.document_id, citation.page)} target="_blank" rel="noreferrer">Open masked PDF <span aria-hidden="true">↗</span></a>
                </div>
                <iframe
                  key={`${citation.document_id}:${citation.page}`}
                  src={documentPath(entry.id, citation.document_id, citation.page)}
                  title={`Evidence page ${citation.page}`}
                  referrerPolicy="no-referrer"
                />
              </section>
            )}
            {canDecide && <DecisionForm entry={entry} onComplete={() => void query.refetch()} />}
            {canAsk && <Copilot caseId={entry.id} openCitation={openCitation} />}
          </Panel>
        )}
      </Group>
    </>
  );
}
