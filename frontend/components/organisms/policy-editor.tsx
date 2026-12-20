import { useState, type FormEvent } from "react";
import Icon from "@/components/atoms/icon";
import { Button } from "@/components/ui/button";
import { policySources, type PolicyCriterion, type PolicyDefinition } from "@/types/policy";
import type { SourceSelection } from "./policy-preview";

const code = { required: true, maxLength: 64, pattern: "[A-Za-z0-9._\\-]+", title: "Use letters, digits, dots, underscores or hyphens." };
const emptyCriterion: PolicyCriterion = {
  id: "", text: "", page: 1, required_documents: [], supporting_pages: [], any_of: [],
};

interface EditorProps {
  fixedIdentity: boolean;
  definition: PolicyDefinition;
  pageCount: number;
  policyId: string;
  busy: boolean;
  onInspect: (selection: SourceSelection) => void;
  onChange: () => void;
  onSave: (definition: PolicyDefinition) => void;
}

const categories = ["Coverage", "Limitation", "Documentation", "Context", "Unclassified"];
const serviceTypes = [
  "Diagnostic Imaging", "Surgery", "Laboratory Testing", "Medication", "Rehabilitation",
  "Durable Medical Equipment", "Inpatient Care", "Behavioral Health", "Other",
];
const pageSize = 10;

// Match PDF ligatures and wrapped lines without changing the cited text.
function searchText(value: string) {
  return value.normalize("NFKC").replace(/\s+/g, " ").trim().toLowerCase();
}

