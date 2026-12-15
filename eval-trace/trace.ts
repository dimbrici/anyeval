/**
 * Session tracing: write where a pi session spends its time and money.
 *
 * It is off unless asked for. Set BM_TRACE_DIR, or create a `trace` folder in the pi
 * agent dir (usually the isolated eval one) and every session using that config is
 * traced. Each session appends spans to `<dir>/<pid>-<sessionId>.spans.jsonl`, one
 * JSON line per finished span (format: the bm trace span contract). BM_TRACE_DIR is set
 * for the process so helpers and subprocesses write into the same trial folder.
 *
 * It only observes. It registers no tool, changes no prompt, and uses nothing slower
 * than appendFileSync. Any failure inside it switches tracing off for that session
 * instead of reaching the session.
 *
 * Registration lives here; the span rules are in ./trace-spans.mjs.
 */

import { getAgentDir, type ExtensionAPI } from "@earendil-works/pi-coding-agent";

import { randomBytes } from "node:crypto";
import { appendFileSync, existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";

import { createTracer, traceDir } from "./trace-spans.mjs";

export default function (pi: ExtensionAPI) {
  const dir = traceDir(process.env, getAgentDir(), existsSync);
  if (!dir) return;
  process.env.BM_TRACE_DIR = dir;

  let tracer: any = null;

  /** Run a tracer call; on any error stop tracing this session and carry on. */
  const guard = (fn: (t: any) => void) => {
    if (!tracer) return;
    try {
      fn(tracer);
    } catch {
      tracer = null;
    }
  };

  pi.on("session_start", async (_event: any, ctx: any) => {
    try {
      mkdirSync(dir, { recursive: true });
      const file = join(dir, `${process.pid}-${ctx.sessionManager.getSessionId()}.spans.jsonl`);
      tracer = createTracer({
        write: (line: string) => appendFileSync(file, line + "\n"),
        now: Date.now,
        newId: (bytes: number) => randomBytes(bytes).toString("hex"),
      });
      tracer.sessionStart({
        sessionId: ctx.sessionManager.getSessionId(),
        name: pi.getSessionName(),
        cwd: process.cwd(),
      });
    } catch {
      tracer = null;
    }
  });

  pi.on("agent_start", async () => guard((t) => t.agentStart()));
  pi.on("agent_end", async () => guard((t) => t.agentEnd()));
  pi.on("turn_start", async (event: any) => guard((t) => t.turnStart({ turnIndex: event?.turnIndex })));
  pi.on("turn_end", async () => guard((t) => t.turnEnd()));
  pi.on("before_provider_request", async () => guard((t) => t.providerRequest()));
  pi.on("message_end", async (event: any) => {
    if (event?.message?.role === "assistant") guard((t) => t.assistantEnd(event.message));
  });
  pi.on("tool_execution_start", async (event: any) => guard((t) => t.toolStart(event ?? {})));
  pi.on("tool_execution_end", async (event: any) => guard((t) => t.toolEnd(event ?? {})));
  pi.on("session_shutdown", async () => {
    guard((t) => t.shutdown());
    tracer = null;
  });
}
