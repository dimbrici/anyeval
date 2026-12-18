#!/usr/bin/env node
/**
 * Open and close one eval trial as one OpenTelemetry trace.
 *
 * pi-meter (the pi extension that records a session's steps) writes its spans as
 * OTLP and joins the trace named by `<spans dir>/trace-context`. This tool owns
 * the trial around those sessions:
 *
 *     trial.ts start DIR [--name NAME]
 *         Writes DIR/trace-context (a W3C traceparent naming the trial's root
 *         span) and DIR/trial.json, then prints the exports for the run.
 *     trial.ts end DIR [--tracking-uri URL] [--experiment NAME] [--run-id ID]
 *         Sends the trial's root span to MLflow, then replays every
 *         DIR/*.otlp.jsonl file pi-meter wrote when it had no endpoint or a send
 *         failed, renaming each sent file to *.otlp.jsonl.sent.
 *
 *     --tracking-uri  MLflow server (default: $MLFLOW_TRACKING_URI, else
 *                     http://localhost:5000)
 *     --experiment    experiment name, created when missing (default: bm-eval)
 *     --run-id        attach the trial to this MLflow run
 *
 * Needs Node 22.18 or later (it runs TypeScript directly).
 */

import { randomBytes } from "node:crypto";
import { existsSync, linkSync, mkdirSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { basename, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

/** The file pi-meter reads the trial's trace context from (pi-meter >= 0.3.0). */
export const TRACE_CONTEXT = "trace-context";
const TRIAL_FILE = "trial.json";
const FALLBACK_SUFFIX = ".otlp.jsonl";

/** A failure shown to the user as one line, without a stack trace. */
export class TrialError extends Error {}

export interface Trial {
  name: string;
  traceId: string;
  spanId: string;
  startUnixNano: string;
  rootSent?: boolean;
}

/** Wall clock in nanoseconds since the epoch. */
const nowNanos = (): bigint => BigInt(Date.now()) * 1_000_000n;
const hex = (bytes: number): string => randomBytes(bytes).toString("hex");

/** Write `text` to `path` only if nothing is there, and never leave it half written. */
function createComplete(path: string, text: string): boolean {
  const temp = `${path}.${process.pid}.${hex(4)}.tmp`;
  writeFileSync(temp, text);
  try {
    linkSync(temp, path);
    return true;
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === "EEXIST") return false;
    throw e;
  } finally {
    rmSync(temp, { force: true });
  }
}

/**
 * Open a trial in `dir`: write its trace context before any session starts, so every
 * pi-meter session in the folder joins the trial's trace under its root span.
 */
export function startTrial(
  { dir, name, now = nowNanos }: { dir: string; name?: string; now?: () => bigint },
): Trial {
  mkdirSync(dir, { recursive: true });
  const trial: Trial = {
    name: name ?? basename(resolve(dir)),
    traceId: hex(16),
    spanId: hex(8),
    startUnixNano: String(now()),
  };
  if (!createComplete(join(dir, TRACE_CONTEXT), `00-${trial.traceId}-${trial.spanId}-01\n`)) {
    throw new TrialError(`${dir} already holds a trace (${TRACE_CONTEXT}): give each trial its own folder`);
  }
  writeFileSync(join(dir, TRIAL_FILE), JSON.stringify(trial, null, 2) + "\n");
  return trial;
}

/** The OTLP/HTTP JSON export request for the trial's root span, ending at `endUnixNano`. */
export function rootSpanRequest(trial: Trial, endUnixNano: bigint) {
  return {
    resourceSpans: [{
      resource: { attributes: [{ key: "service.name", value: { stringValue: "anyeval" } }] },
      scopeSpans: [{
        scope: { name: "anyeval" },
        spans: [{
          traceId: trial.traceId, spanId: trial.spanId, name: `trial ${trial.name}`, kind: 1,
          startTimeUnixNano: trial.startUnixNano, endTimeUnixNano: String(endUnixNano),
          attributes: [{ key: "anyeval.trial", value: { stringValue: trial.name } }],
          status: { code: 1 },
        }],
      }],
    }],
  };
}

// ---- MLflow ----------------------------------------------------------------

async function request(method: string, url: string, headers: Record<string, string>, body?: string) {
  try {
    const resp = await fetch(url, { method, headers, body, signal: AbortSignal.timeout(60_000) });
    return { status: resp.status, text: await resp.text() };
  } catch (e) {
    const err = e as Error & { cause?: { message?: string } };
    throw new TrialError(`cannot reach ${url}: ${err.cause?.message ?? err.message}`);
  }
}

const json = (text: string): any => {
  try {
    return JSON.parse(text || "{}");
  } catch {
    return {};
  }
};

/** Return the id of the experiment called `name`, creating it if missing. */
export async function experimentId(uri: string, name: string): Promise<string> {
  const query = new URLSearchParams({ experiment_name: name });
  const found = await request("GET", `${uri}/api/2.0/mlflow/experiments/get-by-name?${query}`, {});
  if (found.status === 200) return String(json(found.text).experiment.experiment_id);
  if (found.status === 404 && json(found.text).error_code === "RESOURCE_DOES_NOT_EXIST") {
    const made = await request("POST", `${uri}/api/2.0/mlflow/experiments/create`,
      { "Content-Type": "application/json" }, JSON.stringify({ name }));
    if (made.status >= 200 && made.status < 300) return String(json(made.text).experiment_id);
    throw new TrialError(`MLflow did not create experiment ${name} (HTTP ${made.status}): ${made.text.slice(0, 300)}`);
  }
  throw new TrialError(`MLflow experiment lookup failed (HTTP ${found.status}): ${found.text.slice(0, 300)}`);
}

export interface EndOptions {
  dir: string;
  trackingUri: string;
  experiment: string;
  runId?: string;
  now?: () => bigint;
}

export interface EndResult {
  experimentId: string;
  rootSent: boolean;
  replayed: number;
  skipped: number;
}

/**
 * Close the trial in `dir`: send its root span once, then every fallback file pi-meter
 * left there. A file is renamed to *.sent only after all its lines were accepted, so a
 * failed end can simply be run again.
 */
export async function endTrial({ dir, trackingUri, experiment, runId, now = nowNanos }: EndOptions): Promise<EndResult> {
  const trialPath = join(dir, TRIAL_FILE);
  if (!existsSync(trialPath)) throw new TrialError(`${dir} has no ${TRIAL_FILE}: run "trial start" first`);
  const trial: Trial = JSON.parse(readFileSync(trialPath, "utf8"));
  const uri = trackingUri.replace(/\/+$/, "");
  const id = await experimentId(uri, experiment);
  const headers: Record<string, string> = { "Content-Type": "application/json", "x-mlflow-experiment-id": id };
  if (runId) headers["x-mlflow-run-id"] = runId;
  const send = async (body: string, what: string) => {
    const resp = await request("POST", `${uri}/v1/traces`, headers, body);
    if (resp.status < 200 || resp.status >= 300) {
      throw new TrialError(`MLflow rejected ${what} (HTTP ${resp.status}): ${resp.text.slice(0, 300)}`);
    }
  };

  const result: EndResult = { experimentId: id, rootSent: false, replayed: 0, skipped: 0 };
  if (!trial.rootSent) {
    await send(JSON.stringify(rootSpanRequest(trial, now())), "the root span");
    writeFileSync(trialPath, JSON.stringify({ ...trial, rootSent: true }, null, 2) + "\n");
    result.rootSent = true;
  }
  const files = readdirSync(dir).filter((f) => f.endsWith(FALLBACK_SUFFIX)).sort();
  for (const file of files) {
    const path = join(dir, file);
    for (const line of readFileSync(path, "utf8").split("\n")) {
      if (!line.trim()) continue;
      try {
        JSON.parse(line);
      } catch {
        result.skipped++;
        continue;
      }
      await send(line, `a line of ${file}`);
      result.replayed++;
    }
    renameSync(path, `${path}.sent`);
  }
  return result;
}

// ---- CLI -------------------------------------------------------------------

export const USAGE = `usage: trial.ts start DIR [--name NAME]
       trial.ts end DIR [--tracking-uri URL] [--experiment NAME] [--run-id ID]
`;

export interface Io {
  log: (line: string) => void;
  error: (line: string) => void;
}

const consoleIo: Io = { log: (s) => console.log(s), error: (s) => console.error(s) };

export async function main(argv: string[] = process.argv.slice(2), io: Io = consoleIo): Promise<number> {
  let parsed;
  try {
    parsed = parseArgs({
      args: argv,
      allowPositionals: true,
      options: {
        "name": { type: "string" },
        "tracking-uri": { type: "string" },
        "experiment": { type: "string", default: "bm-eval" },
        "run-id": { type: "string" },
        "help": { type: "boolean", short: "h", default: false },
      },
    });
  } catch (e) {
    io.error(`${USAGE}trial.ts: error: ${(e as Error).message}`);
    return 2;
  }
  const { values: v, positionals } = parsed;
  if (v.help) {
    io.log(USAGE);
    return 0;
  }
  const [command, dir, ...extra] = positionals;
  if (!dir || extra.length || (command !== "start" && command !== "end")) {
    io.error(USAGE);
    return 2;
  }
  try {
    if (command === "start") {
      const trial = startTrial({ dir, name: v.name });
      io.log(`export PI_METER_SPANS_DIR=${resolve(dir)}`);
      io.log(`export TRACEPARENT=00-${trial.traceId}-${trial.spanId}-01`);
      return 0;
    }
    const result = await endTrial({
      dir,
      trackingUri: v["tracking-uri"] ?? (process.env.MLFLOW_TRACKING_URI || "http://localhost:5000"),
      experiment: v.experiment as string,
      runId: v["run-id"],
    });
    const root = result.rootSent ? "root span sent" : "root span already sent";
    io.log(`${dir}: ${root}, ${result.replayed} fallback span requests replayed (experiment ${result.experimentId})`);
    if (result.skipped) io.error(`${dir}: skipped ${result.skipped} line(s) that were not JSON`);
    return 0;
  } catch (e) {
    if (!(e instanceof TrialError)) throw e;
    io.error(`error: ${e.message}`);
    return 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
