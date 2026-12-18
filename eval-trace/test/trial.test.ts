// Tests for trial.ts. No network except a local server on 127.0.0.1.

import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer, type IncomingHttpHeaders } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import { endTrial, main, rootSpanRequest, startTrial, TrialError } from "../trial.ts";

const TRACEPARENT = /^00-([0-9a-f]{32})-([0-9a-f]{16})-01$/;

/** A fresh temp dir, removed when the test ends. */
function tmpPath(t: TestContext): string {
  const dir = mkdtempSync(join(tmpdir(), "trial-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

/** One OTLP export request line, as pi-meter writes it to its fallback file. */
function exportLine(traceId: string, spanId: string, name: string): string {
  return JSON.stringify({
    resourceSpans: [{
      resource: { attributes: [{ key: "service.name", value: { stringValue: "pi-meter" } }] },
      scopeSpans: [{
        scope: { name: "pi-meter" },
        spans: [{ traceId, spanId, name, kind: 1, startTimeUnixNano: "1", endTimeUnixNano: "2" }],
      }],
    }],
  });
}

interface Seen { method: string; url: string; headers: IncomingHttpHeaders; body: string }

/** A fake MLflow: experiment lookup says "missing", create returns id 7, traces answer `traceStatus`. */
async function fakeMlflow(t: TestContext, traceStatus: (n: number) => number = () => 200) {
  const seen: Seen[] = [];
  let traces = 0;
  const srv = createServer((req, res) => {
    let body = "";
    req.on("data", (c) => { body += c; });
    req.on("end", () => {
      seen.push({ method: req.method!, url: req.url!, headers: req.headers, body });
      const send = (code: number, obj: unknown) => {
        const text = JSON.stringify(obj);
        res.writeHead(code, { "Content-Length": Buffer.byteLength(text) });
        res.end(text);
      };
      if (req.method === "GET") send(404, { error_code: "RESOURCE_DOES_NOT_EXIST" });
      else if (req.url!.endsWith("/experiments/create")) send(200, { experiment_id: "7" });
      else send(traceStatus(traces++), {});
    });
  });
  await new Promise<void>((resolve) => srv.listen(0, "127.0.0.1", resolve));
  t.after(() => { srv.close(); srv.closeAllConnections(); });
  return { uri: `http://127.0.0.1:${(srv.address() as AddressInfo).port}`, seen };
}

const tracePosts = (seen: Seen[]) => seen.filter((s) => s.url === "/v1/traces");

test("start writes the trial's trace context for pi-meter to join", (t) => {
  const dir = join(tmpPath(t), "trial-1");
  const trial = startTrial({ dir, name: "task-3 run 1", now: () => 1_000n });

  const context = readFileSync(join(dir, "trace-context"), "utf8").trim();
  const [, traceId, spanId] = context.match(TRACEPARENT) ?? [];
  assert.ok(traceId, `not a traceparent: ${context}`);
  assert.deepEqual(trial, { name: "task-3 run 1", traceId, spanId, startUnixNano: "1000" });
  assert.deepEqual(JSON.parse(readFileSync(join(dir, "trial.json"), "utf8")), trial);
});

test("start names the trial after its folder by default", (t) => {
  const dir = join(tmpPath(t), "trial-7");
  assert.equal(startTrial({ dir }).name, "trial-7");
});

test("start refuses a folder that already holds a trace", (t) => {
  const dir = tmpPath(t);
  writeFileSync(join(dir, "trace-context"), `00-${"a".repeat(32)}-${"b".repeat(16)}-01\n`);
  assert.throws(() => startTrial({ dir }), TrialError);
  assert.equal(existsSync(join(dir, "trial.json")), false);
});

test("the root span covers the trial and has no parent", () => {
  const trial = { name: "t", traceId: "a".repeat(32), spanId: "b".repeat(16), startUnixNano: "1000" };
  const request = rootSpanRequest(trial, 5_000n);
  const scope = request.resourceSpans[0].scopeSpans[0];
  assert.deepEqual(request.resourceSpans[0].resource.attributes,
    [{ key: "service.name", value: { stringValue: "anyeval" } }]);
  assert.deepEqual(scope.spans, [{
    traceId: "a".repeat(32), spanId: "b".repeat(16), name: "trial t", kind: 1,
    startTimeUnixNano: "1000", endTimeUnixNano: "5000",
    attributes: [{ key: "anyeval.trial", value: { stringValue: "t" } }],
    status: { code: 1 },
  }]);
});

test("end sends the root span, then replays pi-meter's fallback files", async (t) => {
  const dir = tmpPath(t);
  const trial = startTrial({ dir, name: "t" });
  const lines = [exportLine(trial.traceId, "c".repeat(16), "invoke_agent worker"),
    exportLine(trial.traceId, "d".repeat(16), "chat model")];
  writeFileSync(join(dir, "123-s1.otlp.jsonl"), `${lines[0]}\n\n${lines[1]}\n`);
  const mlflow = await fakeMlflow(t);

  const result = await endTrial({ dir, trackingUri: mlflow.uri, experiment: "bm-eval" });

  assert.deepEqual(result, { experimentId: "7", rootSent: true, replayed: 2, skipped: 0 });
  const posts = tracePosts(mlflow.seen);
  assert.equal(posts.length, 3);
  assert.ok(posts.every((p) => p.headers["x-mlflow-experiment-id"] === "7"));
  assert.equal(JSON.parse(posts[0].body).resourceSpans[0].scopeSpans[0].spans[0].spanId, trial.spanId);
  assert.deepEqual(posts.slice(1).map((p) => p.body), lines);
  assert.equal(existsSync(join(dir, "123-s1.otlp.jsonl")), false);
  assert.equal(existsSync(join(dir, "123-s1.otlp.jsonl.sent")), true);
});

test("a second end sends nothing twice", async (t) => {
  const dir = tmpPath(t);
  startTrial({ dir });
  writeFileSync(join(dir, "1-a.otlp.jsonl"), exportLine("a".repeat(32), "c".repeat(16), "x") + "\n");
  const mlflow = await fakeMlflow(t);
  await endTrial({ dir, trackingUri: mlflow.uri, experiment: "bm-eval" });

  const again = await endTrial({ dir, trackingUri: mlflow.uri, experiment: "bm-eval" });

  assert.deepEqual(again, { experimentId: "7", rootSent: false, replayed: 0, skipped: 0 });
  assert.equal(tracePosts(mlflow.seen).length, 2);
});

test("end keeps a file MLflow rejected, so a later end can retry it", async (t) => {
  const dir = tmpPath(t);
  startTrial({ dir });
  writeFileSync(join(dir, "1-a.otlp.jsonl"), exportLine("a".repeat(32), "c".repeat(16), "x") + "\n");
  const mlflow = await fakeMlflow(t, (n) => (n === 0 ? 200 : 400));

  await assert.rejects(endTrial({ dir, trackingUri: mlflow.uri, experiment: "bm-eval" }), TrialError);

  assert.equal(existsSync(join(dir, "1-a.otlp.jsonl")), true);
  assert.equal(JSON.parse(readFileSync(join(dir, "trial.json"), "utf8")).rootSent, true);
});

test("end skips lines that are not JSON and counts them", async (t) => {
  const dir = tmpPath(t);
  startTrial({ dir });
  writeFileSync(join(dir, "1-a.otlp.jsonl"), `{"cut off\n${exportLine("a".repeat(32), "c".repeat(16), "x")}\n`);
  const mlflow = await fakeMlflow(t);

  const result = await endTrial({ dir, trackingUri: mlflow.uri, experiment: "bm-eval" });

  assert.equal(result.replayed, 1);
  assert.equal(result.skipped, 1);
});

test("end refuses a folder where no trial was started", async (t) => {
  await assert.rejects(endTrial({ dir: tmpPath(t), trackingUri: "http://127.0.0.1:9", experiment: "x" }),
    /trial start/);
});

test("the command line: start prints the exports, end reports what it sent", async (t) => {
  const dir = join(tmpPath(t), "trial-cli");
  const out: string[] = [];
  const log = (s: string) => out.push(s);

  assert.equal(await main(["start", dir], { log, error: log }), 0);
  const context = readFileSync(join(dir, "trace-context"), "utf8").trim();
  assert.deepEqual(out, [`export PI_METER_SPANS_DIR=${dir}`, `export TRACEPARENT=${context}`]);

  const mlflow = await fakeMlflow(t);
  out.length = 0;
  assert.equal(await main(["end", dir, "--tracking-uri", mlflow.uri], { log, error: log }), 0);
  assert.match(out.join("\n"), /root span sent, 0 fallback span requests replayed/);
});

test("the command line: bad use exits 2 with usage", async () => {
  const err: string[] = [];
  const io = { log: () => {}, error: (s: string) => err.push(s) };
  assert.equal(await main([], io), 2);
  assert.equal(await main(["stop", "x"], io), 2);
  assert.match(err.join("\n"), /usage: trial.ts/);
});

test("the command line: end without a server exits 1 with a message", async (t) => {
  const dir = tmpPath(t);
  startTrial({ dir });
  const err: string[] = [];
  const rc = await main(["end", dir, "--tracking-uri", "http://127.0.0.1:9"], { log: () => {}, error: (s) => err.push(s) });
  assert.equal(rc, 1);
  assert.match(err.join("\n"), /cannot reach/);
});
