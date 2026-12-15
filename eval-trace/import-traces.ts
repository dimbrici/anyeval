#!/usr/bin/env node
/**
 * Import black-museum eval traces into an MLflow tracking server.
 *
 * Each trace directory holds the span files (*.spans.jsonl) written during one
 * eval trial. This tool turns every directory into one MLflow trace, so you can
 * see in the MLflow UI where an eval spends its time and money. It can also
 * print a plain-text summary of time spent in model calls, tools and checks.
 *
 * Usage:
 *     import-traces.ts DIR [DIR ...] [--tracking-uri URL] [--experiment NAME]
 *                      [--run-id ID] [--dry-run] [--summary]
 *
 *     --tracking-uri  MLflow server (default: $MLFLOW_TRACKING_URI, else
 *                     http://localhost:5000)
 *     --experiment    experiment name, created when missing (default: bm-eval)
 *     --run-id        attach the traces to this MLflow run
 *     --dry-run       print the OTLP JSON requests (one per line) and send nothing
 *     --summary       print a per-session time table and the slowest tools/checks
 *
 * Needs Node 22.18 or later (it runs TypeScript directly). Lines in span files
 * that are blank or not valid span JSON are skipped; their count is reported on
 * stderr.
 */

import { randomBytes } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { basename, join, normalize } from "node:path";
import { parseArgs as nodeParseArgs } from "node:util";
import { pathToFileURL } from "node:url";

export const SPAN_TYPES: Record<string, string> = {
  trial: "AGENT", session: "AGENT", agent: "CHAIN", turn: "CHAIN",
  llm: "LLM", tool: "TOOL", check: "TOOL",
};
const SPAN_SUFFIX = ".spans.jsonl";

/** A failure to talk to MLflow, shown to the user without a traceback. */
export class ImportError extends Error {}

export type Attrs = Record<string, unknown>;

export interface Span {
  trace?: string;
  span: string;
  parent: string | null;
  name: string;
  kind: string;
  start: number;
  end: number;
  attrs: Attrs;
  file: string;
}

export type Opener = (
  method: string,
  url: string,
  headers: Record<string, string>,
  body: Uint8Array | null,
) => Promise<[number, Uint8Array]>;

const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const isObj = (v: unknown): v is Record<string, any> =>
  typeof v === "object" && v !== null && !Array.isArray(v);
/** True for a value worth showing: not missing, empty, zero or false. */
const truthy = (v: unknown): boolean =>
  !(v === undefined || v === null || v === false || v === 0 || v === "" ||
    (Array.isArray(v) && v.length === 0) || (isObj(v) && Object.keys(v).length === 0));
/** A span file scalar as display text. */
const asText = (v: unknown): string => (typeof v === "string" ? v : JSON.stringify(v));
const hex = (bytes: number) => randomBytes(bytes).toString("hex");

// ---- loading ---------------------------------------------------------------

function valid(obj: unknown): obj is Record<string, any> {
  return isObj(obj)
    && typeof obj.span === "string" && obj.span !== ""
    && isNum(obj.start)
    && isNum(obj.end);
}

/** Return [spans, skippedLineCount] for every *.spans.jsonl in directory. */
export function loadSpans(directory: string): [Span[], number] {
  const spans: Span[] = [];
  let skipped = 0;
  const names = readdirSync(directory).filter((n) => n.endsWith(SPAN_SUFFIX)).sort();
  for (const name of names) {
    const text = readFileSync(join(directory, name), "utf-8");
    for (const line of text.split(/\r?\n|\r/)) {
      if (!line.trim()) continue;
      let obj: unknown;
      try {
        obj = JSON.parse(line);
      } catch {
        obj = null;
      }
      if (!valid(obj)) {
        skipped += 1;
        continue;
      }
      const attrs = obj.attrs;
      spans.push({
        span: obj.span,
        parent: truthy(obj.parent) ? obj.parent : null,
        name: asText(truthy(obj.name) ? obj.name : obj.span),
        kind: asText(truthy(obj.kind) ? obj.kind : "unknown"),
        start: obj.start, end: obj.end,
        attrs: isObj(attrs) ? attrs : {},
        file: name,
      });
    }
  }
  return [spans, skipped];
}

