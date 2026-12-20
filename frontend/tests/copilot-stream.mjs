import assert from "node:assert/strict";
import { test } from "node:test";
import { readCopilot } from "../services/copilot-stream.ts";

function body(text) {
  return new ReadableStream({
    start(controller) {
      for (const byte of new TextEncoder().encode(text)) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
}

const frames = ': heartbeat\n\nevent: status\ndata: {"stage":"records"}\n\nevent: result\ndata: {"answer":"確認済み"}\n\n';

test("split UTF-8, heartbeat and completion", async () => {
  const stages = [];
  const result = await readCopilot(body((frames + "event: done\ndata: {}\n\n").replaceAll("\n", "\r\n")),
    stage => stages.push(stage));
  assert.deepEqual(stages, ["records"]);
  assert.equal(result.answer, "確認済み");
});

test("never commit an incomplete or denied turn", async () => {
  await assert.rejects(readCopilot(body(frames), () => {}), /interrupted/);
  await assert.rejects(readCopilot(body(frames + 'event: error\ndata: {"status":409}\n\n'), () => {}), /case changed/);
  await assert.rejects(readCopilot(body('event: error\ndata: {"status":401}\n\n'), () => {}), /Sign in/);
});
