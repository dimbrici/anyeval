// Tests for the trace span writer (trace-spans.ts) and the trace.ts entry.
//
// The clock and the ids are fake, so every line the tracer writes is predictable.
// Nothing here touches the real disk except the small load test at the bottom.

import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { describe, test } from "node:test";
import { jitiStaticPath } from "./jiti-path.ts";

import { createTracer, traceDir } from "../trace-spans.ts";

/** A tracer with a clock we move by hand and ids that count up: 0..01, 0..02, ... */
function rig() {
  const lines: string[] = [];
  let t = 1000;
  let n = 0;
  const tracer = createTracer({
    write: (line) => lines.push(line),
    now: () => t,
    newId: (bytes) => (bytes === 16 ? "t".repeat(32) : String(++n).padStart(bytes * 2, "0")),
  });
  return {
    tracer,
    at: (ms: number) => {
      t = ms;
    },
    spans: () => lines.map((line) => JSON.parse(line)),
    lines,
  };
}
const byName = (spans: any[], name: string) => spans.find((s) => s.name === name);

describe("traceDir", () => {
  const yes = () => true;
  const no = () => false;
  test("BM_TRACE_DIR wins over the agent dir folder", () => {
    assert.equal(traceDir({ BM_TRACE_DIR: "/x" }, "/agent", yes), "/x");
  });
  test("an empty BM_TRACE_DIR is ignored", () => {
    assert.equal(traceDir({ BM_TRACE_DIR: "" }, "/agent", yes), join("/agent", "trace"));
  });
  test("the agent dir trace folder turns tracing on only if it exists", () => {
    assert.equal(traceDir({}, "/agent", yes), join("/agent", "trace"));
    assert.equal(traceDir({}, "/agent", no), null);
  });
});

describe("a full session", () => {
  function run() {
    const r = rig();
    const { tracer, at } = r;
    tracer.sessionStart({ sessionId: "sess", name: "worker", cwd: "/w" });
    at(1100);
    tracer.agentStart();
    at(1200);
    tracer.turnStart({ turnIndex: 0 });
    at(1250);
    tracer.providerRequest();
    at(1300);
    tracer.providerRequest(); // a second request before the answer must not move the start
    at(2000);
    tracer.assistantEnd({
      model: "m1",
      provider: "p1",
      stopReason: "toolUse",
      usage: { input: 10, output: 5, cacheRead: 3, cacheWrite: 2, cost: { total: 0.25 } },
    });
    at(2100);
    tracer.toolStart({ toolCallId: "c1", toolName: "bash" });
    at(2200);
    tracer.toolStart({ toolCallId: "c2", toolName: "read", parentToolCallId: "c1" });
    at(2300);
    tracer.toolEnd({ toolCallId: "c2", isError: true });
    at(2400);
    tracer.toolEnd({ toolCallId: "c1", isError: false });
    at(2500);
    tracer.turnEnd();
    at(2600);
    tracer.turnStart({ turnIndex: 1 });
    at(2700);
    tracer.turnEnd();
    at(2800);
    tracer.agentEnd();
    at(2900);
    tracer.shutdown();
    return r.spans();
  }

  test("emits every span once, children before parents, in the spec shape", () => {
    const spans = run();
    assert.deepEqual(spans.map((s) => s.name), [
      "llm m1", "read", "bash", "turn 0", "turn 1", "agent run", "worker",
    ]);
    for (const s of spans) {
      assert.equal(s.trace, "t".repeat(32));
      assert.match(s.span, /^[0-9a-f]{16}$/);
    }
  });

  test("parents and kinds follow the spec", () => {
    const spans = run();
    const session = byName(spans, "worker");
    const agent = byName(spans, "agent run");
    const turn0 = byName(spans, "turn 0");
    assert.equal(session.kind, "session");
    assert.equal(session.parent, null);
    assert.equal(agent.kind, "agent");
    assert.equal(agent.parent, session.span);
    assert.equal(turn0.parent, agent.span);
    assert.equal(byName(spans, "turn 1").parent, agent.span);
    assert.equal(byName(spans, "llm m1").parent, turn0.span);
    assert.equal(byName(spans, "bash").parent, turn0.span);
    assert.equal(byName(spans, "read").parent, byName(spans, "bash").span);
    assert.equal(byName(spans, "read").kind, "tool");
  });

  test("times", () => {
    const spans = run();
    const t = (name: string) => [byName(spans, name).start, byName(spans, name).end];
    assert.deepEqual(t("worker"), [1000, 2900]);
    assert.deepEqual(t("agent run"), [1100, 2800]);
    assert.deepEqual(t("turn 0"), [1200, 2500]);
    assert.deepEqual(t("turn 1"), [2600, 2700]);
    assert.deepEqual(t("llm m1"), [1250, 2000]);
    assert.deepEqual(t("bash"), [2100, 2400]);
    assert.deepEqual(t("read"), [2200, 2300]);
  });

  test("attrs (a session span ends at shutdown, which is normal, so it is not marked)", () => {
    const spans = run();
    assert.deepEqual(byName(spans, "worker").attrs, { agent: "worker", session_id: "sess", cwd: "/w" });
    assert.deepEqual(byName(spans, "turn 1").attrs, { turn_index: 1 });
    assert.deepEqual(byName(spans, "llm m1").attrs, {
      model: "m1",
      provider: "p1",
      input_tokens: 10,
      output_tokens: 5,
      cache_read_tokens: 3,
      cache_write_tokens: 2,
      cost_usd: 0.25,
      stop_reason: "toolUse",
      error: false,
    });
    assert.deepEqual(byName(spans, "read").attrs, {
      tool: "read", tool_call_id: "c2", parent_tool_call_id: "c1", is_error: true,
    });
    assert.deepEqual(byName(spans, "bash").attrs, { tool: "bash", tool_call_id: "c1", is_error: false });
  });

  test("shutdown after a clean run adds nothing and later calls do nothing", () => {
    const r = rig();
    r.tracer.sessionStart({ sessionId: "s" });
    r.tracer.shutdown();
    const count = r.lines.length;
    assert.equal(count, 1);
    assert.equal(r.spans()[0].name, "session");
    assert.equal(r.spans()[0].attrs.closed_at_shutdown, undefined);
    r.tracer.sessionStart({ sessionId: "again" });
    r.tracer.turnStart({ turnIndex: 0 });
    r.tracer.shutdown();
    assert.equal(r.lines.length, count);
  });
});

