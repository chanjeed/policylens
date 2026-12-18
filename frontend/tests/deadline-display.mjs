import assert from "node:assert/strict";
import { test } from "node:test";
import { deadlineDisplay, tone } from "../lib/presentation.ts";

test("deadline labels distinguish elapsed time from time left at the 24-hour boundary", () => {
  const now = Date.UTC(2026, 11, 18);
  const due = minutes => deadlineDisplay(new Date(now + minutes * 60000).toISOString(), now);
  assert.deepEqual(due(0), { text: "Overdue", className: "deadline-risk" });
  assert.equal(due(-135).text, "Overdue by 2h 15 min");
  assert.equal(due(45).text, "Due in 45 min");
  assert.deepEqual(due(1440), { text: "Due in 24h", className: "deadline-soon" });
  assert.equal(due(1441).className, "");
  assert.equal(due(2880).text, "Due in 2d");
  for (const value of [null, "invalid"]) assert.equal(deadlineDisplay(value, now).text, "Deadline unavailable");
});

test("AI recommendations remain distinct from recorded approvals", () => {
  assert.equal(tone("ready"), tone("approve"));
  assert.notEqual(tone("ready"), tone("approved"));
  assert.equal(tone("analyzing"), "progress");
});
