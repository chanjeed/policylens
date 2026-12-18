"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { assigneeLabel } from "@/lib/assignment";
import { errorText } from "@/lib/presentation";
import { api, ApiError, casePath, post } from "@/services/api";
import type { ReviewCase } from "@/types/workbench";
import { useWorkbenchSession } from "./workbench";

interface Directory {
  assignees: { account: string; role: "nurse" | "physician" }[];
}

export default function CaseAssignment({ entry, closed }: { entry: ReviewCase; closed: boolean }) {
  const { account, role, accounts } = useWorkbenchSession();
  const client = useQueryClient();
  const current = entry.assigned_to ?? null;
  const [target, setTarget] = useState("");
  const canDelegate = role === "intake" || role === "nurse";
  const directory = useQuery({
    queryKey: ["assignees", account],
    queryFn: ({ signal }) => api<Directory>("/api/cases/assignees", { signal }),
    enabled: canDelegate && !closed,
  });
  const assign = useMutation({
    mutationFn: (assigned_to: string | null) => post(`${casePath(entry.id)}/assignment`, {
      assigned_to, expected_assigned_to: current,
    }),
    onSuccess: () => { toast.success("Assignment updated"); },
    onError: error => {
      toast.error(error instanceof ApiError && error.status === 409
        ? "The case changed. Check the latest assignment before trying again."
        : errorText(error));
    },
    onSettled: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["case", account, entry.id] }),
        client.invalidateQueries({ queryKey: ["cases", account] }),
      ]);
    },
  });
  const choices = directory.data?.assignees.filter(item => item.account !== current && item.account !== account);

  return (
    <section aria-label="Case assignment" className="mb-2 flex flex-wrap items-center gap-2 text-sm">
      <span className="mr-auto">{current && "Assigned to "}<strong>{assigneeLabel(accounts, current)}</strong></span>
      {!closed && (
        <>
          {canDelegate && directory.isError && (
            <button type="button" className="button" onClick={() => void directory.refetch()}>Retry reviewer list</button>
          )}
          {canDelegate && !!choices?.length && (
            <details className="min-w-0">
              <summary className="cursor-pointer text-indigo-700">Change reviewer</summary>
              <div className="flex flex-wrap gap-2 pt-2">
                <select className="max-w-full" aria-label="Assign reviewer" value={target} disabled={assign.isPending}
                  onChange={event => setTarget(event.target.value)}>
                  <option value="">Choose reviewer</option>
                  {choices.map(item => (
                    <option key={item.account} value={item.account}>{assigneeLabel(accounts, item.account)}</option>
                  ))}
                </select>
                <button type="button" className="button" disabled={!target || assign.isPending}
                  onClick={() => assign.mutate(target)}>Assign</button>
              </div>
            </details>
          )}
          {role !== "intake" && current !== account && (
            <button type="button" className="button" disabled={assign.isPending}
              onClick={() => assign.mutate(account)}>Assign to me</button>
          )}
          {current && (role === "intake" || current === account) && (
            <button type="button" className="button" disabled={assign.isPending}
              onClick={() => assign.mutate(null)}>Unassign</button>
          )}
        </>
      )}
    </section>
  );
}
