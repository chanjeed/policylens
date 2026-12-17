"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import Badge from "@/components/atoms/badge";
import Icon from "@/components/atoms/icon";
import PolicyProgress, { useExtractionNotifications } from "@/components/molecules/policy-progress";
import { Button } from "@/components/ui/button";
import { errorText } from "@/lib/presentation";
import { api, post } from "@/services/api";
import { policySources, processing, type PolicyDefinition, type PolicyRecord } from "@/types/policy";
import PolicyEditor from "./policy-editor";
import PolicyVersions from "./policy-versions";
import PolicyPreview, { type SourceSelection } from "./policy-preview";
import "./policy.css";

function PolicyOverview({ definition: d }: { definition: PolicyDefinition }) {
  return (
    <>
      <dl className="field-grid">
        <div><dt>Policy ID</dt><dd>{d.policy_id}</dd></div>
        <div><dt>Version</dt><dd>{d.version}</dd></div>
        <div><dt>Plan</dt><dd>{d.plan_id}</dd></div>
        <div><dt>Effective date</dt><dd>{d.effective_date}</dd></div>
        <div><dt>Service type</dt><dd>{d.service_type || "Not specified"}</dd></div>
        <div><dt>Service codes</dt><dd>{d.service_codes.join(", ")}</dd></div>
      </dl>
      {d.scope && <p className="mt-4"><strong>Scope</strong> · {d.scope}</p>}
      {d.limitations && <p><strong>Limitations</strong> · {d.limitations}</p>}
      <h2 className="mt-6 mb-3">Coverage criteria</h2>
      <ol className="criterion-list">
        {d.criteria.map(rule => (
          <li key={rule.id}>
            <div className="criterion-heading"><strong>{rule.id}</strong>
              <span className="muted">p. {[rule.page, ...rule.supporting_pages].join(", ")}</span>
            </div>
            <p>{rule.text}</p>
            {!!rule.required_documents.length && <p className="muted">Required · {rule.required_documents.join(", ")}</p>}
            {!!rule.any_of.length && <>
              <p>Any of the following</p>
              <ul className="missing-list">{rule.any_of.map((text, i) => <li key={i}>{text}</li>)}</ul>
            </>}
          </li>
        ))}
      </ol>
    </>
  );
}

type Change = "publish" | "retire" | "retry" | "delete" | PolicyDefinition;

