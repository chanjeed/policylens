import type { WorkspaceAnswer } from "@/types/workbench";

export function copilotNotice({ mode, answer }: Pick<WorkspaceAnswer, "mode" | "answer">) {
  if (!answer?.trim()) return "Copilot couldn’t verify the results. Please try again.";
  return mode === "fallback" ? answer : "";
}

export function AnswerMode({ mode, provider, fallback_reason }: Pick<WorkspaceAnswer, "mode" | "provider" | "fallback_reason">) {
  if (fallback_reason && provider === "ollama" && mode !== "fallback") {
    return <small className="block font-medium text-amber-900">OpenAI unavailable. Copilot used local Ollama.</small>;
  }
  if (mode === "page") return <small className="muted">Results</small>;
  if (mode === "clarify") return <small className="muted">Clarification</small>;
  if (mode === "fallback") return null;
  const name = provider === "openai" ? "OpenAI" : provider === "ollama" ? "Ollama" : "";
  return <small className="muted">AI assisted{name && ` · ${name}`}</small>;
}

export function SuggestedQuestions({ prompts, pending, setQuestion }: {
  prompts: string[];
  pending: boolean;
  setQuestion: (value: string) => void;
}) {
  return <>
    <p className="muted mb-1 text-sm">Suggested questions</p>
    <div className="prompt-options">
      {prompts.map(prompt => (
        <button type="button" key={prompt} disabled={pending} onClick={() => {
          setQuestion(prompt);
          document.getElementById("question")?.focus();
        }}>{prompt}</button>
      ))}
    </div>
  </>;
}

export function CopilotQuestion({ question, setQuestion, pending }: {
  question: string;
  setQuestion: (value: string) => void;
  pending: boolean;
}) {
  return <>
    <label className="sr-only" htmlFor="question">Question</label>
    <small className="muted" id="question-help">Synthetic demo only. Do not enter real patient data.</small>
    <textarea id="question" placeholder="Ask Copilot" aria-describedby="question-help" rows={2} maxLength={1000} disabled={pending}
      value={question} onChange={event => setQuestion(event.target.value)} required />
  </>;
}
