import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { errorText } from "@/lib/presentation";
import { api, post } from "@/services/api";
import type { PolicyCriterion, PolicyDefinition, PolicySummary } from "@/types/policy";
import { UploadPolicy } from "./policy-library";

const fields = [
  ["version", "Version"], ["effective_date", "Effective date"], ["title", "Title"],
  ["source", "Source"], ["service_type", "Service type"], ["service_codes", "Service codes"],
  ["scope", "Scope"], ["limitations", "Limitations"],
] as const;

function describe(rule: PolicyCriterion) {
  return [
    rule.text, "Pages " + [rule.page, ...rule.supporting_pages].join(", "),
    ...rule.required_documents.map(text => "Required · " + text),
    ...rule.any_of.map(text => "Alternative · " + text),
  ].join("\n");
}

function differences(before: PolicyDefinition, after: PolicyDefinition) {
  const rows: [string, string, string][] = [];
  const format = (value: string | string[]) => Array.isArray(value) ? value.join(", ") : value;
  for (const [key, label] of fields) {
    const left = format(before[key]), right = format(after[key]);
    if (left !== right) rows.push([label, left, right]);
  }
  const oldRules = new Map(before.criteria.map(rule => [rule.id, describe(rule)]));
  const newRules = new Map(after.criteria.map(rule => [rule.id, describe(rule)]));
  for (const id of new Set([...oldRules.keys(), ...newRules.keys()])) {
    const left = oldRules.get(id), right = newRules.get(id);
    if (left !== right) rows.push([`${id} · ${!left ? "Added" : !right ? "Removed" : "Changed"}`, left ?? "", right ?? ""]);
  }
  return rows;
}

export default function PolicyVersions({ policy, dirty }: { policy: PolicySummary; dirty: boolean }) {
  const [upload, setUpload] = useState(false);
  const [selection, setSelection] = useState("");
  const { definition, status } = policy;
  const router = useRouter();
  const copy = useMutation({
    mutationFn: () => post<PolicySummary>(`/api/policies/${policy.id}/copy`, { revision: policy.revision }),
    onSuccess: draft => router.push(`/policies/${draft.id}`),
  });
  const query = useQuery({
    queryKey: ["policies"],
    queryFn: ({ signal }) => api<{ policies: PolicySummary[] }>("/api/policies", { signal }),
    refetchOnWindowFocus: false,
  });
  const versions = (query.data?.policies ?? []).filter(({ definition: d, status }) =>
    (status === "published" || status === "retired") &&
    d.plan_id.toUpperCase() === definition.plan_id.toUpperCase() &&
    d.policy_id.toUpperCase() === definition.policy_id.toUpperCase()
  ).sort((a, b) => b.definition.effective_date.localeCompare(a.definition.effective_date));
  const others = versions.filter(item => item.id !== policy.id);
  const base = others.find(item => item.id === (selection || policy.base_edition_id)) ?? others[0];
  if (status === "draft" && !others.length && !query.isError && !policy.base_edition_id) return null;
  return (
    <section className="stack mb-5 border-b pb-4">
      {status === "published" && !upload && <>
        <Button disabled={copy.isPending || copy.isSuccess} onClick={() => copy.mutate()}>
          {copy.isPending ? "Creating draft…" : "Edit as new version"}
        </Button>
        <p className="muted text-sm">Reuse this PDF and its reviewed criteria in a new draft. The published version stays unchanged.</p>
        {copy.isError && <p role="alert" className="error-panel">{errorText(copy.error)}</p>}
      </>}
      {status === "draft" && policy.base_edition_id && !definition.effective_date && !dirty &&
        <p role="status">Enter a new effective date and save your changes before publishing.</p>}
      {status !== "draft" && (upload
        ? <UploadPolicy base={policy} close={() => setUpload(false)} />
        : <Button variant="outline" disabled={copy.isPending} onClick={() => setUpload(true)}>Upload new version</Button>)}
      {query.isError && <p role="alert">{errorText(query.error)}</p>}
      {query.isPending && <p role="status">Loading versions…</p>}
      {versions.length > 0 && <details>
        <summary className="cursor-pointer font-medium">Version history ({versions.length})</summary>
        <ul className="mt-2 space-y-2">
          {versions.map(item => <li key={item.id}>
            {item.id === policy.id ? <strong>Version {item.definition.version} (viewing)</strong>
              : <Link className="underline" href={`/policies/${item.id}`}>Version {item.definition.version}</Link>}
            {" · "}{item.status} · {item.definition.effective_date}
          </li>)}
        </ul>
      </details>}
      {policy.base_edition_id && query.isSuccess && !others.some(item => item.id === policy.base_edition_id) &&
        <p role="status">The original version is no longer available.</p>}
      {base && <details>
        <summary className="cursor-pointer font-medium">Compare versions</summary>
        <label className="mt-3 grid gap-1">Compare against
          <select value={base.id} onChange={event => setSelection(event.target.value)}>
            {others.map(item => <option key={item.id} value={item.id}>
              Version {item.definition.version} · {item.definition.effective_date} · {item.status}
            </option>)}
          </select>
        </label>
        {dirty && <p role="status">Save the draft to include your latest edits.</p>}
        <div className="mt-3 grid grid-cols-2 gap-3 text-sm">
          <strong>Version {base.definition.version}</strong>
          <strong>{status === "draft" ? "Saved draft" : "Version"} {definition.version}</strong>
        </div>
        {differences(base.definition, definition).map(([label, left, right]) =>
          <div key={label} className="mt-3 border-t pt-2 text-sm">
            <strong>{label}</strong>
            <div className="grid grid-cols-2 gap-3 whitespace-pre-wrap">
              <p>{left || "—"}</p><p>{right || "—"}</p>
            </div>
          </div>)}
      </details>}
    </section>
  );
}