describe("llm spans", () => {
  test("without a provider request the span starts at its turn", () => {
    const r = rig();
    r.tracer.sessionStart({ sessionId: "s" });
    r.at(1100);
    r.tracer.turnStart({ turnIndex: 0 });
    r.at(1500);
    r.tracer.assistantEnd({ model: "m", usage: {} });
    const llm = byName(r.spans(), "llm m");
    assert.deepEqual([llm.start, llm.end], [1100, 1500]);
  });

  test("the next llm span starts at its own provider request, and errors are flagged", () => {
    const r = rig();
    r.tracer.sessionStart({ sessionId: "s" });
    r.tracer.turnStart({ turnIndex: 0 });
    r.at(1100);
    r.tracer.providerRequest();
    r.at(1200);
    r.tracer.assistantEnd({ model: "m", usage: {} });
    r.at(1300);
    r.tracer.providerRequest();
    r.at(1400);
    r.tracer.assistantEnd({ model: "m", stopReason: "error", errorMessage: "boom" });
    const [a, b] = r.spans().filter((s) => s.kind === "llm");
    assert.equal(a.start, 1100);
    assert.equal(b.start, 1300);
    assert.equal(a.attrs.error, false);
    assert.equal(b.attrs.error, true);
  });

  test("an errorMessage alone counts as an error", () => {
    const r = rig();
    r.tracer.sessionStart({ sessionId: "s" });
    r.tracer.assistantEnd({ model: "m", errorMessage: "x" });
    assert.equal(byName(r.spans(), "llm m").attrs.error, true);
  });
});

