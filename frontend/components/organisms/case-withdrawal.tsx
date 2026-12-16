"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { toast } from "sonner";
import { caseId, caseService, errorText } from "@/lib/presentation";
import { ApiError, casePath, post } from "@/services/api";
import type { ReviewCase } from "@/types/workbench";
import { useWorkbenchSession } from "./workbench";

export default function CaseWithdrawal({ entry, offline }: { entry: ReviewCase; offline: boolean }) {
  const { account, role } = useWorkbenchSession();
  const client = useQueryClient();
  const dialog = useRef<HTMLDialogElement>(null);
  const [reason, setReason] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const queryKey = ["case", account, entry.id];
  const withdraw = useMutation({
    mutationFn: () => post(`${casePath(entry.id)}/withdraw`, {
      reason: reason.trim(), requester_confirmed: confirmed,
    }),
    onSuccess: async () => {
      await client.cancelQueries({ queryKey });
      client.setQueryData<ReviewCase>(queryKey, current => current && {
        ...current, status: "withdrawn", reason: "Request withdrawn. No further action is needed.",
      });
      void client.invalidateQueries({ queryKey });
      void client.invalidateQueries({ queryKey: ["cases"] });
      toast.success("Request withdrawn.");
    },
    onError: error => {
      if (error instanceof ApiError && error.status === 409) {
        void client.invalidateQueries({ queryKey });
        void client.invalidateQueries({ queryKey: ["cases"] });
      }
    },
  });
  const disabled = offline || withdraw.isPending || !reason.trim() || (role === "intake" && !confirmed);
  return (
    <>
      <button type="button" className="button" disabled={offline} onClick={() => dialog.current?.showModal()}>
        Withdraw request
      </button>
      <dialog ref={dialog} aria-labelledby="withdraw-title"
        className="m-auto w-[min(30rem,92vw)] rounded-xl bg-white p-5 text-slate-900 shadow-xl backdrop:bg-slate-900/40"
        onCancel={event => { if (withdraw.isPending) event.preventDefault(); }}
        onClose={() => { setReason(""); setConfirmed(false); withdraw.reset(); }}>
        <form className="stack break-words" onSubmit={event => {
          event.preventDefault();
          if (!disabled) withdraw.mutate();
        }}>
          <h2 id="withdraw-title">Withdraw request {caseId(entry)}?</h2>
          <p>This ends review for {caseService(entry)}. The case and its history will be kept. This cannot be undone.</p>
          <label htmlFor="withdraw-reason">Reason for withdrawal</label>
          <textarea id="withdraw-reason" required maxLength={2000} rows={3} value={reason}
            disabled={withdraw.isPending} onChange={event => setReason(event.target.value)}
            placeholder="Omit patient names and other personal identifiers." />
          {role === "intake" && <label className="flex items-start gap-2">
            <input type="checkbox" required checked={confirmed} disabled={withdraw.isPending}
              onChange={event => setConfirmed(event.target.checked)} />
            I confirm the submitting provider requested this withdrawal.
          </label>}
          {withdraw.isError && <p role="alert" className="error-panel">{errorText(withdraw.error)}</p>}
          {offline && <p role="alert">Refresh this case before withdrawing.</p>}
          <div className="button-row">
            <button type="button" className="button" disabled={withdraw.isPending} onClick={() => dialog.current?.close()}>Cancel</button>
            <button type="submit" className="button primary" disabled={disabled}>
              {withdraw.isPending ? "Withdrawing…" : "Confirm withdrawal"}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
