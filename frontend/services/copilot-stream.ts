export class CopilotChanged extends Error {
  constructor() {
    super("The case changed. Check the latest review before asking again.");
  }
}

export async function readCopilot<T>(body: ReadableStream<Uint8Array>, stage: (s: string) => void) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: T | undefined;
  try {
    for (;;) {
      const chunk = await reader.read();
      if (chunk.done) throw new Error("The response was interrupted. Please try again.");
      buffer += decoder.decode(chunk.value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        if (frame.startsWith(":")) continue;
        const lines = frame.split(/\r?\n/);
        const event = lines.find(line => line.startsWith("event:"))?.slice(6).trim();
        const data = JSON.parse(lines.filter(line => line.startsWith("data:"))
          .map(line => line.slice(5)).join("\n"));
        if (event === "status") stage(data.stage);
        if (event === "result") result = data;
        if (event === "done" && result) return result;
        if (event === "error" && data.status === 409) throw new CopilotChanged();
        if (event === "error") throw new Error(data.status === 401
          ? "Sign in again to continue." : "Unable to verify the response. Refresh and try again.");
      }
    }
  } finally {
    reader.releaseLock();
  }
}