// ---- building the trace ----------------------------------------------------

function wouldCycle(spanId: string, candidateId: string, parents: Map<string, string | null>): boolean {
  let node: string | null | undefined = candidateId;
  while (node !== null && node !== undefined) {
    if (node === spanId) return true;
    node = parents.get(node);
  }
  return false;
}

/** Return the trace's spans, root first, with one trace id and fixed parents. */
export function buildTrace(spans: Span[], dirName: string, traceId?: string): Span[] {
  traceId = traceId || hex(16);
  const root: Span = {
    trace: traceId, span: hex(8), parent: null,
    name: `trial ${dirName}`, kind: "trial",
    start: Math.min(...spans.map((s) => s.start)), end: Math.max(...spans.map((s) => s.end)),
    attrs: {}, file: "",
  };
  const ids = new Set(spans.map((s) => s.span));
  const parents = new Map<string, string | null>();
  for (const s of spans) if (s.parent !== null && ids.has(s.parent)) parents.set(s.span, s.parent);
  // Array.prototype.sort is stable, so equal keys keep file order.
  const tools = spans.filter((s) => s.kind === "tool")
    .sort((a, b) => (a.end - a.start) - (b.end - b.start));
  for (const s of spans) {
    if (parents.has(s.span)) continue;
    for (const t of tools) { // innermost (shortest) first
      if (t.span !== s.span && t.start <= s.start && s.end <= t.end
          && !wouldCycle(s.span, t.span, parents)) {
        parents.set(s.span, t.span);
        break;
      }
    }
  }
  const out: Span[] = [root];
  for (const s of spans) {
    out.push({ ...s, trace: traceId, parent: parents.get(s.span) ?? root.span });
  }
  return out;
}

// ---- OTLP ------------------------------------------------------------------

/** 2 (ERROR) for a failed span, else 1 (OK). */
export function statusCode(attrs: Attrs): number {
  const code = attrs.exit_code;
  const badExit = isNum(code) && code !== 0;
  if (attrs.is_error === true || attrs.error === true || badExit) return 2;
  return 1;
}

interface KeyValue {
  key: string;
  value: Record<string, unknown>;
}

/** Flat dict -> OTLP KeyValue list (null and nested values are dropped). */
export function attributes(attrs: Attrs): KeyValue[] {
  const out: KeyValue[] = [];
  for (const [key, v] of Object.entries(attrs)) {
    let val: Record<string, unknown>;
    if (typeof v === "boolean") val = { boolValue: v };
    else if (typeof v === "number") {
      // JSON has one number type, so a whole number is sent as an int.
      val = Number.isInteger(v) && !Object.is(v, -0) ? { intValue: String(v) } : { doubleValue: v };
    } else if (typeof v === "string") val = { stringValue: v };
    else continue;
    out.push({ key, value: val });
  }
  return out;
}

/** Epoch ms as exact nanoseconds. ms * 1e6 overflows a double's 53 bits, so scale in BigInt. */
const nano = (ms: number): string => String(BigInt(Math.round(ms * 1000)) * 1000n);

/** Build an OTLP/HTTP JSON ExportTraceServiceRequest for one trace. */
export function toOtlp(traceSpans: Span[]) {
  const otlp = traceSpans.map((s) => {
    const attrs = attributes(s.attrs);
    attrs.push({ key: "bm.kind", value: { stringValue: s.kind } });
    attrs.push({ key: "mlflow.spanType", value: { stringValue: SPAN_TYPES[s.kind] ?? "UNKNOWN" } });
    const o: Record<string, unknown> = { traceId: s.trace, spanId: s.span };
    if (s.parent) o.parentSpanId = s.parent;
    Object.assign(o, {
      name: s.name, kind: 1,
      startTimeUnixNano: nano(s.start), endTimeUnixNano: nano(s.end),
      attributes: attrs, status: { code: statusCode(s.attrs) },
    });
    return o;
  });
  return {
    resourceSpans: [{
      resource: { attributes: [{ key: "service.name", value: { stringValue: "black-museum" } }] },
      scopeSpans: [{ scope: { name: "bm-trace" }, spans: otlp }],
    }],
  };
}

