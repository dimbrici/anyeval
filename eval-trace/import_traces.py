#!/usr/bin/env python3
"""Import black-museum eval traces into an MLflow tracking server.

Each trace directory holds the span files (*.spans.jsonl) written during one
eval trial. This tool turns every directory into one MLflow trace, so you can
see in the MLflow UI where an eval spends its time and money. It can also
print a plain-text summary of time spent in model calls, tools and checks.

Usage:
    import_traces.py DIR [DIR ...] [--tracking-uri URL] [--experiment NAME]
                     [--run-id ID] [--dry-run] [--summary]

    --tracking-uri  MLflow server (default: $MLFLOW_TRACKING_URI, else
                    http://localhost:5000)
    --experiment    experiment name, created when missing (default: bm-eval)
    --run-id        attach the traces to this MLflow run
    --dry-run       print the OTLP JSON requests (one per line) and send nothing
    --summary       print a per-session time table and the slowest tools/checks

Only the Python standard library is used. Lines in span files that are blank or
not valid span JSON are skipped; their count is reported on stderr.
"""

import argparse
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

SPAN_TYPES = {
    "trial": "AGENT", "session": "AGENT", "agent": "CHAIN", "turn": "CHAIN",
    "llm": "LLM", "tool": "TOOL", "check": "TOOL",
}
SPAN_SUFFIX = ".spans.jsonl"


class ImportError_(Exception):
    """A failure to talk to MLflow, shown to the user without a traceback."""


# ---- loading ---------------------------------------------------------------

def _valid(obj):
    num = (int, float)
    return (isinstance(obj, dict)
            and isinstance(obj.get("span"), str) and obj["span"]
            and isinstance(obj.get("start"), num) and not isinstance(obj["start"], bool)
            and isinstance(obj.get("end"), num) and not isinstance(obj["end"], bool))


