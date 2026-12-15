"""Tests for import_traces.py. No network except a local server on 127.0.0.1."""

import http.server
import importlib.util
import json
import threading
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "import_traces", Path(__file__).resolve().parent.parent / "import_traces.py"
)
it = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(it)

TRACE = "a" * 32


def span(sid, kind, start, end, parent=None, name=None, **attrs):
    return {"trace": TRACE, "span": sid * 16 if len(sid) == 1 else sid, "parent": (
        parent * 16 if parent and len(parent) == 1 else parent),
        "name": name or f"{kind}-{sid}", "kind": kind,
        "start": start, "end": end, "attrs": attrs}


def write(path, spans, extra=()):
    lines = [json.dumps(s) for s in spans] + list(extra)
    path.write_text("\n".join(lines) + "\n")


@pytest.fixture
def trial(tmp_path):
    """One trial: two sessions (main uses a tool, which runs a child session)
    plus a helper check that happens while the tool runs."""
    d = tmp_path / "trial-one"
    d.mkdir()
    # times in ms; main session 0..20000
    main = [
        span("1", "session", 0, 20000, agent="main"),
        span("2", "turn", 0, 20000, parent="1"),
        span("3", "llm", 0, 4000, parent="2"),
        span("4", "tool", 4000, 14000, parent="2", tool="subagent"),
        span("5", "llm", 14000, 16000, parent="2"),
        span("6", "tool", 16000, 19000, parent="2", tool="bash", exit_code=1),
    ]
    # child session runs inside tool 4 (4000..14000), parent null
    child = [
        span("a", "session", 5000, 13000, agent="child"),
        span("b", "llm", 5000, 8000, parent="a"),
        span("c", "tool", 8000, 12000, parent="a", tool="bash"),
        span("d", "tool", 9000, 10000, parent="c", tool="inner"),
    ]
    helpers = [span("e", "check", 6000, 7000, name="merge", exit_code=0)]
    write(d / "100-main.spans.jsonl", main, extra=["", "not json", '{"x":1}'])
    write(d / "200-child.spans.jsonl", child)
    write(d / "helpers.spans.jsonl", helpers)
    return d


def test_load_spans_skips_bad_lines(trial):
    spans, skipped = it.load_spans(trial)
    assert len(spans) == 11
    assert skipped == 2  # "not json" and the object without span fields; blank ignored
    assert {s["file"] for s in spans} == {
        "100-main.spans.jsonl", "200-child.spans.jsonl", "helpers.spans.jsonl"}


def test_build_trace_root_bounds_and_trace_id(trial):
    spans, _ = it.load_spans(trial)
    out = it.build_trace(spans, "trial-one")
    root = out[0]
    assert root["name"] == "trial trial-one" and root["kind"] == "trial"
    assert root["parent"] is None
    assert (root["start"], root["end"]) == (0, 20000)
    tids = {s["trace"] for s in out}
    assert len(tids) == 1 and tids != {TRACE}
    assert len(tids.pop()) == 32
    assert len(out) == 12


def test_reparenting_by_time_containment(trial):
    spans, _ = it.load_spans(trial)
    out = it.build_trace(spans, "trial-one")
    by = {s["span"]: s for s in out}
    root = out[0]["span"]
    assert by["1" * 16]["parent"] == root          # main session -> root
    assert by["2" * 16]["parent"] == "1" * 16      # valid parent kept
    # child session lies inside tool 4 -> nested under it
    assert by["a" * 16]["parent"] == "4" * 16
    # helper check 6000..7000: innermost tool containing it is tool 4
    assert by["e" * 16]["parent"] == "4" * 16
    # kept: existing valid parent even though a tighter tool exists
    assert by["d" * 16]["parent"] == "c" * 16


def test_orphan_with_missing_parent_goes_to_root_without_tool(tmp_path):
    d = tmp_path / "t"
    d.mkdir()
    write(d / "x.spans.jsonl", [span("1", "llm", 0, 10, parent="f")])
    spans, _ = it.load_spans(d)
    out = it.build_trace(spans, "t")
    assert out[1]["parent"] == out[0]["span"]


def test_status_codes():
    f = it.status_code
    assert f({"is_error": True}) == 2
    assert f({"error": True}) == 2
    assert f({"exit_code": 2}) == 2
    assert f({"exit_code": 0}) == 1
    assert f({"exit_code": True}) == 1
    assert f({"is_error": False}) == 1
    assert f({}) == 1