// ---- summary ---------------------------------------------------------------

export interface Row {
  label: string;
  wall: number;
  llm: number;
  tool: number;
  check: number;
  cost: number;
}

export interface Summary {
  rows: Row[];
  total: Row;
  wall: number;
  slowest: { name: string; agent: string; seconds: number }[];
}

/** Seconds per session (llm / tool / check) plus totals and slowest spans. */
export function summarize(traceSpans: Span[]): Summary {
  const root = traceSpans[0];
  const spans = traceSpans.slice(1);
  const byId = new Map<string, Span>();
  for (const s of spans) byId.set(s.span, s);
  const children = new Map<string | null, Span[]>();
  for (const s of spans) {
    const list = children.get(s.parent);
    if (list) list.push(s);
    else children.set(s.parent, [s]);
  }
  const parentOf = (s: Span): Span | undefined => (s.parent === null ? undefined : byId.get(s.parent));

  function toolAncestor(s: Span): Span | null {
    let p = parentOf(s);
    while (p !== undefined) {
      if (p.kind === "tool") return p;
      p = parentOf(p);
    }
    return null;
  }

  const secs = (s: { start: number; end: number }) => (s.end - s.start) / 1000.0;

  /** Sum seconds by kind; a tool counts only if no tool ancestor in scope. */
  function tally(members: Span[], within?: Set<string>) {
    const t = { llm: 0.0, tool: 0.0, check: 0.0, cost: 0.0 };
    for (const s of members) {
      if (s.kind === "llm") {
        const cost = s.attrs.cost_usd;
        if (isNum(cost)) t.cost += cost;
      }
      if (s.kind === "llm" || s.kind === "check") {
        t[s.kind] += secs(s);
      } else if (s.kind === "tool") {
        const a = toolAncestor(s);
        if (a === null || (within !== undefined && !within.has(a.span))) t.tool += secs(s);
      }
    }
    return t;
  }

  /** Descendants of top, stopping at nested sessions: they get their own row. */
  function subtree(top: Span): Span[] {
    const found: Span[] = [];
    const stack = [top];
    while (stack.length) {
      for (const c of children.get(stack.pop()!.span) ?? []) {
        if (c.kind === "session") continue;
        found.push(c);
        stack.push(c);
      }
    }
    return found;
  }

  function agentOf(s: Span): string {
    let node: Span | undefined = s;
    while (node !== undefined) {
      if (node.kind === "session") return asText(truthy(node.attrs.agent) ? node.attrs.agent : "session");
      node = parentOf(node);
    }
    return s.file;
  }

  const rows: Row[] = [];
  const covered = new Set<string>();
  for (const sess of spans.filter((s) => s.kind === "session")) {
    const members = subtree(sess);
    for (const m of members) covered.add(m.span);
    covered.add(sess.span);
    const ids = new Set(members.map((m) => m.span));
    ids.add(sess.span);
    rows.push({
      label: asText(truthy(sess.attrs.agent) ? sess.attrs.agent : sess.file),
      wall: secs(sess), ...tally(members, ids),
    });
  }
  for (const fname of [...new Set(spans.map((s) => s.file))].sort()) {
    const members = spans.filter((s) => s.file === fname && !covered.has(s.span));
    if (!members.length) continue;
    const wall = (Math.max(...members.map((m) => m.end)) - Math.min(...members.map((m) => m.start))) / 1000.0;
    rows.push({ label: fname, wall, ...tally(members) });
  }

  const slow = spans.filter((s) => s.kind === "tool" || s.kind === "check");
  slow.sort((a, b) => -(a.end - a.start) - -(b.end - b.start));
  return {
    rows,
    total: { label: "total", wall: secs(root), ...tally(spans) },
    wall: secs(root),
    slowest: slow.slice(0, 10).map((s) => ({ name: s.name, agent: agentOf(s), seconds: secs(s) })),
  };
}

