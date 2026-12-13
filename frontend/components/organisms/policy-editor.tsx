import { useState, type FormEvent } from "react";
import Icon from "@/components/atoms/icon";
import { Button } from "@/components/ui/button";
import { policySources, type PolicyCriterion, type PolicyDefinition } from "@/types/policy";

const code = { required: true, maxLength: 64, pattern: "[A-Za-z0-9._\\-]+", title: "Use letters, digits, dots, underscores or hyphens." };
const emptyCriterion: PolicyCriterion = {
  id: "", text: "", page: 1, required_documents: [], supporting_pages: [], any_of: [],
};

interface EditorProps {
  definition: PolicyDefinition;
  pageCount: number;
  policyId: string;
  busy: boolean;
  onChange: () => void;
  onSave: (definition: PolicyDefinition) => void;
}

export default function PolicyEditor({ definition, policyId, pageCount, busy, onChange, onSave }: EditorProps) {
  const [rules, setRules] = useState(() => {
    const initial = definition.criteria.length ? definition.criteria : [emptyCriterion];
    return initial.map((criterion, key) => ({ key, criterion }));
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const field = (name: string) => String(form.get(name) ?? "").trim();
    const list = (name: string, separator: RegExp) => field(name).split(separator).map(value => value.trim()).filter(Boolean);
    onSave({
      source: field("source") as PolicyDefinition["source"],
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
          <label>Source<select name="source" defaultValue={definition.source}>
            {Object.entries(policySources).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
          </select></label>
          <label>Plan ID<input name="plan_id" {...code} defaultValue={definition.plan_id} /></label>
          <label>Policy ID<input name="policy_id" {...code} defaultValue={definition.policy_id} /></label>
          <label>Version<input name="version" {...code} defaultValue={definition.version} /></label>
          <label>Effective date<input name="effective_date" required type="date" defaultValue={definition.effective_date} /></label>
          <label>Service type<input name="service_type" required maxLength={64} defaultValue={definition.service_type} /></label>
        </div>
        <label>Service codes (comma separated)
          <input name="service_codes" required defaultValue={definition.service_codes.join(", ")} />
        </label>
        <label>Scope (optional)<textarea name="scope" maxLength={2000} defaultValue={definition.scope} /></label>
        <label>Limitations (optional)<textarea name="limitations" maxLength={2000} defaultValue={definition.limitations} /></label>
        <h2 className="mt-4">Coverage criteria</h2>
        {rules.map(({ key, criterion }, index) => (
          <fieldset key={key} className="stack min-w-0 border-t border-slate-200 py-3">
            <div className="flex items-center justify-between">
              <h3>Criterion {index + 1}</h3>
              {rules.length > 1 && <button type="button" className="citation-link" aria-label={`Remove criterion ${index + 1}`}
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
            <a href={`/api/policies/${policyId}/pdf#page=${criterion.page}`} target="_blank" rel="noopener noreferrer"
              className="citation-link">Verify this criterion in the PDF ↗</a>
            <label>Required documents (one per line, optional)
              <textarea name={`documents-${key}`} defaultValue={criterion.required_documents.join("\n")} />
            </label>
            <small className="muted">Check each record against the cited pages. A blank list will be marked incomplete for providers.</small>
            <details open={!!criterion.supporting_pages.length || !!criterion.any_of.length}>
              <summary className="cursor-pointer">Supporting pages and alternatives</summary>
              <label>Supporting pages (comma separated)
                <input name={`pages-${key}`} defaultValue={criterion.supporting_pages.join(", ")} pattern="[0-9, ]*" />
              </label>
              <label>Alternative conditions (any one, one per line)
                <textarea name={`alternatives-${key}`} defaultValue={criterion.any_of.join("\n")} />
              </label>
            </details>
          </fieldset>
        ))}
        <div className="button-row justify-between">
          <Button variant="outline" type="button" disabled={rules.length >= 12} onClick={() => {
            setRules([...rules, { key: rules[rules.length - 1].key + 1, criterion: emptyCriterion }]);
            onChange();
          }}><Icon name="plus" /> Add criterion</Button>
          <Button type="submit">Save draft</Button>
        </div>
      </fieldset>
    </form>
  );
}
