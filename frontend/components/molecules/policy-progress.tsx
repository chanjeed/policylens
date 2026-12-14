"use client";

import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { processing, type PolicySummary } from "@/types/policy";

export function useExtractionNotifications(policies: PolicySummary[]) {
  const active = useRef(new Set<string>());
  useEffect(() => {
    for (const policy of policies) {
      if (!active.current.has(policy.id) || processing(policy)) continue;
      if (policy.error_code) toast.error(`Extraction failed · ${policy.filename}`);
      else if (policy.status === "draft") toast.success(`Draft ready · ${policy.filename}`);
    }
    active.current = new Set(policies.filter(processing).map(policy => policy.id));
  }, [policies]);
}

function duration(seconds: number) {
  return `${Math.floor(seconds / 60)}m ${String(seconds % 60).padStart(2, "0")}s`;
}

const stages = {
  reading: "Reading PDF",
  analyzing: "Analyzing policy · Attempt 1 of 2",
  retrying: "Retrying automatically · Attempt 2 of 2",
};

export default function PolicyProgress({ policy, compact = false }: { policy: PolicySummary; compact?: boolean }) {
  const [now, setNow] = useState(Date.now);
  const { extraction_stage: stage, estimated_duration_seconds: estimate } = policy;
  const queued = policy.status === "pending";
  useEffect(() => {
    if (queued) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [queued]);

  const elapsedSince = (iso?: string | null) => Math.max(0, Math.floor((now - Date.parse(iso ?? "")) / 1000));
  const elapsed = elapsedSince(policy.extraction_started_at);
  const analyzing = stage === "analyzing" || stage === "retrying";
  const remaining = (policy.extraction_timeout_seconds ?? 150) - elapsedSince(policy.extraction_stage_started_at);
  const batch = analyzing && policy.extraction_batch && policy.extraction_batch_count
    ? ` · Batch ${policy.extraction_batch} of ${policy.extraction_batch_count}` : "";
  const title = queued ? "Waiting for a worker" : stage ? stages[stage] + batch : "Preparing draft";
  const timing = !queued && Number.isFinite(elapsed) && (
    <div className="tabular-nums text-sm" role="timer">
      Elapsed {duration(elapsed)}
      {estimate && estimate > 0 ? (elapsed < estimate
        ? ` · About ${duration(Math.ceil(estimate - elapsed))} left`
        : " · Taking longer than usual") : null}
      {analyzing && Number.isFinite(remaining) && (
        <div>{remaining > 0 ? `Attempt timeout in ${duration(remaining)}` : "Waiting for status update…"}</div>
      )}
    </div>
  );

  if (compact) return <div className="mt-1 text-sm"><div role="status">{title}</div>{timing}</div>;
  return (
    <section className="space-y-3 rounded-lg bg-indigo-50 p-4 text-indigo-950">
      <h2 role="status">{title}</h2>
      <ol className="space-y-1 text-sm">
        <li>✓ PDF uploaded</li>
        <li>{analyzing ? "✓ Text extracted" : "2. Extract text"}</li>
        <li>3. Analyze policy and prepare draft</li>
      </ol>
      {timing}
      <p className="text-sm">
        {queued ? "Timing starts when a worker picks up this PDF."
          : estimate ? "Timing is based on recent successful extractions."
          : "There is not enough history to estimate completion yet."}
        {stage === "analyzing" && " If this attempt times out, we’ll retry once."}
        {stage === "retrying" && " The first attempt timed out."}
      </p>
      <p className="text-sm">This page updates automatically. You can follow progress in the policy library.</p>
    </section>
  );
}