/** Render summarize() output as a terminal table. */
export function formatSummary(dirName: string, summary: Summary): string {
  const head = ["session", "wall s", "llm s", "tool s", "check s", "cost $"];
  const body = [...summary.rows, summary.total]
    .map((r) => [r.label, r.wall, r.llm, r.tool, r.check, r.cost] as const);
  const w = Math.max(head[0].length, ...body.map((b) => [...b[0]].length));
  const lines = [
    `== ${dirName}  (trial wall time ${summary.wall.toFixed(1)} s) ==`,
    `${head[0].padEnd(w)}  ` + head.slice(1).map((h) => h.padStart(8)).join("  "),
  ];
  body.forEach((b, i) => {
    if (i === body.length - 1) lines.push("-".repeat(lines[1].length));
    lines.push(`${b[0].padEnd(w)}  ` + [b[1], b[2], b[3], b[4]].map((v) => v.toFixed(1).padStart(8)).join("  ")
      + `  ${b[5].toFixed(4).padStart(8)}`);
  });
  if (summary.slowest.length) {
    lines.push("", "slowest tool/check spans:");
    const nw = Math.max(...summary.slowest.map((x) => [...x.name].length));
    for (const x of summary.slowest) {
      lines.push(`  ${x.name.padEnd(nw)}  ${x.agent.padEnd(14)}  ${x.seconds.toFixed(1).padStart(8)} s`);
    }
  }
  return lines.join("\n");
}

// ---- HTTP ------------------------------------------------------------------

/** Send one request; return [status, body bytes]. HTTP errors are returned. */
export const fetchOpener: Opener = async (method, url, headers, body) => {
  try {
    const resp = await fetch(url, {
      method, headers, body: body as BodyInit | null | undefined,
      signal: AbortSignal.timeout(60_000),
    });
    return [resp.status, new Uint8Array(await resp.arrayBuffer())];
  } catch (e) {
    const err = e as Error & { cause?: { message?: string } };
    throw new ImportError(`cannot reach ${url}: ${err.cause?.message ?? err.message}`);
  }
};

const enc = (s: string) => new TextEncoder().encode(s);
const dec = (b: Uint8Array) => new TextDecoder("utf-8").decode(b);

function parseJson(body: Uint8Array | null): any {
  try {
    return JSON.parse(body && body.length ? dec(body) : "{}");
  } catch {
    return {};
  }
}

/** Return the experiment id for name, creating the experiment if missing. */
export async function getOrCreateExperiment(uri: string, name: string, opener: Opener): Promise<string> {
  const base = uri.replace(/\/+$/, "");
  const url = `${base}/api/2.0/mlflow/experiments/get-by-name?`
    + new URLSearchParams({ experiment_name: name }).toString();
  let [status, body] = await opener("GET", url, {}, null);
  if (status === 200) return String(parseJson(body).experiment.experiment_id);
  if (status === 404 && parseJson(body).error_code === "RESOURCE_DOES_NOT_EXIST") {
    [status, body] = await opener(
      "POST", `${base}/api/2.0/mlflow/experiments/create`,
      { "Content-Type": "application/json" }, enc(JSON.stringify({ name })));
    if (status >= 200 && status < 300) return String(parseJson(body).experiment_id);
  }
  throw new ImportError(`MLflow experiment lookup/creation failed (HTTP ${status}): `
    + dec(body.slice(0, 300)));
}

export async function postTrace(
  uri: string, experimentId: string, runId: string | undefined, request: unknown, opener: Opener,
): Promise<void> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json", "x-mlflow-experiment-id": experimentId,
  };
  if (runId) headers["x-mlflow-run-id"] = runId;
  const [status, body] = await opener("POST", `${uri.replace(/\/+$/, "")}/v1/traces`, headers,
    enc(JSON.stringify(request)));
  if (!(status >= 200 && status < 300)) {
    throw new ImportError(`MLflow rejected the trace (HTTP ${status}): ${dec(body.slice(0, 300))}`);
  }
}