def load_spans(directory):
    """Return (spans, skipped_line_count) for every *.spans.jsonl in directory."""
    spans, skipped = [], 0
    names = sorted(n for n in os.listdir(directory) if n.endswith(SPAN_SUFFIX))
    for name in names:
        with open(os.path.join(directory, name), encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    obj = None
                if not _valid(obj):
                    skipped += 1
                    continue
                attrs = obj.get("attrs")
                spans.append({
                    "span": obj["span"],
                    "parent": obj.get("parent") or None,
                    "name": str(obj.get("name") or obj["span"]),
                    "kind": str(obj.get("kind") or "unknown"),
                    "start": obj["start"], "end": obj["end"],
                    "attrs": attrs if isinstance(attrs, dict) else {},
                    "file": name,
                })
    return spans, skipped


# ---- building the trace ----------------------------------------------------

def _would_cycle(span_id, candidate_id, parents):
    node = candidate_id
    while node is not None:
        if node == span_id:
            return True
        node = parents.get(node)
    return False


def build_trace(spans, dir_name, trace_id=None):
    """Return the trace's spans, root first, with one trace id and fixed parents."""
    trace_id = trace_id or secrets.token_hex(16)
    root = {
        "trace": trace_id, "span": secrets.token_hex(8), "parent": None,
        "name": f"trial {dir_name}", "kind": "trial",
        "start": min(s["start"] for s in spans), "end": max(s["end"] for s in spans),
        "attrs": {}, "file": "",
    }
    ids = {s["span"] for s in spans}
    parents = {s["span"]: s["parent"] for s in spans if s["parent"] in ids}
    tools = sorted((s for s in spans if s["kind"] == "tool"),
                   key=lambda s: s["end"] - s["start"])
    for s in spans:
        if s["span"] in parents:
            continue
        for t in tools:  # innermost (shortest) first
            if (t["span"] != s["span"] and t["start"] <= s["start"]
                    and s["end"] <= t["end"]
                    and not _would_cycle(s["span"], t["span"], parents)):
                parents[s["span"]] = t["span"]
                break
    out = [root]
    for s in spans:
        c = dict(s)
        c["trace"] = trace_id
        c["parent"] = parents.get(s["span"], root["span"])
        out.append(c)
    return out


# ---- OTLP ------------------------------------------------------------------

def status_code(attrs):
    """2 (ERROR) for a failed span, else 1 (OK)."""
    code = attrs.get("exit_code")
    bad_exit = (isinstance(code, (int, float)) and not isinstance(code, bool)
                and code != 0)
    if attrs.get("is_error") is True or attrs.get("error") is True or bad_exit:
        return 2
    return 1


def attributes(attrs):
    """Flat dict -> OTLP KeyValue list (None and nested values are dropped)."""
    out = []
    for key, v in attrs.items():
        if isinstance(v, bool):
            val = {"boolValue": v}
        elif isinstance(v, int):
            val = {"intValue": str(v)}
        elif isinstance(v, float):
            val = {"doubleValue": v}
        elif isinstance(v, str):
            val = {"stringValue": v}
        else:
            continue
        out.append({"key": key, "value": val})
    return out


def _nano(ms):
    return str(round(ms * 1_000_000))


def to_otlp(trace_spans):
    """Build an OTLP/HTTP JSON ExportTraceServiceRequest for one trace."""
    otlp = []
    for s in trace_spans:
        attrs = attributes(s["attrs"])
        attrs.append({"key": "bm.kind", "value": {"stringValue": s["kind"]}})
        attrs.append({"key": "mlflow.spanType",
                      "value": {"stringValue": SPAN_TYPES.get(s["kind"], "UNKNOWN")}})
        o = {"traceId": s["trace"], "spanId": s["span"]}
        if s["parent"]:
            o["parentSpanId"] = s["parent"]
        o.update({
            "name": s["name"], "kind": 1,
            "startTimeUnixNano": _nano(s["start"]), "endTimeUnixNano": _nano(s["end"]),
            "attributes": attrs, "status": {"code": status_code(s["attrs"])},
        })
        otlp.append(o)
    return {"resourceSpans": [{
        "resource": {"attributes": [
            {"key": "service.name", "value": {"stringValue": "black-museum"}}]},
        "scopeSpans": [{"scope": {"name": "bm-trace"}, "spans": otlp}],
    }]}


# ---- summary ---------------------------------------------------------------

def summarize(trace_spans):
    """Seconds per session (llm / tool / check) plus totals and slowest spans."""
    root, spans = trace_spans[0], trace_spans[1:]
    by_id = {s["span"]: s for s in spans}
    children = {}
    for s in spans:
        children.setdefault(s["parent"], []).append(s)

    def tool_ancestor(s):
        p = by_id.get(s["parent"])
        while p is not None:
            if p["kind"] == "tool":
                return p
            p = by_id.get(p["parent"])
        return None

    def secs(s):
        return (s["end"] - s["start"]) / 1000.0

    def tally(members, within=None):
        """Sum seconds by kind; a tool counts only if no tool ancestor in scope."""
        t = {"llm": 0.0, "tool": 0.0, "check": 0.0, "cost": 0.0}
        for s in members:
            if s["kind"] == "llm":
                cost = s["attrs"].get("cost_usd")
                if isinstance(cost, (int, float)) and not isinstance(cost, bool):
                    t["cost"] += cost
            if s["kind"] in ("llm", "check"):
                t[s["kind"]] += secs(s)
            elif s["kind"] == "tool":
                a = tool_ancestor(s)
                if a is None or (within is not None and a["span"] not in within):
                    t["tool"] += secs(s)
        return t

    def subtree(top):
        """Descendants of top, stopping at nested sessions: they get their own row."""
        found, stack = [], [top]
        while stack:
            for c in children.get(stack.pop()["span"], []):
                if c["kind"] == "session":
                    continue
                found.append(c)
                stack.append(c)
        return found

    def agent_of(s):
        node = s
        while node is not None:
            if node["kind"] == "session":
                return str(node["attrs"].get("agent") or "session")
            node = by_id.get(node["parent"])
        return s["file"]

    rows, covered = [], set()
    for sess in (s for s in spans if s["kind"] == "session"):
        members = subtree(sess)
        covered.update(m["span"] for m in members)
        covered.add(sess["span"])
        ids = {m["span"] for m in members} | {sess["span"]}
        rows.append({"label": str(sess["attrs"].get("agent") or sess["file"]),
                     "wall": secs(sess), **tally(members, within=ids)})
    for fname in sorted({s["file"] for s in spans}):
        members = [s for s in spans if s["file"] == fname and s["span"] not in covered]
        if not members:
            continue
        wall = (max(m["end"] for m in members) - min(m["start"] for m in members)) / 1000.0
        rows.append({"label": fname, "wall": wall, **tally(members)})

    slow = [s for s in spans if s["kind"] in ("tool", "check")]
    slow.sort(key=lambda s: -(s["end"] - s["start"]))
    return {
        "rows": rows,
        "total": {"label": "total", "wall": secs(root), **tally(spans)},
        "wall": secs(root),
        "slowest": [{"name": s["name"], "agent": agent_of(s), "seconds": secs(s)}
                    for s in slow[:10]],
    }


def format_summary(dir_name, summary):
    """Render summarize() output as a terminal table."""
    head = ("session", "wall s", "llm s", "tool s", "check s", "cost $")
    body = [(r["label"], r["wall"], r["llm"], r["tool"], r["check"], r["cost"])
            for r in summary["rows"] + [summary["total"]]]
    w = max([len(head[0])] + [len(b[0]) for b in body])
    lines = [f"== {dir_name}  (trial wall time {summary['wall']:.1f} s) ==",
             f"{head[0]:<{w}}  " + "  ".join(f"{h:>8}" for h in head[1:])]
    for i, b in enumerate(body):
        if i == len(body) - 1:
            lines.append("-" * len(lines[1]))
        lines.append(f"{b[0]:<{w}}  " + "  ".join(f"{v:>8.1f}" for v in b[1:-1]) + f"  {b[-1]:>8.4f}")
    if summary["slowest"]:
        lines += ["", "slowest tool/check spans:"]
        nw = max(len(x["name"]) for x in summary["slowest"])
        for x in summary["slowest"]:
            lines.append(f"  {x['name']:<{nw}}  {x['agent']:<14}  {x['seconds']:>8.1f} s")
    return "\n".join(lines)


# ---- HTTP ------------------------------------------------------------------

def urllib_opener(method, url, headers, body):
    """Send one request; return (status, body bytes). HTTP errors are returned."""
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except urllib.error.URLError as e:
        raise ImportError_(f"cannot reach {url}: {e.reason}")


def _json(body):
    try:
        return json.loads(body or b"{}")
    except ValueError:
        return {}


def get_or_create_experiment(uri, name, opener):
    """Return the experiment id for name, creating the experiment if missing."""
    base = uri.rstrip("/")
    url = (f"{base}/api/2.0/mlflow/experiments/get-by-name?"
           + urllib.parse.urlencode({"experiment_name": name}))
    status, body = opener("GET", url, {}, None)
    if status == 200:
        return str(_json(body)["experiment"]["experiment_id"])
    if status == 404 and _json(body).get("error_code") == "RESOURCE_DOES_NOT_EXIST":
        status, body = opener(
            "POST", f"{base}/api/2.0/mlflow/experiments/create",
            {"Content-Type": "application/json"}, json.dumps({"name": name}).encode())
        if 200 <= status < 300:
            return str(_json(body)["experiment_id"])
    raise ImportError_(f"MLflow experiment lookup/creation failed (HTTP {status}): "
                       f"{body[:300].decode('utf-8', 'replace')}")


def post_trace(uri, experiment_id, run_id, request, opener):
    headers = {"Content-Type": "application/json", "x-mlflow-experiment-id": experiment_id}
    if run_id:
        headers["x-mlflow-run-id"] = run_id
    status, body = opener("POST", f"{uri.rstrip('/')}/v1/traces", headers,
                          json.dumps(request).encode())
    if not 200 <= status < 300:
        raise ImportError_(f"MLflow rejected the trace (HTTP {status}): "
                           f"{body[:300].decode('utf-8', 'replace')}")


# ---- CLI -------------------------------------------------------------------

def parse_args(argv):
    p = argparse.ArgumentParser(description="Import bm eval traces into MLflow.")
    p.add_argument("dirs", nargs="+", metavar="DIR")
    p.add_argument("--tracking-uri",
                   default=os.environ.get("MLFLOW_TRACKING_URI") or "http://localhost:5000")
    p.add_argument("--experiment", default="bm-eval")
    p.add_argument("--run-id")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--summary", action="store_true")
    return p.parse_args(argv)


def main(argv=None, opener=urllib_opener):
    args = parse_args(argv)
    traces = []
    for d in args.dirs:
        try:
            spans, skipped = load_spans(d)
        except OSError as e:
            print(f"error: cannot read {d}: {e}", file=sys.stderr)
            return 1
        if skipped:
            print(f"{d}: skipped {skipped} blank/invalid line(s)", file=sys.stderr)
        if not spans:
            print(f"{d}: no spans found, skipping", file=sys.stderr)
            continue
        name = os.path.basename(os.path.normpath(d))
        traces.append((d, build_trace(spans, name)))

    try:
        exp_id = None
        for d, trace in traces:
            request = to_otlp(trace)
            if args.dry_run:
                print(json.dumps(request))
                continue
            if exp_id is None:
                exp_id = get_or_create_experiment(args.tracking_uri, args.experiment, opener)
            post_trace(args.tracking_uri, exp_id, args.run_id, request, opener)
            print(f"{d}: {len(trace)} spans, trace {trace[0]['trace']}")
    except ImportError_ as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    if args.summary:
        for d, trace in traces:
            print()
            print(format_summary(d, summarize(trace)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
