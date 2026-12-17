// Run against a local Next.js server. All API traffic uses synthetic responses.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mockAccounts } from "./mock-accounts.mjs";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  page.setDefaultTimeout(15000);
  let account = "systemadmin";
  const deepRun = { id: "first", started_at: "2026-12-15T10:00:00Z", state: "failed",
    completed: 0, total: 1, criteria: 0, generator: "review", judge: "judge", means: {}, error: "Fixture error." };
  const deepHistory = [deepRun, { ...deepRun, id: "legacy", state: "saved", error: null,
    means: { faithfulness: .9, contextual_precision: .8, contextual_recall: .7, answer_relevancy: .6 } }];
  let unavailable = false;
  let copilotOffline = true;
  const outage = "Copilot is unavailable. Please try again.";
  const responses = new Map([
    ["Show published policies", "No matches. Try a different policy."],
    ["What is the current backlog?", "Overdue: 1 · Due within 24 hours: 2 · Needs review: 4\nAnalysis jobs: 3 queued"],
    ["How is analysis volume trending?", "9 analyses completed. The latest 12 hours accounted for 7, compared with 2."],
  ]);
  let unauthorizedRequests = 0;
  const qualityRequests = [];
  let qualityState = "empty";
  let jobState = "idle";
  const score = (passed, total) => ({ passed, total, rate: total ? passed / total : null });
  const slice = { cases: 10, recommendation_agreement: score(10, 10), approval_recall: score(0, 0),
    false_pends: 0, unsupported_approvals: 0 };
  const candidate = {
    run_id: "44a43667-ea93-4397-9464-5dcad5b82fb1", evaluated_at: "2026-12-15T01:00:00Z",
    dataset: "core", dataset_version: "a".repeat(64), config_version: "b".repeat(64),
    scoring_version: "1", trials: 1, models: ["ollama/candidate"], search_mode: "bm25", search_backend: "postgresql",
    cases: 200, cases_evaluated: 200, error_count: 0, fallback_cases: 0, gate: "pass",
    recommendation_agreement: score(186, 200), approval_recall: score(22, 36),
    criterion_agreement: score(542, 600), gold_citation_agreement: score(559, 560),
    valid_met_citations: score(351, 351), invalid_recommendations: 0, false_pends: 14,
    unsupported_approvals: 0, case_p95_seconds: 9.2, estimated_cost_nano_usd: null,
    by_policy: [{ ...slice, key: "SYN-001@1" }], by_service: [{ ...slice, key: "SYN-SVC-001" }],
  };
  const failed = { ...candidate, run_id: "59bd45b5-200c-4588-b415-7f09a00630a6", gate: "fail",
    cases_evaluated: 199, error_count: 1, evaluated_at: "2026-12-14T01:00:00Z", models: ["ollama/older"] };
  const regression = { ...candidate, run_id: "bea33ab7-63ea-438f-82ce-3b300be12bcb", dataset: "feedback",
    cases: 1, cases_evaluated: 0, error_count: 1, gate: "not_applicable", by_service: [], by_policy: [],
    recommendation_agreement: score(0, 1), approval_recall: score(0, 1), false_pends: 0,
    criterion_agreement: score(0, 3), gold_citation_agreement: score(0, 3), valid_met_citations: score(0, 0) };
  const feedback = {
    total: 3, reasons: { unclassified: 2, missing_evidence: 1 }, candidates: { accepted: 1 },
    matrix: ["legacy", "no_analysis", "manual_review"].map(recommendation => ({ recommendation, outcome: "approved", count: 1 })),
  };
  const baseline = { baseline_id: "bc3c5644-30d5-47ac-b242-bce2ad8ab599", baseline_models: ["ollama/base"] };
  const snapshot = {
    generated_at: "2026-12-14T01:00:00Z", worker: "stalled", ollama: "unreachable",
    cases_24h: 3, success_rate: null, avg_analysis_seconds: null,
    jobs: { queued: 3, running: 0, failed: 0, completed: 0 },
    overdue: 1, due_24h: 2, needs_review: 4, trend: [2, ...Array(22).fill(0), 7],
    errors: [{ at: "2026-12-14T00:45:00Z", action: "model_call", code: "model_call_failed", outcome: "failed" }],
  };
  await page.route("**/api/**", route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/operations/quality/retrieval") {
      const scores = { hit: .88333, recall: .85, precision: .20333, mrr: .65472, ndcg: .69534 };
      return route.fulfill({ json: { questions: 60, excluded: 12, ...scores, comparison: {
        measured_at: "2026-12-17T06:13:20Z", methods: {
          bm25: { ...scores, median_ms: .053 }, medcpt: { ...scores, recall: .96667, median_ms: 56 },
          hybrid: { ...scores, median_ms: 57 }, reranked: { ...scores, mrr: .77833, median_ms: 84.05 },
        },
      } } });
    }
    if (path === "/api/operations/quality/deepeval") {
      if (account !== "systemadmin") unauthorizedRequests++;
      if (route.request().method() === "POST") {
        assert.deepEqual(route.request().postDataJSON(),
          { case_limit: 2, confirmed_generator: "review", confirmed_judge: "judge" });
        deepHistory.unshift({ ...deepRun, id: "second", total: 2, completed: 1, criteria: 3, state: "running", error: null });
        return route.fulfill({ status: 202, json: deepHistory[0] });
      }
      const params = new URL(route.request().url()).searchParams;
      const current = Number(params.get("page"));
      const size = Number(params.get("page_size"));
      assert(current >= 1 && [10, 25, 50].includes(size));
      const runs = [...deepHistory, ...Array.from({ length: 24 }, (_, i) => ({
        ...deepHistory[1], id: "older-" + i, state: "saved", error: null,
      }))];
      return route.fulfill({ json: { generator: "review", judge: "judge", blocked: null,
        history: runs.slice((current - 1) * size, current * size), page: current, page_size: size,
        total: runs.length, active: deepHistory.find(run => run.state === "running") ?? null } });
    }
    if (path === "/api/operations/quality/job/test-job/stop") {
      assert.equal(route.request().method(), "POST");
      jobState = "stopping";
      return route.fulfill({ json: {} });
    }
    if (path === "/api/operations/quality/job") {
      assert.equal(account, "systemadmin");
      if (route.request().method() === "POST") {
        assert.deepEqual(route.request().postDataJSON(), { confirmed_paid_model: "fixture",
          dataset: "edge", case_limit: 5 });
        assert.equal(jobState, "idle");
        jobState = "running";
      }
      return route.fulfill({ json: { state: jobState, total: 5, completed: 2, job_id: "test-job",
        settings: { dataset: "edge", search_mode: "bm25" },
        external_model: "fixture", run_id: jobState === "stopped" ? candidate.run_id : null } });
    }
    if (path === "/api/operations/quality") {
      if (account !== "systemadmin") unauthorizedRequests++;
      const id = new URL(route.request().url()).searchParams.get("run_id");
      qualityRequests.push(id);
      assert.equal(route.request().method(), "GET");
      if (qualityState === "offline") return route.fulfill({ status: 503 });
      if (qualityState === "empty") return route.fulfill({ json: { history: [], selected: null, comparison: null,
        feedback: { total: 0, matrix: [], reasons: {}, candidates: {} } } });
      const history = [candidate, failed, regression];
      if (id === regression.run_id) return route.fulfill({ json: { history, feedback, selected: regression, comparison: null } });
      const selected = id === failed.run_id ? failed : candidate;
      const comparison = selected === failed ?
        { ...baseline, status: "incomparable", reasons: ["runtime_errors"], warnings: [], deltas: {} } :
        { ...baseline, status: "warning", reasons: [], warnings: ["false_pends", "approval_recall"],
          deltas: { false_pends: 1, approval_recall: -1 / 36, case_p95_seconds: 0, estimated_cost_nano_usd: null } };
      return route.fulfill({ json: { history, selected, comparison, feedback } });
    }
    if (path === "/api/operations/usage") {
      const days = Number(new URL(route.request().url()).searchParams.get("days"));
      const current = { inputs: 100 * days, outputs: 21, cached: 4, measured: 1, records: 1, priced: 1, cost: 12000000 };
      return route.fulfill({ json: { current, previous: current, buckets: [current], per_job: 12000000, priced_jobs: 1, total_jobs: 2 } });
    }
    if (path === "/api/copilot/stream") {
      const respond = result => route.fulfill({
        contentType: "text/event-stream",
        body: `event: result\ndata: ${JSON.stringify(result)}\n\nevent: done\ndata: {}\n\n`,
      });
      const body = route.request().postDataJSON();
      assert.equal(body.scope, page.url().endsWith("/operations") ? "operations" : "library");
      assert.equal(body.timezone, undefined);
      if (body.question === "How is analysis volume trending?") {
        assert.equal(body.previous, "operations-plan");
        if (copilotOffline) {
          copilotOffline = false;
          return respond({ mode: "fallback", answer: outage, links: [], context: "" });
        }
      }
      return respond({ mode: "agent", answer: responses.get(body.question), links: [], context: body.scope + "-plan" });
    }
    if (path === "/api/session") return route.fulfill({ json: {
      account, role: account, capabilities: account === "systemadmin" ? ["manage_policies"] : [],
    } });
    if (path === "/api/policies") return route.fulfill({ json: { policies: [] } });
    if (path === "/api/cases") return route.fulfill({ json: { cases: [] } });
    assert.equal(path, "/api/operations");
    if (account !== "systemadmin") unauthorizedRequests++;
    return unavailable ? route.fulfill({ status: 503 }) : route.fulfill({ json: snapshot });
  });
  await mockAccounts(page);
  await page.goto("/policies");
  const nav = page.getByRole("navigation", { name: "Workbench" });
  const policies = nav.getByRole("link", { name: "Policy library" });
  const operations = nav.getByRole("link", { name: "Operations" });
  assert.equal(await policies.getAttribute("aria-current"), "page");
  const button = name => page.getByRole("button", { name, exact: true });
  await button("Copilot").click();
  await button("Show published policies").click();
  await button("Ask copilot").click();
  await page.getByRole("log").getByText(/No matches/).waitFor();
  await page.getByRole("log").getByText("AI assisted").waitFor();
  await operations.click();
  await page.locator("#copilot-drawer").waitFor({ state: "hidden" });
  await page.getByText("121", { exact: true }).first().waitFor();
  await page.getByText("1 of 2 analyses fully priced").waitFor();
  await page.getByText("Cost per analysis").locator("..").getByText("$0.012", { exact: true }).waitFor();
  await page.getByLabel("AI usage period").selectOption("7");
  await page.getByText("721", { exact: true }).first().waitFor();
  await page.getByLabel("AI usage period").selectOption("30");
  await page.getByText("3,021", { exact: true }).first().waitFor();
  await button("Copilot").click();
  await button("What is the current backlog?").click();
  await button("Ask copilot").click();
  await page.getByRole("log").getByText(/Overdue: 1 · Due within 24 hours: 2 · Needs review: 4.*3 queued/s).waitFor();
  await button("How is analysis volume trending?").click();
  await button("Ask copilot").click();
  await page.getByRole("alert").filter({ hasText: outage }).waitFor();
  assert.equal(await page.getByLabel("Question", { exact: true }).inputValue(), "How is analysis volume trending?");
  assert.equal(await page.locator(".exchange").count(), 1);
  await button("Ask copilot").click();
  await page.getByRole("log").getByText(/9 analyses completed.*latest 12 hours accounted for 7, compared with 2/).waitFor();
  await button("Close Copilot").click();
  await page.getByText("Stalled", { exact: true }).waitFor();
  await page.getByText("Unreachable", { exact: true }).waitFor();
  await page.getByText("model_call_failed").waitFor();
  assert.equal(await page.getByText("—", { exact: true }).count(), 2);
  assert.equal(await page.getByRole("link", { name: "Open Phoenix" }).getAttribute("href"),
    `http://127.0.0.1:${process.env.POLICYLENS_PHOENIX_PORT || 6006}/`);
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  const refresh = page.getByRole("button", { name: "Refresh", exact: true });
  unavailable = true;
  await refresh.click();
  await page.getByRole("alert").filter({ hasText: "Live status unavailable" }).waitFor();
  assert.equal(await page.getByText("Online", { exact: true }).count(), 0);
  Object.assign(snapshot, { worker: "active", ollama: "online", errors: [], success_rate: 100, avg_analysis_seconds: 9.1 });
  unavailable = false;
  await refresh.click();
  await page.getByText("No recent errors.").waitFor();
  await page.getByText("100%", { exact: true }).waitFor();
  await page.getByText("9.1s", { exact: true }).waitFor();
  assert.deepEqual(qualityRequests, []);
  await button("AI Quality").click();
  await page.getByText("No evaluations imported yet.").waitFor();
  await page.getByText("No final signatures recorded.").waitFor();
  const retrieval = page.getByRole("region", { name: "Retrieval Quality" });
  await retrieval.getByText(/60 questions scored · 12 excluded/).waitFor();
  for (const value of ["88.3%", "85.0%", "20.3%", "0.655", "0.695"]) {
    await retrieval.locator("dl").getByText(value, { exact: true }).waitFor();
  }
  const table = retrieval.getByRole("table", { name: "Search method comparison" });
  assert.equal(await table.getByRole("row").count(), 5);
  await table.getByRole("row", { name: /MedCPT.*96.7%/ }).waitFor();
  await table.getByRole("row", { name: /Hybrid \+ Reranker.*0.778.*84.05/ }).waitFor();
  const panel = page.getByRole("region", { name: "DeepEval" });
  await panel.getByRole("spinbutton").fill("2");
  await button("Run DeepEval").click();
  await panel.getByText(/Send masked synthetic data/).waitFor();
  await panel.getByRole("button", { name: "Cancel" }).click();
  assert.deepEqual(deepHistory.map(run => run.id), ["first", "legacy"]);
  await button("Run DeepEval").click();
  await button("Accept charges and run").click();
  await panel.getByText(/1 \/ 2 cases/).waitFor();
  const pages = panel.getByRole("navigation", { name: "DeepEval pages" });
  const history = panel.getByLabel("DeepEval history");
  await pages.getByRole("button", { name: /next/i }).click();
  await history.locator('option[value="older-7"]').waitFor({ state: "attached" });
  await panel.getByText(/1 \/ 2 cases/).waitFor();
  await pages.getByRole("button", { name: /next/i }).click();
  await history.locator('option[value="older-23"]').waitFor({ state: "attached" });
  assert.equal(await history.locator("option").count(), 7);
  assert(await pages.getByRole("button", { name: /next/i }).isDisabled());
  await pages.getByRole("combobox").selectOption("25");
  await history.locator('option[value="second"]').waitFor({ state: "attached" });
  assert.equal(await history.locator("option").count(), 26);
  function distribution(...scores) {
    const bins = Array(101).fill(0);
    for (const score of scores) bins[score]++;
    return bins;
  }
  Object.assign(deepRun, { completed: 9, total: 10, criteria: 27, means: { contextual_relevancy: .5204 },
    score_counts: { contextual_relevancy: distribution(...Array(14).fill(40), ...Array(13).fill(65)) } });
  Object.assign(deepHistory[0], { state: "saved", completed: 2, criteria: 6,
    score_counts: { faithfulness: distribution(40, 50, 50, 90, 90, 90),
      contextual_precision: distribution(88, 88, 88, 88, 88, 88),
      contextual_recall: distribution(83, 83, 83, 83, 83, 83),
      answer_relevancy: distribution(91, 91, 91, 91, 91, 91),
      contextual_relevancy: distribution(87, 87, 87, 88, 88, 88) },
    means: { faithfulness: 4.1 / 6, contextual_precision: 0.88, contextual_recall: 0.83,
      answer_relevancy: 0.91, contextual_relevancy: 0.875 } });
  for (const value of ["68.3%", "88.0%", "83.0%", "91.0%", "87.5%"]) await panel.getByText(value).waitFor();
  const faith = panel.getByRole("row", { name: /Faithfulness/ });
  const cutoff = faith.getByRole("spinbutton");
  await faith.getByText("83.3%", { exact: true }).waitFor();
  await cutoff.fill("90");
  await faith.getByText("50.0%", { exact: true }).waitFor();
  assert.deepEqual((await faith.locator("td").allTextContents()).slice(-2), ["3", "3"]);
  await cutoff.fill("101");
  await faith.getByRole("alert").waitFor();
  await cutoff.fill("0");
  await faith.getByText("100.0%", { exact: true }).waitFor();
  await panel.getByLabel("DeepEval history").selectOption("legacy");
  await panel.getByText(/This run saved averages only/).waitFor();
  await panel.getByText("Contextual relevancy", { exact: true }).waitFor();
  await panel.getByText("N/A", { exact: true }).waitFor();
  await panel.getByText("90.0%", { exact: true }).waitFor();
  await panel.getByLabel("DeepEval history").selectOption("first");
  await panel.getByText(/Fixture error/).waitFor();
  await panel.getByText(/Partial results.*9 completed cases/).waitFor();
  await panel.getByText("48.1%", { exact: true }).waitFor();
  await panel.getByLabel("DeepEval history").selectOption("");
  await page.getByRole("combobox", { name: "Dataset" }).selectOption("edge");
  await page.getByText(/BM25 · OpenAI fixture/).waitFor();
  const limit = page.getByRole("region", { name: "Evaluation settings" }).getByRole("spinbutton");
  assert.equal(await limit.inputValue(), "50");
  await limit.fill("51");
  assert(await button("Run evaluation").isDisabled());
  await limit.fill("5");
  page.once("dialog", dialog => dialog.dismiss());
  await button("Run evaluation").click();
  page.once("dialog", dialog => dialog.accept());
  await button("Run evaluation").click();
  await page.getByText(/2 \/ 5 cases/).waitFor();
  page.once("dialog", dialog => dialog.accept());
  await button("Stop evaluation").click();
  await page.getByText(/Finishing current case/).waitFor();
  assert(await button("Stopping…").isDisabled());
  qualityState = "loaded";
  jobState = "stopped";
  await page.getByText(/Partial results saved/).waitFor();
  await page.getByText("Gate · Pass").waitFor();
  await page.getByText("61.1% (22/36)").waitFor();
  await page.getByText("+1 vs baseline").waitFor();
  await page.getByText("-2.78 pp vs baseline").waitFor();
  await page.getByText("False holds increased").waitFor();
  await page.getByText("Approval recall decreased").waitFor();
  const stats = page.getByRole("region", { name: "Physician feedback" });
  await stats.getByText("Historical analysis unknown").waitFor();
  await stats.getByText("No analysis at signing").waitFor();
  await stats.getByText("Missing clinical evidence").waitFor();
  await stats.getByText("Unclassified").waitFor();
  await stats.getByText("Accepted").waitFor();
  await page.getByText("SYN-001@1").waitFor();
  await page.getByLabel("Group results by").selectOption("Service code");
  await page.getByText("SYN-SVC-001").waitFor();
  await page.getByRole("cell", { name: "N/A" }).waitFor();
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  await page.getByLabel("Evaluation history").selectOption(failed.run_id);
  await page.getByText("Gate · Fail").waitFor();
  await page.getByText("Runs cannot be compared").waitFor();
  await page.getByText("Evaluation errors recorded").waitFor();
  assert.equal(qualityRequests.at(-1), failed.run_id);
  assert.equal(await page.getByText(/vs baseline/).count(), 0);
  await page.getByLabel("Evaluation history").selectOption(regression.run_id);
  await page.getByText(/Reviewed synthetic examples/).waitFor();
  await page.getByText("Gate · Not applicable").waitFor();
  await page.getByText(/0\/1 evaluated/).waitFor();
  await stats.getByText("Accepted").waitFor();
  qualityState = "offline";
  await refresh.click();
  await page.getByRole("alert").filter({ hasText: "Evaluation history unavailable" }).waitFor();
  assert.equal(await page.getByText("Gate · Fail").count(), 0);
  await button("Overview").click();
  await page.getByText("9.1s", { exact: true }).waitFor();
  assert.equal(await operations.getAttribute("aria-current"), "page");
  await policies.click();
  await page.getByRole("heading", { name: "Policy library", exact: true }).waitFor();
  assert.equal(await policies.getAttribute("aria-current"), "page");
  await operations.click();
  await page.getByRole("heading", { name: "Operations dashboard" }).waitFor();
  account = "nurse";
  await page.goto("/operations");
  await page.getByRole("heading", { name: "Review queue", exact: true }).waitFor();
  assert.equal(unauthorizedRequests, 0);
  assert.equal(await operations.count(), 0);
} finally {
  await browser.close();
}
