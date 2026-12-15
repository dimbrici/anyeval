// Tests for import-traces.ts. No network except a local server on 127.0.0.1.

import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import {
  attributes, buildTrace, formatSummary, getOrCreateExperiment, ImportError, loadSpans, main,
  SPAN_TYPES, statusCode, summarize, toOtlp, type Opener,
} from "../import-traces.ts";

const TRACE = "a".repeat(32);

function span(sid: string, kind: string, start: number, end: number,
  { parent = null, name = null, ...attrs }: { parent?: string | null; name?: string | null; [k: string]: unknown } = {}) {
  return {
    trace: TRACE, span: sid.length === 1 ? sid.repeat(16) : sid,
    parent: parent && parent.length === 1 ? parent.repeat(16) : parent,
    name: name || `${kind}-${sid}`, kind, start, end, attrs,
  };
}

function write(path: string, spans: unknown[], extra: string[] = []) {
  const lines = [...spans.map((s) => JSON.stringify(s)), ...extra];
  writeFileSync(path, lines.join("\n") + "\n");
}

/** A fresh temp dir (pytest's tmp_path), removed when the test ends. */
function tmpPath(t: TestContext): string {
  const dir = mkdtempSync(join(tmpdir(), "import-traces-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

/**
 * One trial: two sessions (main uses a tool, which runs a child session)
 * plus a helper check that happens while the tool runs.
 */
function trial(t: TestContext): string {
  const d = join(tmpPath(t), "trial-one");
  mkdirSync(d);
  // times in ms; main session 0..20000
  const main = [
    span("1", "session", 0, 20000, { agent: "main" }),
    span("2", "turn", 0, 20000, { parent: "1" }),
    span("3", "llm", 0, 4000, { parent: "2" }),
    span("4", "tool", 4000, 14000, { parent: "2", tool: "subagent" }),
    span("5", "llm", 14000, 16000, { parent: "2" }),
    span("6", "tool", 16000, 19000, { parent: "2", tool: "bash", exit_code: 1 }),
  ];
  // child session runs inside tool 4 (4000..14000), parent null
  const child = [
    span("a", "session", 5000, 13000, { agent: "child" }),
    span("b", "llm", 5000, 8000, { parent: "a" }),
    span("c", "tool", 8000, 12000, { parent: "a", tool: "bash" }),
    span("d", "tool", 9000, 10000, { parent: "c", tool: "inner" }),
  ];
  const helpers = [span("e", "check", 6000, 7000, { name: "merge", exit_code: 0 })];
  write(join(d, "100-main.spans.jsonl"), main, ["", "not json", '{"x":1}']);
  write(join(d, "200-child.spans.jsonl"), child);
  write(join(d, "helpers.spans.jsonl"), helpers);
  return d;
}

const approx = (actual: number, expected: number) =>
  assert.ok(Math.abs(actual - expected) <= 1e-6 * Math.max(1, Math.abs(expected)), `${actual} != ${expected}`);

/** Capture what main() prints: stdout (console.log), stderr (console.error). */
function capture(t: TestContext) {
  const out: string[] = [];
  const err: string[] = [];
  t.mock.method(console, "log", (...a: unknown[]) => void out.push(a.join(" ") + "\n"));
  t.mock.method(console, "error", (...a: unknown[]) => void err.push(a.join(" ") + "\n"));
  return { out: () => out.join(""), err: () => err.join("") };
}

test("load spans skips bad lines", (t) => {
  const [spans, skipped] = loadSpans(trial(t));
  assert.equal(spans.length, 11);
  assert.equal(skipped, 2); // "not json" and the object without span fields; blank ignored
  assert.deepEqual(new Set(spans.map((s) => s.file)),
    new Set(["100-main.spans.jsonl", "200-child.spans.jsonl", "helpers.spans.jsonl"]));
});

test("build trace root bounds and trace id", (t) => {
  const [spans] = loadSpans(trial(t));
  const out = buildTrace(spans, "trial-one");
  const root = out[0];
  assert.ok(root.name === "trial trial-one" && root.kind === "trial");
  assert.equal(root.parent, null);
  assert.deepEqual([root.start, root.end], [0, 20000]);
  const tids = new Set(out.map((s) => s.trace));
  assert.ok(tids.size === 1 && !tids.has(TRACE));
  assert.equal([...tids][0]!.length, 32);
  assert.equal(out.length, 12);
});

test("reparenting by time containment", (t) => {
  const [spans] = loadSpans(trial(t));
  const out = buildTrace(spans, "trial-one");
  const by = new Map(out.map((s) => [s.span, s]));
  const root = out[0].span;
  assert.equal(by.get("1".repeat(16))!.parent, root); // main session -> root
  assert.equal(by.get("2".repeat(16))!.parent, "1".repeat(16)); // valid parent kept
  // child session lies inside tool 4 -> nested under it
  assert.equal(by.get("a".repeat(16))!.parent, "4".repeat(16));
  // helper check 6000..7000: innermost tool containing it is tool 4
  assert.equal(by.get("e".repeat(16))!.parent, "4".repeat(16));
  // kept: existing valid parent even though a tighter tool exists
  assert.equal(by.get("d".repeat(16))!.parent, "c".repeat(16));
});

test("an orphan with a missing parent goes to the root when no tool contains it", (t) => {
  const d = join(tmpPath(t), "t");
  mkdirSync(d);
  write(join(d, "x.spans.jsonl"), [span("1", "llm", 0, 10, { parent: "f" })]);
  const [spans] = loadSpans(d);
  const out = buildTrace(spans, "t");
  assert.equal(out[1].parent, out[0].span);
});

test("status codes", () => {
  const f = statusCode;
  assert.equal(f({ is_error: true }), 2);
  assert.equal(f({ error: true }), 2);
  assert.equal(f({ exit_code: 2 }), 2);
  assert.equal(f({ exit_code: 0 }), 1);
  assert.equal(f({ exit_code: true }), 1);
  assert.equal(f({ is_error: false }), 1);
  assert.equal(f({}), 1);
});

test("span type mapping", () => {
  assert.deepEqual({ ...SPAN_TYPES }, {
    trial: "AGENT", session: "AGENT", agent: "CHAIN", turn: "CHAIN",
    llm: "LLM", tool: "TOOL", check: "TOOL",
  });
});

test("OTLP shape", (t) => {
  const [spans] = loadSpans(trial(t));
  const out = buildTrace(spans, "trial-one");
  const req = toOtlp(out);
  const rs = req.resourceSpans;
  assert.equal(rs.length, 1);
  assert.ok(rs[0].resource.attributes.some((a) =>
    a.key === "service.name" && a.value.stringValue === "black-museum"));
  const ss = rs[0].scopeSpans;
  assert.equal(ss[0].scope.name, "bm-trace");
  const osp = Object.fromEntries(ss[0].spans.map((s: any) => [s.name, s]));
  assert.equal(ss[0].spans.length, 12);
  const root = osp["trial trial-one"];
  assert.ok(!("parentSpanId" in root));
  assert.ok(root.startTimeUnixNano === "0" && root.endTimeUnixNano === "20000000000");
  assert.ok(root.kind === 1);
  assert.deepEqual(root.status, { code: 1 });
  const bash = osp["tool-6"];
  const attrs = Object.fromEntries(bash.attributes.map((a: any) => [a.key, a.value]));
  assert.deepEqual(attrs["bm.kind"], { stringValue: "tool" });
  assert.deepEqual(attrs["mlflow.spanType"], { stringValue: "TOOL" });
  assert.deepEqual(attrs["exit_code"], { intValue: "1" });
  assert.deepEqual(attrs["tool"], { stringValue: "bash" });
  assert.equal(bash.status.code, 2);
  assert.ok(bash.spanId === "6".repeat(16) && bash.traceId === root.traceId);
  assert.equal(bash.parentSpanId, "2".repeat(16));
  JSON.stringify(req);
});

test("epoch milliseconds become exact nanoseconds", () => {
  const s = (start: number, end: number) => ({
    trace: TRACE, span: "1".repeat(16), parent: null, name: "x", kind: "llm", start, end, attrs: {}, file: "",
  });
  const [o] = toOtlp([s(1765800001234, 1797338891216)]).resourceSpans[0].scopeSpans[0].spans as any[];
  assert.equal(o.startTimeUnixNano, "1765800001234000000");
  assert.equal(o.endTimeUnixNano, "1797338891216000000");
});

test("attribute value types", () => {
  const a = attributes({ s: "x", i: 3, f: 1.5, b: true, n: null });
  const d = Object.fromEntries(a.map((x) => [x.key, x.value]));
  assert.deepEqual(d, {
    s: { stringValue: "x" }, i: { intValue: "3" },
    f: { doubleValue: 1.5 }, b: { boolValue: true },
  });
});

test("summary numbers", (t) => {
  const [spans] = loadSpans(trial(t));
  const out = buildTrace(spans, "trial-one");
  const s = summarize(out);
  const rows = Object.fromEntries(s.rows.map((r) => [r.label, r]));
  const main = rows["main"];
  assert.equal(main.wall, 20.0);
  // the child session nested under tool 4 gets its own row, not main's
  approx(main.llm, 4 + 2);
  // only top-level tools: tool 4 (10s) and tool 6 (3s); c and d are nested
  approx(main.tool, 13);
  approx(main.check, 1);
  const child = rows["child"];
  assert.equal(child.wall, 8.0);
  approx(child.llm, 3);
  approx(child.tool, 4); // c counted, d nested in c
  assert.equal(child.check, 0); // helper check hangs under tool 4, a sibling of the child session
  const total = s.total;
  assert.equal(total.wall, 20.0);
  approx(total.llm, 9);
  approx(total.tool, 13);
  approx(total.check, 1);
  assert.equal(s.wall, 20.0);
  const slow = s.slowest;
  assert.deepEqual(slow.map((x) => x.name).slice(0, 3), ["tool-4", "tool-c", "tool-6"]);
  assert.equal(slow[0].seconds, 10.0);
  assert.ok(slow.length <= 10);
  const text = formatSummary("trial-one", s);
  assert.ok(text.includes("main") && text.toLowerCase().includes("total") && text.includes("tool-4"));
});

test("summary falls back to the file name", (t) => {
  const d = join(tmpPath(t), "t");
  mkdirSync(d);
  write(join(d, "h.spans.jsonl"), [span("1", "check", 0, 2000, { exit_code: 0 })]);
  const [spans] = loadSpans(d);
  const s = summarize(buildTrace(spans, "t"));
  assert.deepEqual(s.rows.map((r) => r.label), ["h.spans.jsonl"]);
  assert.equal(s.rows[0].check, 2.0);
});

// ---- HTTP -----------------------------------------------------------------

type Call = [string, string, Record<string, string>, Uint8Array | null];

/** A scripted opener: answers from the list in order and records every call. */
class Fake {
  responses: [number, Uint8Array][];
  calls: Call[] = [];
  constructor(responses: [number, Uint8Array][]) {
    this.responses = responses;
  }
  opener: Opener = async (method, url, headers, body) => {
    this.calls.push([method, url, headers, body]);
    return this.responses.shift()!;
  };
}

const j = (obj: unknown) => new TextEncoder().encode(JSON.stringify(obj));
const b = (s: string) => new TextEncoder().encode(s);
const text = (body: Uint8Array | null) => new TextDecoder().decode(body!);

test("experiment found", async () => {
  const f = new Fake([[200, j({ experiment: { experiment_id: "7" } })]]);
  assert.equal(await getOrCreateExperiment("http://h:5000/", "bm-eval", f.opener), "7");
  assert.equal(f.calls[0][0], "GET");
  assert.equal(f.calls[0][1],
    "http://h:5000/api/2.0/mlflow/experiments/get-by-name?experiment_name=bm-eval");
});

test("experiment created on 404", async () => {
  const f = new Fake([[404, j({ error_code: "RESOURCE_DOES_NOT_EXIST", message: "x" })],
    [200, j({ experiment_id: "9" })]]);
  assert.equal(await getOrCreateExperiment("http://h", "bm-eval", f.opener), "9");
  const [method, url, , body] = f.calls[1];
  assert.deepEqual([method, url], ["POST", "http://h/api/2.0/mlflow/experiments/create"]);
  assert.deepEqual(JSON.parse(text(body)), { name: "bm-eval" });
});

test("experiment other error", async () => {
  const f = new Fake([[500, b("boom")]]);
  await assert.rejects(getOrCreateExperiment("http://h", "e", f.opener), ImportError);
});

test("main dry run prints and sends nothing", async (t) => {
  const d = trial(t);
  const cap = capture(t);
  const f = new Fake([]);
  const rc = await main([d, "--dry-run", "--summary"], f.opener);
  assert.ok(rc === 0 && f.calls.length === 0);
  const first = JSON.parse(cap.out().split("\n")[0]);
  assert.ok("resourceSpans" in first);
  assert.ok(cap.out().includes("main"));
  assert.ok(cap.err().includes("skipped 2"));
});

test("main import posts with headers", async (t) => {
  const d = trial(t);
  const cap = capture(t);
  const f = new Fake([[200, j({ experiment: { experiment_id: "3" } })], [200, b("{}")]]);
  const rc = await main([d, "--tracking-uri", "http://x:1", "--run-id", "r1"], f.opener);
  assert.equal(rc, 0);
  const [method, url, headers, body] = f.calls[1];
  assert.deepEqual([method, url], ["POST", "http://x:1/v1/traces"]);
  const h = Object.fromEntries(Object.entries(headers).map(([k, v]) => [k.toLowerCase(), v]));
  assert.equal(h["content-type"], "application/json");
  assert.equal(h["x-mlflow-experiment-id"], "3");
  assert.equal(h["x-mlflow-run-id"], "r1");
  assert.equal(JSON.parse(text(body)).resourceSpans[0].scopeSpans[0].spans.length, 12);
  assert.ok(cap.out().includes("trial-one") && cap.out().includes("12"));
});

test("main exits 1 on a non-2xx response", async (t) => {
  const d = trial(t);
  const cap = capture(t);
  const f = new Fake([[200, j({ experiment: { experiment_id: "3" } })], [400, b("bad")]]);
  const rc = await main([d, "--tracking-uri", "http://x:1"], f.opener);
  assert.ok(rc === 1 && cap.err().includes("400"));
});

test("real HTTP server", async (t) => {
  const d = trial(t);
  capture(t);
  const seen: (string | undefined)[][] = [];
  const srv = createServer((req, res) => {
    const send = (code: number, obj: unknown) => {
      const body = JSON.stringify(obj);
      res.writeHead(code, { "Content-Length": Buffer.byteLength(body) });
      res.end(body);
    };
    if (req.method === "GET") {
      seen.push(["GET", req.url]);
      send(404, { error_code: "RESOURCE_DOES_NOT_EXIST" });
      return;
    }
    req.resume();
    req.on("end", () => {
      seen.push(["POST", req.url, req.headers["x-mlflow-experiment-id"] as string | undefined]);
      send(200, req.url!.includes("create") ? { experiment_id: "5" } : {});
    });
  });
  await new Promise<void>((resolve) => srv.listen(0, "127.0.0.1", resolve));
  let rc: number;
  try {
    rc = await main([d, "--tracking-uri", `http://127.0.0.1:${(srv.address() as AddressInfo).port}`]);
  } finally {
    srv.close();
    srv.closeAllConnections();
  }
  assert.equal(rc, 0);
  assert.equal(seen[0][0], "GET");
  assert.deepEqual(seen[1].slice(0, 2), ["POST", "/api/2.0/mlflow/experiments/create"]);
  assert.deepEqual(seen[2], ["POST", "/v1/traces", "5"]);
});

test("a session row counts only its own work and cost", (t) => {
  const d = join(tmpPath(t), "t");
  mkdirSync(d);
  const sp = (sid: string, parent: string | null, kind: string, start: number, end: number,
    { name, ...attrs }: { name?: string; [k: string]: unknown } = {}) => ({
    trace: "a".repeat(32), span: sid, parent, name: name ?? sid, kind, start, end, attrs,
  });
  const lines = [
    sp("1".repeat(16), null, "session", 0, 10000, { agent: "orchestrator" }),
    sp("2".repeat(16), "1".repeat(16), "llm", 0, 1000, { cost_usd: 0.5 }),
    sp("3".repeat(16), "1".repeat(16), "tool", 1000, 9000, { name: "orch_dispatch" }),
    // a worker session that ran inside the dispatch call
    sp("4".repeat(16), null, "session", 2000, 8000, { agent: "executor" }),
    sp("5".repeat(16), "4".repeat(16), "llm", 2000, 5000, { cost_usd: 0.25 }),
  ];
  writeFileSync(join(d, "x.spans.jsonl"), lines.map((x) => JSON.stringify(x)).join("\n") + "\n");
  const s = summarize(buildTrace(loadSpans(d)[0], "t"));
  const rows = Object.fromEntries(s.rows.map((r) => [r.label, r]));
  assert.equal(rows["orchestrator"].llm, 1.0);
  assert.equal(rows["orchestrator"].cost, 0.5);
  assert.equal(rows["executor"].llm, 3.0);
  assert.equal(rows["executor"].cost, 0.25);
  assert.equal(s.total.cost, 0.75);
  assert.ok(formatSummary("t", s).includes("cost $"));
});

// The span files pi-meter writes (pi-meter's opt-in step spans). The fixture is a real
// session of one bash call and two model calls, with only the working directory changed.
const PI_METER_FIXTURE = join(import.meta.dirname, "fixtures", "pi-meter-session");

test("reads the span files pi-meter writes", () => {
  const [spans, skipped] = loadSpans(PI_METER_FIXTURE);
  assert.equal(skipped, 0);
  assert.deepEqual(spans.map((s) => s.kind).sort(), ["agent", "llm", "llm", "session", "tool", "turn", "turn"]);
  const trace = buildTrace(spans, "pi-meter-session");
  const parentOf = Object.fromEntries(trace.map((s) => [s.span, s.parent]));
  const session = trace.find((s) => s.kind === "session")!;
  assert.equal(parentOf[session.span], trace[0]!.span, "the session hangs under the trial root");
  for (const s of trace.slice(1)) assert.ok(s.parent === trace[0]!.span || (s.parent !== null && s.parent in parentOf), `${s.name} has a known parent`);
});

test("the summary names the session by its pi-meter agent name and adds up its cost", () => {
  const [spans] = loadSpans(PI_METER_FIXTURE);
  const summary = summarize(buildTrace(spans, "pi-meter-session"));
  assert.equal(summary.rows.length, 1);
  assert.equal(summary.rows[0]!.label, "session-a");
  assert.ok(Math.abs(summary.rows[0]!.cost - 0.015142) < 1e-6);
  assert.equal(summary.rows[0]!.tool > 0, true);
  assert.equal(summary.total.cost, summary.rows[0]!.cost);
});