function PolicyReview({ policy, reload, onInspect }: {
  policy: PolicyRecord;
  reload: () => Promise<unknown>;
  onInspect: (selection: SourceSelection) => void;
}) {
  const { id, revision, status, definition, error_code } = policy;
  const router = useRouter();
  const client = useQueryClient();
  const [dirty, setDirty] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const missingFields = !definition.title || !definition.policy_id || !definition.plan_id || !definition.version
    || !definition.effective_date || !definition.service_codes.length || !definition.criteria.length;
  const needsSave = status === "draft" && (dirty || missingFields || !!definition.review_summary
    || definition.criteria.some(rule => rule.category));
  const path = `/api/policies/${id}`;
  const change = useMutation({
    mutationFn: (action: Change) => {
      if (typeof action !== "string") {
        return api(path, { method: "PUT", body: JSON.stringify({ revision, definition: action }) });
      }
      if (action === "delete") return post(`${path}/delete`, { revision, confirmed: true });
      return post(`${path}/${action}`, action === "publish" ? { revision, confirmed } : { revision });
    },
    onSuccess: async (_, action) => {
      if (action === "delete") {
        client.removeQueries({ queryKey: ["policies", id] });
        client.removeQueries({ queryKey: ["policies"], exact: true });
        toast.success("Policy version deleted");
        router.replace("/policies");
        return;
      }
      const messages = { publish: "Policy published", retire: "Policy retired", retry: "Extraction queued" };
      toast.success(typeof action === "string" ? messages[action] : "Draft saved");
      await reload();
      setDirty(false);
      setConfirmed(false);
    },
  });

  return (
    <section className="panel detail-panel min-w-0">
      {definition.source === "cms" && (
        <p className="mb-4 rounded-md bg-amber-50 p-3 text-amber-900">
          CMS examples use demo service codes. A clinician must review each case.
        </p>
      )}
      {processing(policy) && <PolicyProgress policy={policy} />}
      {(status === "published" || status === "retired" || (status === "draft" && definition.plan_id && definition.policy_id)) &&
        <PolicyVersions policy={policy} dirty={dirty} />}
      {error_code && (status === "draft" || status === "failed") && (
        <div className="error-panel mb-4" role="alert">
          <p>{error_code === "suggestions_timeout" ? "AI extraction timed out twice. The PDF text is available."
            : error_code === "ocr_unavailable" ? "Text recognition is unavailable. Try again later."
            : status === "failed" ? "The PDF could not be read. Check the document or upload a new PDF."
            : "AI could not suggest policy details. Enter them manually or retry extraction."}</p>
          <Button variant="outline" className="mt-3" disabled={dirty || change.isPending}
            onClick={() => change.mutate("retry")}>Retry extraction</Button>
          {dirty && <p>Retry is disabled to protect your unsaved edits. Reload to discard them and retry.</p>}
        </div>
      )}
      {status === "published" && (
        <p role="status" className="mb-4 rounded-md bg-slate-50 p-3 text-sm">
          {policy.index_status === "ready" ? "Search index ready for this version."
            : policy.index_status === "retrying" ? "Indexing interrupted. The worker will retry automatically."
            : "Preparing the search index. Review can continue using the original pages."}
        </p>
      )}
      {status === "draft" && (
        <PolicyEditor definition={definition} fixedIdentity={!!policy.base_edition_id} policyId={id} pageCount={policy.pages.length} busy={change.isPending}
          onInspect={onInspect} onChange={() => { setDirty(true); setConfirmed(false); }} onSave={change.mutate} />
      )}
      {(status === "published" || status === "retired") && <PolicyOverview definition={definition} />}

      {(status === "draft" || status === "retired") && (
        <div className="action-form stack">
          {needsSave ? <p className="muted">Complete and save the draft before publishing.</p> : (
            <label className="flex items-start gap-2">
              <input className="policy-confirmation" type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />
              I checked the full PDF, coverage criteria, limitations, required documents and effective date for this version.
            </label>
          )}
          <Button disabled={!confirmed || needsSave || change.isPending} onClick={() => change.mutate("publish")}>
            {status === "retired" ? "Restore" : "Publish"}
          </Button>
        </div>
      )}
      {status === "published" && (
        <div className="action-form">
          <Button variant="outline" disabled={change.isPending} onClick={() => {
            if (window.confirm("Retire this version? New analyses will no longer use it. Existing results will remain unchanged.")) {
              change.mutate("retire");
            }
          }}>Retire</Button>
        </div>
      )}
      {["pending", "draft", "failed", "retired"].includes(status) && (
        <div className="action-form">
          <Button variant="outline" className="text-red-700" disabled={change.isPending} onClick={() => {
            const label = definition.version ? `${policy.filename} (version ${definition.version})` : policy.filename;
            if (window.confirm(`Permanently delete ${label}? This removes this version and its PDF. This cannot be undone.`)) {
              change.mutate("delete");
            }
          }}>Delete</Button>
        </div>
      )}
      {change.isError && <p className="error-panel mt-3" role="alert">{errorText(change.error)}</p>}
    </section>
  );
}

function PolicyWorkspace({ policy, reload }: { policy: PolicyRecord; reload: () => Promise<unknown> }) {
  const [selection, setSelection] = useState<SourceSelection>();
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <PolicyReview policy={policy} reload={reload} onInspect={setSelection} />
      <PolicyPreview policy={policy} selection={selection} />
    </div>
  );
}

export default function PolicyDetail({ id }: { id: string }) {
  const query = useQuery({
    queryKey: ["policies", id],
    queryFn: ({ signal }) => api<PolicyRecord>(`/api/policies/${encodeURIComponent(id)}`, { signal }),
    refetchInterval: ({ state: { data } }) => data && (processing(data)
      || (data.status === "published" && data.index_status !== "ready")) ? 3000 : false,
    refetchOnWindowFocus: false,
  });
  const policy = query.data;
  useExtractionNotifications(policy ? [policy] : []);
  return (
    <div className="wrap-anywhere">
      <Link href="/policies" className="back-link"><Icon name="back" /> Policy library</Link>
      {query.isError && <div className="error-panel" role="alert">
        {errorText(query.error)} <Button variant="outline" onClick={() => void query.refetch()}>Reload</Button>
      </div>}
      {query.isPending && <p role="status" className="panel blank">Loading policy…</p>}
      {policy && <>
        <div className="page-heading case-heading">
          <div>
            <h1>{policy.definition.title || policy.filename}</h1>
            <p>{policySources[policy.definition.source]} · {policy.filename}</p>
          </div>
          <Badge value={policy.status} />
        </div>
        <PolicyWorkspace key={`${policy.id}-${policy.revision}`} policy={policy} reload={query.refetch} />
      </>}
    </div>
  );
}