function SourceExcerpts({ candidates, summary, selected, onAdd, onInspect }: {
  candidates: PolicyCriterion[];
  summary: PolicyDefinition["review_summary"];
  selected: PolicyCriterion[];
  onAdd: (criterion: PolicyCriterion) => void;
  onInspect: EditorProps["onInspect"];
}) {
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState("");
  const [start, setStart] = useState(0);
  const term = searchText(query);
  const filtered = candidates.filter(item => (!category || item.category === category)
    && (!term || searchText(item.text).includes(term) || item.id.toLowerCase() === term));
  const count = (name: string) => candidates.filter(item => item.category === name).length;
  const unclassified = summary?.unclassified_count ?? count("Unclassified");
  const end = Math.min(filtered.length, start + pageSize);
  return (
    <section className="stack mt-4 min-w-0" onChange={event => event.stopPropagation()}>
      <h2>Source excerpts ({candidates.length})</h2>
      {summary && <div className="muted text-sm">{summary.pages_scanned} pages scanned · {summary.batch_count} batches</div>}
      <p>Add relevant excerpts to the criteria below. Saving discards unselected excerpts. The full PDF stays available.</p>
      {(!!unclassified || !!summary?.skipped_batches) && (
        <div className="rounded-md bg-amber-50 p-3 text-amber-900" role="alert">
          {unclassified} unclassified. {summary?.skipped_batches ? `Skipped batches: ${summary.skipped_batches}. ` : ""}
          Review these excerpts manually.
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <label>Category
          <select value={category} onChange={event => { setCategory(event.target.value); setStart(0); }}>
            <option value="">All ({candidates.length})</option>
            {categories.map(name => <option key={name} value={name}>{name} ({count(name)})</option>)}
          </select>
        </label>
        <label>Find excerpt
          <input type="search" value={query} placeholder="Text or ID"
            onKeyDown={event => { if (event.key === "Enter") event.preventDefault(); }}
            onChange={event => { setQuery(event.target.value); setStart(0); }} />
        </label>
      </div>
      <div className="button-row justify-between">
        <span role="status">{filtered.length ? `${start + 1}–${end} of ${filtered.length}` : "No matching excerpts"}</span>
        {filtered.length > pageSize && <div className="button-row">
          <Button type="button" variant="outline" disabled={!start} onClick={() => setStart(start - pageSize)}>Previous</Button>
          <Button type="button" variant="outline" disabled={end >= filtered.length} onClick={() => setStart(end)}>Next</Button>
        </div>}
      </div>
      <div key={JSON.stringify([category, term, start])} className="max-h-96 overflow-y-auto" tabIndex={0}
        role="region" aria-label="Source excerpts">
        {filtered.slice(start, end).map(candidate => {
          const added = selected.some(rule => rule.id === candidate.id);
          return (
            <article key={candidate.id} className="border-t border-slate-200 py-3">
              <div className="button-row justify-between">
                <strong>{candidate.category}</strong>
                <button type="button" className="citation-link"
                  onClick={event => onInspect({ page: candidate.page, text: candidate.text, origin: event.currentTarget })}>
                  View page {candidate.page}
                </button>
              </div>
              <p className="my-2">{candidate.text}</p>
              <Button type="button" variant="outline" disabled={added}
                onClick={() => onAdd(candidate)}>
                {added ? "Added" : "Add"} {candidate.id}
              </Button>
            </article>
          );
        })}
      </div>
      <a href="#coverage-criteria" className="citation-link">Review criteria ({selected.length})</a>
    </section>
  );
}

export default function PolicyEditor({ definition, fixedIdentity, policyId, pageCount, busy, onInspect, onChange, onSave }: EditorProps) {
  const candidates = definition.criteria.filter(rule => rule.category);
  const [rules, setRules] = useState(() => {
    const initial = definition.criteria.length ? definition.criteria.filter(rule => !rule.category) : [emptyCriterion];
    return initial.map((criterion, key) => ({ key, criterion }));
  });

  const paths = rules.reduce((sum, rule) => sum + Math.max(1, rule.criterion.any_of.length), 0);
  const invalidPaths = rules.some(rule => rule.criterion.any_of.length > 5);

  function addRule(criterion: PolicyCriterion) {
    setRules(current => [...current, { key: (current.at(-1)?.key ?? -1) + 1, criterion }]);
    onChange();
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (invalidPaths || !rules.length) return;
    const form = new FormData(event.currentTarget);
    const field = (name: string) => String(form.get(name) ?? "").trim();
    const list = (name: string, separator: RegExp) => field(name).split(separator).map(value => value.trim()).filter(Boolean);
    onSave({
      source: fixedIdentity ? definition.source : field("source") as PolicyDefinition["source"],
      title: field("title"),
      policy_id: field("policy_id"),
      version: field("version"),
      plan_id: field("plan_id"),
      effective_date: field("effective_date"),
      service_type: field("service_type"),
      service_codes: list("service_codes", /[,\s]+/),
      scope: field("scope"),
      limitations: field("limitations"),
      criteria: rules.map(({ key }) => ({
        id: field(`id-${key}`),
        text: field(`text-${key}`),
        page: Number(field(`page-${key}`)),
        required_documents: list(`documents-${key}`, /\n/),
        supporting_pages: list(`pages-${key}`, /[,\s]+/).map(Number),
        any_of: list(`alternatives-${key}`, /\n/),
      })),
    });
  }

  return (
    <form className="policy-editor" onSubmit={submit} onChange={onChange}>
      <fieldset className="stack min-w-0" disabled={busy}>
        <h2>Review draft</h2>
        <p className="muted">AI suggestions may omit criteria. Check every page before publishing.</p>
        <label>Title<input name="title" required maxLength={200} defaultValue={definition.title} /></label>
        <div className="grid gap-x-3 gap-y-2 sm:grid-cols-2">
          <label>Source<select name="source" disabled={fixedIdentity} defaultValue={definition.source}>
            {Object.entries(policySources).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
          </select></label>
          <label>Plan ID<input name="plan_id" {...code} readOnly={fixedIdentity} defaultValue={definition.plan_id} /></label>
          <label>Policy ID<input name="policy_id" {...code} readOnly={fixedIdentity} defaultValue={definition.policy_id} /></label>
          <label>Version<input name="version" {...code} defaultValue={definition.version} /></label>
          <label>Effective date<input name="effective_date" required type="date" defaultValue={definition.effective_date} /></label>
          <label>Service type (optional)
            <select name="service_type" defaultValue={definition.service_type}>
              <option value="">Not specified</option>
              {definition.service_type && !serviceTypes.includes(definition.service_type) && (
                <option value={definition.service_type}>{definition.service_type}</option>
              )}
              {serviceTypes.map(type => <option key={type} value={type}>{type}</option>)}
            </select>
          </label>
        </div>
        <label>Service codes (comma separated)
          <input name="service_codes" required defaultValue={definition.service_codes.join(", ")} />
        </label>
        <label>Scope (optional)<textarea name="scope" maxLength={2000} defaultValue={definition.scope} /></label>
        <label>Limitations (optional)<textarea name="limitations" maxLength={2000} defaultValue={definition.limitations} /></label>
        {!!candidates.length && <SourceExcerpts candidates={candidates} summary={definition.review_summary}
          selected={rules.map(rule => rule.criterion)} onAdd={addRule} onInspect={onInspect} />}
        <h2 id="coverage-criteria" tabIndex={-1} className="mt-4">Coverage criteria ({rules.length})</h2>
        <div className="muted">Analysis paths ({paths}) · Each criterion counts as one path or one per alternative.</div>
        {rules.map(({ key, criterion }, index) => (
          <fieldset key={key} className="stack min-w-0 border-t border-slate-200 py-3">
            <div className="flex items-center justify-between">
              <h3>Criterion {index + 1}</h3>
              {(rules.length > 1 || candidates.length > 0) && <button type="button" className="citation-link" aria-label={`Remove criterion ${index + 1}`}
                onClick={() => {
                  setRules(rules.filter(rule => rule.key !== key));
                  onChange();
                }}>Remove</button>}
            </div>
            <div className="grid grid-cols-[1fr_6rem] gap-3">
              <label>Criterion ID<input name={`id-${key}`} {...code} defaultValue={criterion.id} /></label>
              <label>PDF page<input name={`page-${key}`} type="number" min={1} max={pageCount} required
                defaultValue={criterion.page} onChange={event => {
                  if (!event.target.validity.valid) return;
                  const page = event.target.valueAsNumber;
                  setRules(current => current.map(rule => rule.key === key
                    ? { key, criterion: { ...rule.criterion, page } } : rule));
                }} /></label>
            </div>
            <label>Criterion text<textarea name={`text-${key}`} required rows={3} maxLength={1000} defaultValue={criterion.text} /></label>
            <div className="button-row justify-between">
              <button className="citation-link" type="button" onClick={event => {
                const text = new FormData(event.currentTarget.form!).get(`text-${key}`);
                onInspect({ page: criterion.page, text: String(text ?? ""), origin: event.currentTarget });
              }}>View page {criterion.page}</button>
              <a href={`/api/policies/${policyId}/pdf#page=${criterion.page}`} target="_blank" rel="noopener noreferrer"
                className="citation-link">Verify this criterion in the PDF ↗</a>
            </div>
            <label>Required documents (one per line, optional)
              <textarea name={`documents-${key}`} defaultValue={criterion.required_documents.join("\n")} />
            </label>
            <small className="muted">Check each record against the cited pages. A blank list will be marked incomplete for providers.</small>
            <details open={!!criterion.supporting_pages.length || !!criterion.any_of.length}>
              <summary className="cursor-pointer">Supporting pages and alternatives</summary>
              <label>Supporting pages (comma separated)
                <input name={`pages-${key}`} defaultValue={criterion.supporting_pages.join(", ")} pattern="[0-9, ]*" />
              </label>
              <label>Alternative conditions (any one, up to 5 lines)
                <textarea name={`alternatives-${key}`} defaultValue={criterion.any_of.join("\n")} onChange={event => {
                  const any_of = event.target.value.split("\n").map(line => line.trim()).filter(Boolean);
                  setRules(current => current.map(rule => rule.key === key
                    ? { key, criterion: { ...rule.criterion, any_of } } : rule));
                }} />
              </label>
            </details>
          </fieldset>
        ))}
        {invalidPaths && <p role="alert" className="error-panel">
          Use at most 5 alternatives per criterion.
        </p>}
        <div className="button-row justify-between">
          <Button variant="outline" type="button" onClick={() => addRule(emptyCriterion)}>
            <Icon name="plus" /> Add criterion
          </Button>
          <Button type="submit" disabled={!rules.length || invalidPaths}>Save draft</Button>
        </div>
      </fieldset>
    </form>
  );
}
