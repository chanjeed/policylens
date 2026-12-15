import { useEffect, useRef, useState } from "react";
import { post } from "@/services/api";
import { readCopilot } from "@/services/copilot-stream";

const labels: Record<string, string> = {
  selecting: "Understanding your question…",
  records: "Checking records…",
  evidence: "Reviewing clinical evidence…",
  history: "Checking patient history…",
  validating: "Verifying the answer…",
};

export function useCopilotStream(scope: string) {
  const current = useRef<AbortController | null>(null);
  const [steps, setSteps] = useState<string[]>([]);
  useEffect(() => () => current.current?.abort(), [scope]);

  async function ask<T>(path: string, payload: unknown) {
    if (process.env.NEXT_PUBLIC_COPILOT_STREAMING === "false") return post<T>(path, payload);
    const controller = new AbortController();
    current.current = controller;
    setSteps(["Connecting…"]);
    try {
      const response = await fetch(path + "/stream", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        signal: controller.signal, body: JSON.stringify(payload),
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      });
      if (!response.ok || !response.body) throw new Error(response.status === 401
        ? "Sign in again to continue." : "Unable to start Copilot. Please try again.");
      const answer = await readCopilot<T>(response.body, stage => {
        if (Object.hasOwn(labels, stage)) setSteps(old => [...old, labels[stage]]);
      });
      controller.signal.throwIfAborted();
      return answer;
    } catch (error) {
      if (controller.signal.aborted) return undefined;
      throw error;
    } finally {
      if (current.current === controller) {
        current.current = null;
        setSteps([]);
      }
    }
  }

  const progress = steps.length > 0 && <div className="copilot-progress">
    <span role="status">{steps.at(-1)}</span>
    <button type="button" className="button" onClick={() => current.current?.abort()}>Stop</button>
    {steps.length > 1 && <details><summary>Previous steps</summary>
      {steps.slice(0, -1).map((step, i) => <div key={i}>{step}</div>)}
    </details>}
  </div>;
  return { ask, progress };
}
