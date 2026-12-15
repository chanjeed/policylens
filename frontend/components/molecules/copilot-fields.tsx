import type { CopilotAnswer } from "@/types/workbench";

export function AnswerMode({ mode, provider }: Pick<CopilotAnswer, "mode" | "provider">) {
  const name = provider === "openai" ? "OpenAI" : provider === "ollama" ? "Ollama" : "";
  return <small className="muted">
    {mode === "agent" ? `AI assisted${name ? " · " + name : ""}` : "Rule-based fallback"}
  </small>;
}

export function CopilotQuestion({ question, setQuestion, pending }: {
  question: string;
  setQuestion: (value: string) => void;
  pending: boolean;
}) {
  return <>
    <label htmlFor="question">Question</label>
    <small className="muted" id="question-help">Synthetic demo only. Do not enter real patient data.</small>
    <textarea id="question" aria-describedby="question-help" rows={2} maxLength={1000} disabled={pending}
      value={question} onChange={event => setQuestion(event.target.value)} required />
  </>;
}
