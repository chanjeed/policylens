import { useEffect, useRef, useState } from "react";
import { post } from "@/services/api";
import { CopilotChanged, readCopilot } from "@/services/copilot-stream";

const labels: Record<string, string> = {
  selecting: "Understanding your question…",
  records: "Checking records…",
  evidence: "Reviewing clinical evidence…",
  history: "Checking patient history…",
  validating: "Verifying the answer…",
};

export function useCopilotStream(scope: string) {
  const current = useRef<AbortController | null>(null);
  const [status, setStatus] = useState("");
  useEffect(() => () => current.current?.abort(), [scope]);

  async function ask<T>(path: string, payload: unknown) {
    if (process.env.NEXT_PUBLIC_COPILOT_STREAMING === "false") return post<T>(path, payload);
    const controller = new AbortController();
    current.current = controller;
    setStatus("Connecting…");
    try {
      const response = await fetch(path + "/stream", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        signal: controller.signal, body: JSON.stringify(payload),
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      });
      if (response.status === 409) throw new CopilotChanged();
      if (!response.ok || !response.body) throw new Error(response.status === 401
        ? "Sign in again to continue." : "Unable to start Copilot. Please try again.");
      const answer = await readCopilot<T>(response.body, stage => {
        if (Object.hasOwn(labels, stage)) setStatus(labels[stage]);
      });
      controller.signal.throwIfAborted();
      return answer;
    } catch (error) {
      if (controller.signal.aborted) return undefined;
      throw error;
    } finally {
      if (current.current === controller) {
        current.current = null;
        setStatus("");
      }
    }
  }

  const progress = status && <div className="copilot-progress">
    <span role="status">{status}</span>
    <button type="button" className="button" onClick={() => current.current?.abort()}>Stop</button>
  </div>;
  return { ask, progress };
}
