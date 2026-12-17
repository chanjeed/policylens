"use client";

import FileInput from "@/components/atoms/file-input";
import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import Badge from "@/components/atoms/badge";
import Icon from "@/components/atoms/icon";
import PolicyProgress, { useExtractionNotifications } from "@/components/molecules/policy-progress";
import { Button } from "@/components/ui/button";
import { errorText, label, timestamp } from "@/lib/presentation";
import { api, post } from "@/services/api";
import { policySources, policyStatuses, processing, type PolicySummary } from "@/types/policy";

export function UploadPolicy({ close, base }: { close: () => void; base?: PolicySummary }) {
  const router = useRouter();
  const upload = useMutation({
    mutationFn: (body: FormData) => post<PolicySummary>("/api/policies", body),
    onSuccess: ({ id }) => router.push(`/policies/${id}`),
  });
  return (
    <section className="panel intake-panel">
      <div className="panel-heading">
        <h2>{base ? "Upload new version" : "Upload policy"}</h2>
        <Button variant="icon" aria-label="Close upload" onClick={close} disabled={upload.isPending}><Icon name="close" /></Button>
      </div>
      <form className="stack" onSubmit={(event) => {
        event.preventDefault();
        upload.mutate(new FormData(event.currentTarget));
      }}>
        <p>Use public or synthetic policies only. Never upload patient records.</p>
        {base ? <>
          <input type="hidden" name="source" value={base.definition.source} />
          <input type="hidden" name="base_edition_id" value={base.id} />
          <p><strong>{base.definition.plan_id} · {base.definition.policy_id}</strong> · From version {base.definition.version}</p>
          <p>The draft will keep these IDs. Review the suggested version and effective date before publishing.</p>
        </> : <>
        <label htmlFor="source">Source</label>
        <select id="source" name="source" required defaultValue="">
          <option value="" disabled>Choose source</option>
          {Object.entries(policySources).map(([key, name]) => <option value={key} key={key}>{name}</option>)}
        </select>
        </>}
        <label htmlFor="pdf">PDF file</label>
        <FileInput id="pdf" name="file" accept="application/pdf,.pdf" aria-describedby="pdf-help" required />
        <p id="pdf-help" className="muted text-sm">Up to 40 MB and 200 pages. AI will suggest a draft for you to review.</p>
        {!base && <p className="muted text-sm">For an existing policy, open its published or retired version and select Upload new version.</p>}
        {upload.isError && <p className="error-panel" role="alert">{errorText(upload.error)}</p>}
        <Button disabled={upload.isPending}>{upload.isPending ? "Uploading…" : "Upload PDF"}</Button>
      </form>
    </section>
  );
}

export default function PolicyLibrary() {
  const [showUpload, setShowUpload] = useState(false);
  const [search, setSearch] = useState("");
  const [source, setSource] = useState("");
  const [status, setStatus] = useState("");
  const query = useQuery({
    queryKey: ["policies"],
    queryFn: ({ signal }) => api<{ policies: PolicySummary[] }>("/api/policies", { signal }),
    refetchInterval: ({ state }) => state.data?.policies.some(processing) ? 3000 : false,
  });
  const policies = query.data?.policies ?? [];
  useExtractionNotifications(policies);
  const lookup = search.trim().toLowerCase();
  const visible = policies.filter(({ definition: d, filename, status: state }) =>
    (!source || d.source === source) && (!status || state === status) &&
    [d.title, filename, d.policy_id, d.plan_id, d.service_type, ...d.service_codes]
      .some(value => value.toLowerCase().includes(lookup))
  );

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Policy library</h1>
          <p>Published policies guide new case analyses based on the plan, service and date received.</p>
        </div>
        {!showUpload && <Button onClick={() => setShowUpload(true)}><Icon name="plus" /> Upload policy</Button>}
      </div>
      {showUpload && <UploadPolicy close={() => setShowUpload(false)} />}
      <section className="panel overflow-hidden">
        <div className="queue-toolbar">
          <span className="mr-auto font-medium" role="status">
            {query.isPending ? "Loading…" : `${visible.length} of ${policies.length} versions`}
          </span>
          <label className="search-field">
            <Icon name="search" />
            <input type="search" placeholder="Title, ID, plan or service" aria-label="Find policy" value={search}
              onChange={event => setSearch(event.target.value)} />
          </label>
          <select aria-label="Filter by source" value={source} onChange={event => setSource(event.target.value)}>
            <option value="">All sources</option>
            {Object.entries(policySources).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
          </select>
          <select aria-label="Filter by status" value={status} onChange={event => setStatus(event.target.value)}>
            <option value="">All statuses</option>
            {policyStatuses.map(value => <option key={value} value={value}>{label(value)}</option>)}
          </select>
          <Button aria-label="Refresh policies" variant="icon" onClick={() => void query.refetch()} disabled={query.isFetching}>
            <Icon name="refresh" />
          </Button>
        </div>
        {query.isError && <p className="error-panel" role="alert">{errorText(query.error)}</p>}
        {query.isSuccess && !visible.length && <p className="blank">No policies match these filters.</p>}
        {!!visible.length && <div className="table-overflow">
          <table>
            <caption className="sr-only">Policy versions</caption>
            <thead><tr>
              <th>Policy</th><th>Status</th><th>Source</th><th>Plan</th><th>Effective date</th><th>Added</th>
            </tr></thead>
            <tbody>
              {visible.map(policy => {
                const { id, filename, definition: d, status, created_at } = policy;
                return (
                  <tr key={id}>
                    <td className="min-w-44 wrap-anywhere">
                      <Link className="case-link" href={`/policies/${id}`}>{d.title || filename}</Link>
                      <small>{[d.policy_id, d.version && `Version ${d.version}`].filter(Boolean).join(" · ")}</small>
                    </td>
                    <td>
                      <Badge value={status} />
                      {processing(policy) && <PolicyProgress policy={policy} compact />}
                      {policy.error_code && <Link className="case-link block" href={`/policies/${id}`}>
                        {policy.error_code === "suggestions_timeout" ? "AI timed out" : "Extraction failed"} · Review
                      </Link>}
                    </td>
                    <td>{policySources[d.source]}</td>
                    <td className="wrap-anywhere">{d.plan_id || "—"}</td>
                    <td className="whitespace-nowrap">{d.effective_date || "—"}</td>
                    <td>{timestamp(created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>}
      </section>
    </>
  );
}