def test_span_type_mapping():
    assert {k: it.SPAN_TYPES[k] for k in it.SPAN_TYPES} == {
        "trial": "AGENT", "session": "AGENT", "agent": "CHAIN", "turn": "CHAIN",
        "llm": "LLM", "tool": "TOOL", "check": "TOOL"}


def test_otlp_shape(trial):
    spans, _ = it.load_spans(trial)
    out = it.build_trace(spans, "trial-one")
    req = it.to_otlp(out)
    rs = req["resourceSpans"]
    assert len(rs) == 1
    assert {"key": "service.name", "value": {"stringValue": "black-museum"}} in \
        rs[0]["resource"]["attributes"]
    ss = rs[0]["scopeSpans"]
    assert ss[0]["scope"]["name"] == "bm-trace"
    osp = {s["name"]: s for s in ss[0]["spans"]}
    assert len(ss[0]["spans"]) == 12
    root = osp["trial trial-one"]
    assert "parentSpanId" not in root
    assert root["startTimeUnixNano"] == "0" and root["endTimeUnixNano"] == "20000000000"
    assert root["kind"] == 1 and root["status"] == {"code": 1}
    bash = osp["tool-6"]
    attrs = {a["key"]: a["value"] for a in bash["attributes"]}
    assert attrs["bm.kind"] == {"stringValue": "tool"}
    assert attrs["mlflow.spanType"] == {"stringValue": "TOOL"}
    assert attrs["exit_code"] == {"intValue": "1"}
    assert attrs["tool"] == {"stringValue": "bash"}
    assert bash["status"]["code"] == 2
    assert bash["spanId"] == "6" * 16 and bash["traceId"] == root["traceId"]
    assert bash["parentSpanId"] == "2" * 16
    json.dumps(req)


def test_attribute_value_types():
    a = it.attributes({"s": "x", "i": 3, "f": 1.5, "b": True, "n": None})
    d = {x["key"]: x["value"] for x in a}
    assert d == {"s": {"stringValue": "x"}, "i": {"intValue": "3"},
                 "f": {"doubleValue": 1.5}, "b": {"boolValue": True}}


def test_summary_numbers(trial):
    spans, _ = it.load_spans(trial)
    out = it.build_trace(spans, "trial-one")
    s = it.summarize(out)
    rows = {r["label"]: r for r in s["rows"]}
    main = rows["main"]
    assert main["wall"] == 20.0
    # the child session nested under tool 4 gets its own row, not main's
    assert main["llm"] == pytest.approx(4 + 2)
    # only top-level tools: tool 4 (10s) and tool 6 (3s); c and d are nested
    assert main["tool"] == pytest.approx(13)
    assert main["check"] == pytest.approx(1)
    child = rows["child"]
    assert child["wall"] == 8.0
    assert child["llm"] == pytest.approx(3)
    assert child["tool"] == pytest.approx(4)   # c counted, d nested in c
    assert child["check"] == 0  # helper check hangs under tool 4, a sibling of the child session
    total = s["total"]
    assert total["wall"] == 20.0
    assert total["llm"] == pytest.approx(9)
    assert total["tool"] == pytest.approx(13)
    assert total["check"] == pytest.approx(1)
    assert s["wall"] == 20.0
    slow = s["slowest"]
    assert [x["name"] for x in slow][:3] == ["tool-4", "tool-c", "tool-6"]
    assert slow[0]["seconds"] == 10.0
    assert len(slow) <= 10
    text = it.format_summary("trial-one", s)
    assert "main" in text and "total" in text.lower() and "tool-4" in text


def test_summary_falls_back_to_file_name(tmp_path):
    d = tmp_path / "t"
    d.mkdir()
    write(d / "h.spans.jsonl", [span("1", "check", 0, 2000, exit_code=0)])
    spans, _ = it.load_spans(d)
    s = it.summarize(it.build_trace(spans, "t"))
    assert [r["label"] for r in s["rows"]] == ["h.spans.jsonl"]
    assert s["rows"][0]["check"] == 2.0


# ---- HTTP -----------------------------------------------------------------

class Fake:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        return self.responses.pop(0)


def j(obj):
    return json.dumps(obj).encode()


def test_experiment_found():
    f = Fake([(200, j({"experiment": {"experiment_id": "7"}}))])
    assert it.get_or_create_experiment("http://h:5000/", "bm-eval", f) == "7"
    assert f.calls[0][0] == "GET"
    assert f.calls[0][1] == \
        "http://h:5000/api/2.0/mlflow/experiments/get-by-name?experiment_name=bm-eval"