// ---- CLI -------------------------------------------------------------------

export interface Args {
  dirs: string[];
  trackingUri: string;
  experiment: string;
  runId: string | undefined;
  dryRun: boolean;
  summary: boolean;
}

export const USAGE = `usage: import-traces.ts [-h] [--tracking-uri TRACKING_URI] [--experiment EXPERIMENT]
                       [--run-id RUN_ID] [--dry-run] [--summary]
                       DIR [DIR ...]

Import bm eval traces into MLflow.

positional arguments:
  DIR

options:
  -h, --help            show this help message and exit
  --tracking-uri TRACKING_URI
  --experiment EXPERIMENT
  --run-id RUN_ID
  --dry-run
  --summary
`;

/** Thrown for a bad command line (exit 2) or --help (exit 0); main() turns it into an exit code. */
export class UsageExit extends Error {
  code: number;
  constructor(code: number, message: string) {
    super(message);
    this.code = code;
  }
}

export function parseArgs(argv: string[]): Args {
  let parsed;
  try {
    parsed = nodeParseArgs({
      args: argv,
      allowPositionals: true,
      options: {
        "tracking-uri": { type: "string" },
        "experiment": { type: "string", default: "bm-eval" },
        "run-id": { type: "string" },
        "dry-run": { type: "boolean", default: false },
        "summary": { type: "boolean", default: false },
        "help": { type: "boolean", short: "h", default: false },
      },
    });
  } catch (e) {
    throw new UsageExit(2, `${USAGE.split("\n\n")[0]}\nimport-traces.ts: error: ${(e as Error).message}\n`);
  }
  const v = parsed.values;
  if (v.help) throw new UsageExit(0, USAGE);
  if (!parsed.positionals.length) {
    throw new UsageExit(2, `${USAGE.split("\n\n")[0]}\nimport-traces.ts: error: the following arguments are required: DIR\n`);
  }
  return {
    dirs: parsed.positionals,
    trackingUri: v["tracking-uri"] ?? (process.env.MLFLOW_TRACKING_URI || "http://localhost:5000"),
    experiment: v.experiment as string,
    runId: v["run-id"],
    dryRun: v["dry-run"] as boolean,
    summary: v.summary as boolean,
  };
}

export async function main(argv: string[] = process.argv.slice(2), opener: Opener = fetchOpener): Promise<number> {
  let args: Args;
  try {
    args = parseArgs(argv);
  } catch (e) {
    if (!(e instanceof UsageExit)) throw e;
    (e.code === 0 ? process.stdout : process.stderr).write(e.message);
    return e.code;
  }
  const traces: [string, Span[]][] = [];
  for (const d of args.dirs) {
    let spans: Span[];
    let skipped: number;
    try {
      [spans, skipped] = loadSpans(d);
    } catch (e) {
      console.error(`error: cannot read ${d}: ${(e as Error).message}`);
      return 1;
    }
    if (skipped) console.error(`${d}: skipped ${skipped} blank/invalid line(s)`);
    if (!spans.length) {
      console.error(`${d}: no spans found, skipping`);
      continue;
    }
    traces.push([d, buildTrace(spans, basename(normalize(d)))]);
  }

  try {
    let expId: string | null = null;
    for (const [d, trace] of traces) {
      const request = toOtlp(trace);
      if (args.dryRun) {
        console.log(JSON.stringify(request));
        continue;
      }
      if (expId === null) expId = await getOrCreateExperiment(args.trackingUri, args.experiment, opener);
      await postTrace(args.trackingUri, expId, args.runId, request, opener);
      console.log(`${d}: ${trace.length} spans, trace ${trace[0].trace}`);
    }
  } catch (e) {
    if (!(e instanceof ImportError)) throw e;
    console.error(`error: ${e.message}`);
    return 1;
  }

  if (args.summary) {
    for (const [d, trace] of traces) {
      console.log();
      console.log(formatSummary(d, summarize(trace)));
    }
  }
  return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
