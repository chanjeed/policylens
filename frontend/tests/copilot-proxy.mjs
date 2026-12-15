// Run from frontend/ with no other Next dev server using this checkout.
import { createServer } from "node:http";
import { once } from "node:events";
import assert from "node:assert/strict";
import next from "next";

let finished = false;
const mock = createServer((req, res) => {
  res.writeHead(200, {
    "Content-Type": "text/event-stream",
    "Cache-Control": "private, no-store, no-transform",
    "X-Accel-Buffering": "no",
  });
  res.write("event: started\ndata: {}\n\n");
  setTimeout(() => {
    finished = true;
    res.end("event: done\ndata: {}\n\n");
  }, 1500);
});
mock.listen(0, "127.0.0.1");
await once(mock, "listening");
process.env.POLICYLENS_API_ORIGIN = "http://127.0.0.1:" + mock.address().port;
process.env.NEXT_TELEMETRY_DISABLED = "1";
const server = createServer();
server.listen(0, "127.0.0.1");
await once(server, "listening");
const port = server.address().port;
const app = next({ dev: true, hostname: "127.0.0.1", port });
try {
  await app.prepare();
  server.on("request", app.getRequestHandler());
  const response = await fetch("http://127.0.0.1:" + port + "/api/copilot/stream", {
    method: "POST", signal: AbortSignal.timeout(20000),
  });
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let text = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if (!text) assert.equal(finished, false, "Proxy buffered the first event");
    text += value;
  }
  assert.match(text, /started[\s\S]*done/);
  console.log("Next.js delivered progress before completion");
} catch (error) {
  console.error(error);
  process.exitCode = 1;
} finally {
  for (const service of [mock, server]) {
    service.close();
    service.closeAllConnections();
  }
  await app.close();
  process.exit(process.exitCode ?? 0);
}