def test_experiment_created_on_404():
    f = Fake([(404, j({"error_code": "RESOURCE_DOES_NOT_EXIST", "message": "x"})),
              (200, j({"experiment_id": "9"}))])
    assert it.get_or_create_experiment("http://h", "bm-eval", f) == "9"
    method, url, _, body = f.calls[1]
    assert (method, url) == ("POST", "http://h/api/2.0/mlflow/experiments/create")
    assert json.loads(body) == {"name": "bm-eval"}


def test_experiment_other_error():
    f = Fake([(500, b"boom")])
    with pytest.raises(it.ImportError_):
        it.get_or_create_experiment("http://h", "e", f)


def test_main_dry_run_prints_and_sends_nothing(trial, capsys):
    f = Fake([])
    rc = it.main([str(trial), "--dry-run", "--summary"], opener=f)
    out, err = capsys.readouterr()
    assert rc == 0 and f.calls == []
    first = json.loads(out.splitlines()[0])
    assert "resourceSpans" in first
    assert "main" in out
    assert "skipped 2" in err


def test_main_import_posts_with_headers(trial, capsys):
    f = Fake([(200, j({"experiment": {"experiment_id": "3"}})), (200, b"{}")])
    rc = it.main([str(trial), "--tracking-uri", "http://x:1", "--run-id", "r1"], opener=f)
    out, _ = capsys.readouterr()
    assert rc == 0
    method, url, headers, body = f.calls[1]
    assert (method, url) == ("POST", "http://x:1/v1/traces")
    h = {k.lower(): v for k, v in headers.items()}
    assert h["content-type"] == "application/json"
    assert h["x-mlflow-experiment-id"] == "3"
    assert h["x-mlflow-run-id"] == "r1"
    assert len(json.loads(body)["resourceSpans"][0]["scopeSpans"][0]["spans"]) == 12
    assert "trial-one" in out and "12" in out


def test_main_non_2xx_exits_1(trial, capsys):
    f = Fake([(200, j({"experiment": {"experiment_id": "3"}})), (400, b"bad")])
    rc = it.main([str(trial), "--tracking-uri", "http://x:1"], opener=f)
    _, err = capsys.readouterr()
    assert rc == 1 and "400" in err


def test_real_http_server(trial, capsys):
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            seen.append(("GET", self.path))
            self._send(404, {"error_code": "RESOURCE_DOES_NOT_EXIST"})

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(("POST", self.path, self.headers.get("x-mlflow-experiment-id")))
            self._send(200, {"experiment_id": "5"} if "create" in self.path else {})

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        rc = it.main([str(trial), "--tracking-uri", f"http://127.0.0.1:{srv.server_port}"])
    finally:
        srv.shutdown()
    assert rc == 0
    assert seen[0][0] == "GET"
    assert seen[1][:2] == ("POST", "/api/2.0/mlflow/experiments/create")
    assert seen[2] == ("POST", "/v1/traces", "5")


def _span(sid, parent, kind, start, end, **attrs):
    return {"trace": "a" * 32, "span": sid, "parent": parent, "name": attrs.pop("name", sid),
            "kind": kind, "start": start, "end": end, "attrs": attrs}


def test_session_row_counts_only_its_own_work_and_cost(tmp_path):
    d = tmp_path / "t"
    d.mkdir()
    lines = [
        _span("1" * 16, None, "session", 0, 10000, agent="orchestrator"),
        _span("2" * 16, "1" * 16, "llm", 0, 1000, cost_usd=0.5),
        _span("3" * 16, "1" * 16, "tool", 1000, 9000, name="orch_dispatch"),
        # a worker session that ran inside the dispatch call
        _span("4" * 16, None, "session", 2000, 8000, agent="executor"),
        _span("5" * 16, "4" * 16, "llm", 2000, 5000, cost_usd=0.25),
    ]
    (d / "x.spans.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    s = it.summarize(it.build_trace(it.load_spans(str(d))[0], "t"))
    rows = {r["label"]: r for r in s["rows"]}
    assert rows["orchestrator"]["llm"] == 1.0
    assert rows["orchestrator"]["cost"] == 0.5
    assert rows["executor"]["llm"] == 3.0
    assert rows["executor"]["cost"] == 0.25
    assert s["total"]["cost"] == 0.75
    assert "cost $" in it.format_summary("t", s)
