"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { errorText, label, timestamp } from "@/lib/presentation";
import { api, casePath, post } from "@/services/api";
import { useWorkbenchSession } from "./workbench";

interface ReviewerNote {
  id: string;
  account: string;
  role: "nurse" | "physician";
  created_at: string;
  text: string;
}

const limit = 2000;

export default function ReviewerNotes({ caseId, active }: { caseId: string; active: boolean }) {
  const { account } = useWorkbenchSession();
  const client = useQueryClient();
  const [draft, setDraft] = useState("");
  const path = `${casePath(caseId)}/reviewer-notes`;
  const queryKey = ["reviewer-notes", account, caseId];
  const notes = useQuery({
    queryKey,
    queryFn: ({ signal }) => api<{ notes: ReviewerNote[] }>(path, { signal }),
    enabled: active,
    refetchInterval: 10_000,
  });
  const add = useMutation({
    mutationFn: (text: string) => post<ReviewerNote>(path, { text }),
    onSuccess: () => {
      setDraft("");
      void client.invalidateQueries({ queryKey: ["case", account, caseId] });
      return client.invalidateQueries({ queryKey });
    },
  });

  if (!active) return null;
  const text = draft.trim();
  const length = Array.from(text).length;
  const canAdd = length > 0 && length <= limit && !add.isPending;

  return (
    <section className="panel detail-panel" aria-labelledby="notes-heading">
      <div className="section-heading">
        <div>
          <h2 id="notes-heading">Reviewer Notes</h2>
          <p className="muted">Only nurses and physicians can see these notes. Saved notes cannot be edited or deleted.</p>
        </div>
      </div>
      {notes.isPending && <p role="status">Loading notes…</p>}
      {notes.isError && (
        <div className="error-panel">
          <p role="alert">Could not load notes. {errorText(notes.error)}</p>
          <button type="button" className="button" onClick={() => void notes.refetch()}>Retry</button>
        </div>
      )}
      {notes.data && (
        <>
          {notes.data.notes.length === 0 ? <p className="muted">No notes yet.</p> : (
            <ol className="history-list">
              {notes.data.notes.map(note => (
                <li key={note.id}>
                  <div className="flex-wrap">
                    <strong>{note.account} · {label(note.role)}</strong>
                    <time dateTime={note.created_at}>{timestamp(note.created_at)}</time>
                  </div>
                  <p className="whitespace-pre-wrap">{note.text}</p>
                </li>
              ))}
            </ol>
          )}
          <form className="stack mt-4" onSubmit={event => {
            event.preventDefault();
            if (canAdd) add.mutate(text);
          }}>
            <label htmlFor="reviewer-note">New note</label>
            <textarea id="reviewer-note" rows={4} required value={draft} disabled={add.isPending}
              aria-describedby="note-count" aria-invalid={length > limit}
              onChange={event => {
                setDraft(event.target.value);
                if (add.isError || add.isSuccess) add.reset();
              }} />
            <div className="button-row items-center justify-between">
              <button type="submit" className="button primary" disabled={!canAdd}>
                {add.isPending ? "Adding…" : "Add note"}
              </button>
              <small id="note-count" className={length > limit ? "deadline-risk" : "muted"}>{length} / {limit} characters</small>
            </div>
            {add.isError && <p className="error-panel" role="alert">{errorText(add.error)}</p>}
            {add.isSuccess && <p className="muted" role="status">Note added.</p>}
          </form>
        </>
      )}
    </section>
  );
}