describe("unexpected order", () => {
  test("is ignored and never throws", () => {
    const r = rig();
    const t = r.tracer;
    assert.doesNotThrow(() => {
      t.turnStart({ turnIndex: 0 }); // no session yet
      t.agentStart();
      t.assistantEnd({ model: "m" });
      t.sessionStart({ sessionId: "s" });
      t.turnEnd(); // no turn open
      t.agentEnd(); // no agent open
      t.toolEnd({ toolCallId: "nope", isError: false });
      t.toolStart(undefined);
      t.assistantEnd(undefined);
      t.sessionStart({ sessionId: "dup" }); // second session start
    });
    assert.equal(r.lines.length, 0);
  });

  test("a duplicate tool id is ignored", () => {
    const r = rig();
    r.tracer.sessionStart({ sessionId: "s" });
    r.tracer.toolStart({ toolCallId: "c", toolName: "bash" });
    r.tracer.toolStart({ toolCallId: "c", toolName: "bash" }); // duplicate id: ignored
    r.tracer.toolEnd({ toolCallId: "c", isError: false });
    assert.equal(r.spans().length, 1);
  });
});

describe("shutdown with spans still open", () => {
  test("closes them innermost first, marked, then goes inert", () => {
    const r = rig();
    const t = r.tracer;
    t.sessionStart({ sessionId: "s", name: "w" });
    r.at(1100);
    t.agentStart();
    r.at(1200);
    t.turnStart({ turnIndex: 0 });
    r.at(1300);
    t.providerRequest();
    r.at(1400);
    t.toolStart({ toolCallId: "c1", toolName: "bash" });
    r.at(5000);
    t.shutdown();
    const spans = r.spans();
    assert.deepEqual(spans.map((s) => s.name), ["bash", "llm unknown", "turn 0", "agent run", "w"]);
    for (const s of spans) {
      assert.equal(s.end, 5000);
      assert.equal(s.attrs.closed_at_shutdown, s.kind === "session" ? undefined : true);
    }
    assert.equal(spans[1].start, 1300);
    const count = r.lines.length;
    t.turnStart({ turnIndex: 1 });
    t.toolEnd({ toolCallId: "c1", isError: false });
    t.shutdown();
    assert.equal(r.lines.length, count);
  });
});

// The entry file is loaded the way pi loads it (through jiti). Skipped if pi is not here.
describe("trace.ts registration", () => {
  const ENTRY = join(import.meta.dirname, "..", "trace.ts");

  async function load(env: Record<string, string>) {
    const jitiStatic = jitiStaticPath();
    const piNodeModules = resolve(dirname(jitiStatic), "..", "..");
    const { createJiti } = await import(jitiStatic);
    const jiti = createJiti(import.meta.url, {
      moduleCache: false,
      alias: {
        "@earendil-works/pi-coding-agent": join(piNodeModules, "@earendil-works", "pi-coding-agent", "dist", "index.js"),
      },
    });
    const saved = { ...process.env };
    delete process.env.BM_TRACE_DIR;
    Object.assign(process.env, env);
    try {
      const factory = await jiti.import(ENTRY, { default: true });
      const events: string[] = [];
      factory({ on: (name: string) => events.push(name) });
      return events;
    } finally {
      process.env = saved;
    }
  }

  test("registers nothing when tracing is off, handlers when it is on", async (t) => {
    const agentDir = mkdtempSync(join(tmpdir(), "trace-agent-"));
    const dir = mkdtempSync(join(tmpdir(), "trace-dir-"));
    const savedAgent = process.env.PI_CODING_AGENT_DIR;
    process.env.PI_CODING_AGENT_DIR = agentDir;
    try {
      let off;
      try {
        off = await load({});
      } catch (cause) {
        t.skip(`UNVERIFIED: pi loader not available (${(cause as Error).message})`);
        return;
      }
      assert.deepEqual(off, []);
      const on = await load({ BM_TRACE_DIR: dir });
      for (const name of ["session_start", "session_shutdown", "agent_start", "agent_end", "turn_start",
        "turn_end", "before_provider_request", "message_end", "tool_execution_start", "tool_execution_end"]) {
        assert.ok(on.includes(name), name);
      }
    } finally {
      if (savedAgent === undefined) delete process.env.PI_CODING_AGENT_DIR;
      else process.env.PI_CODING_AGENT_DIR = savedAgent;
      rmSync(agentDir, { recursive: true, force: true });
      rmSync(dir, { recursive: true, force: true });
    }
  });
});
