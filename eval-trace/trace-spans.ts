// Turns pi session events into trace spans (JSON Lines), kept away from the doing.
//
// A trace shows where a session spends its time and money: the whole session, each
// agent run, each turn, each model call and each tool call, with start and end times.
// The line format is the span format in eval-trace/README.md. A span is written when it ENDS, so a crash loses only what was still open;
// shutdown() writes those too, marked closed_at_shutdown (the session span ends there
// anyway, so it is not marked).
//
// This file does no file work and reads no clock of its own: the caller passes in
// `write`, `now` and `newId`. Calls in a surprising order are ignored, never thrown.

import { join } from "node:path";

/**
 * Where traces go, or null when tracing is off. Tracing is opt-in: BM_TRACE_DIR turns it
 * on, and so does creating a `trace` folder in the pi agent dir (usually the isolated
 * eval one), which then covers every session that uses that config.
 */
export function traceDir(
  env: Record<string, string | undefined> | undefined,
  agentDir: string,
  exists: (path: string) => boolean,
): string | null {
  if (env?.BM_TRACE_DIR) return env.BM_TRACE_DIR;
  const folder = join(agentDir, "trace");
  return exists(folder) ? folder : null;
}

type Attrs = Record<string, unknown>;

/** An open span, written when it ends. */
interface OpenSpan {
  id: string;
  parent: string | null;
  name: string;
  kind: string;
  start: number;
  attrs: Attrs;
}

export interface TracerDeps {
  write: (line: string) => void;
  now: () => number;
  newId: (bytes: number) => string;
}

/** The parts of a pi assistant message the tracer reads. */
export interface AssistantMessage {
  model?: string;
  provider?: string;
  usage?: {
    input?: number;
    output?: number;
    cacheRead?: number;
    cacheWrite?: number;
    cost?: { total?: number };
  };
  stopReason?: string;
  errorMessage?: string;
}

export interface ToolStartEvent {
  toolCallId?: unknown;
  toolName?: string;
  parentToolCallId?: unknown;
}

export function createTracer({ write, now, newId }: TracerDeps) {
  const trace = newId(16);
  let session: OpenSpan | null = null; // each open span: { id, parent, name, kind, start, attrs }
  let agent: OpenSpan | null = null;
  let turn: OpenSpan | null = null;
  let llmStart: number | null = null; // time of the first provider request not yet answered
  const tools = new Map<unknown, OpenSpan>();
  let done = false;

  const open = (
    parent: string | null,
    name: string,
    kind: string,
    attrs: Attrs,
    start: number = now(),
  ): OpenSpan => ({ id: newId(8), parent, name, kind, start, attrs });
  const close = (span: OpenSpan, end: number, extra?: Attrs) => {
    write(JSON.stringify({
      trace, span: span.id, parent: span.parent, name: span.name, kind: span.kind,
      start: span.start, end, attrs: { ...span.attrs, ...extra },
    }));
  };
  const live = (): boolean => !done && session !== null;
  const box = (): string | null => (turn ?? agent ?? session)?.id ?? null;

  return {
    sessionStart({ sessionId, name, cwd }: { sessionId?: string; name?: string; cwd?: string } = {}) {
      if (done || session) return;
      const agentName = name || "session";
      session = open(null, agentName, "session", { agent: agentName, session_id: sessionId, cwd });
    },
    agentStart() {
      if (!live() || agent) return;
      agent = open(session!.id, "agent run", "agent", {});
    },
    agentEnd() {
      if (!agent) return;
      close(agent, now());
      agent = null;
    },
    turnStart({ turnIndex }: { turnIndex?: number } = {}) {
      if (!live() || turn) return;
      turn = open((agent ?? session)!.id, `turn ${turnIndex}`, "turn", { turn_index: turnIndex });
    },
    turnEnd() {
      if (!turn) return;
      close(turn, now());
      turn = null;
    },
    providerRequest() {
      if (live() && llmStart === null) llmStart = now();
    },
    assistantEnd(message?: AssistantMessage | null) {
      if (!live() || !message) return;
      const end = now();
      const usage = message.usage ?? {};
      const span = open(box(), `llm ${message.model ?? "unknown"}`, "llm", {
        model: message.model,
        provider: message.provider,
        input_tokens: usage.input,
        output_tokens: usage.output,
        cache_read_tokens: usage.cacheRead,
        cache_write_tokens: usage.cacheWrite,
        cost_usd: usage.cost?.total,
        stop_reason: message.stopReason,
        error: message.stopReason === "error" || Boolean(message.errorMessage),
      }, llmStart ?? turn?.start ?? end);
      llmStart = null;
      close(span, end);
    },
    toolStart({ toolCallId, toolName, parentToolCallId }: ToolStartEvent = {}) {
      if (!live() || toolCallId === undefined || tools.has(toolCallId)) return;
      const parent = tools.get(parentToolCallId)?.id ?? box();
      tools.set(toolCallId, open(parent, toolName ?? "tool", "tool", {
        tool: toolName, tool_call_id: toolCallId, parent_tool_call_id: parentToolCallId,
      }));
    },
    toolEnd({ toolCallId, isError }: { toolCallId?: unknown; isError?: unknown } = {}) {
      const span = tools.get(toolCallId);
      if (!span) return;
      tools.delete(toolCallId);
      close(span, now(), { is_error: Boolean(isError) });
    },
    shutdown() {
      if (done) return;
      const end = now();
      const mark = { closed_at_shutdown: true };
      for (const span of tools.values()) close(span, end, mark);
      tools.clear();
      if (llmStart !== null) {
        close(open(box(), "llm unknown", "llm", {}, llmStart), end, mark);
        llmStart = null;
      }
      for (const span of [turn, agent]) if (span) close(span, end, mark);
      // Every session ends here, so its end is normal and carries no mark.
      if (session) close(session, end, {});
      done = true;
    },
  };
}
