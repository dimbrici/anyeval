import ast
import importlib
import os
import subprocess
import sys

import pytest

ROOT = os.getcwd()
if not os.path.isdir(os.path.join(ROOT, "lib")):
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

OLD_ALL = [
    "LibError", "ParseError", "ValidationError", "Entry", "Timesheet", "Summary",
    "parse_duration", "parse_date", "parse_tags", "parse_entry", "parse_timesheet",
    "format_duration", "format_entry", "format_timesheet", "format_report",
    "DEFAULT_DELIMITER", "MAX_MINUTES_PER_ENTRY",
]
LOCATIONS = {
    "errors": ["LibError", "ParseError", "ValidationError"],
    "models": ["Entry", "Timesheet", "Summary"],
    "parsing": ["parse_duration", "parse_date", "parse_tags", "parse_entry", "parse_timesheet", "_split_fields"],
    "formatting": ["format_duration", "format_entry", "format_timesheet", "format_report", "_pad"],
}


def fresh(code):
    env = dict(os.environ, PYTHONPATH=ROOT)
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=60)


def test_old_names_importable():
    import lib
    for name in OLD_ALL + ["_split_fields", "_pad", "__version__"]:
        assert hasattr(lib, name), name
    assert lib.__version__ == "1.3.0"
    assert sorted(lib.__all__) == sorted(OLD_ALL)
    assert lib.DEFAULT_DELIMITER == "|" and lib.MAX_MINUTES_PER_ENTRY == 1440
    ns = {}
    exec("from lib import *", ns)
    for name in OLD_ALL:
        assert name in ns


def test_util_still_there():
    import lib.util
    from lib.util import slugify, chunks, clamp
    assert lib.util.slugify("A b") == "a-b"
    assert list(chunks([1, 2, 3], 2)) == [[1, 2], [3]]
    assert clamp(5, 0, 3) == 3


def test_new_locations_and_identity():
    import lib
    for mod, names in LOCATIONS.items():
        m = importlib.import_module(f"lib.{mod}")
        for n in names:
            obj = getattr(m, n)
            assert getattr(lib, n) is obj, n
            if callable(obj):
                assert obj.__module__ == f"lib.{mod}", (n, obj.__module__)


def test_facade_has_no_definitions():
    tree = ast.parse(open(os.path.join(ROOT, "lib", "__init__.py")).read())
    bad = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))]
    assert not bad


@pytest.mark.parametrize("mod", ["errors", "models", "parsing", "formatting", "util"])
def test_each_submodule_imports_first_in_fresh_interpreter(mod):
    r = fresh(f"import lib.{mod}; import lib; print(lib.Entry.__module__)")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "lib.models"


def test_module_level_import_graph_is_acyclic_and_errors_is_a_leaf():
    mods = ["errors", "models", "parsing", "formatting", "util"]
    extra = [f[:-3] for f in os.listdir(os.path.join(ROOT, "lib"))
             if f.endswith(".py") and f != "__init__.py" and f[:-3] not in mods]
    mods += extra
    graph = {}
    for m in mods:
        tree = ast.parse(open(os.path.join(ROOT, "lib", m + ".py")).read())
        deps = set()
        for node in tree.body:  # module level only (incl. try/if blocks at top-level)
            for sub in ast.walk(node) if isinstance(node, (ast.If, ast.Try)) else [node]:
                if isinstance(sub, ast.ImportFrom):
                    if sub.level == 1:
                        if sub.module:
                            deps.add(sub.module.split(".")[0])
                        else:
                            deps.update(a.name for a in sub.names)
                    elif sub.level == 0 and sub.module and sub.module.split(".")[0] == "lib":
                        parts = sub.module.split(".")
                        deps.add(parts[1] if len(parts) > 1 else None)
                        if len(parts) == 1:
                            deps.update(a.name for a in sub.names)
                elif isinstance(sub, ast.Import):
                    for a in sub.names:
                        p = a.name.split(".")
                        if p[0] == "lib" and len(p) > 1:
                            deps.add(p[1])
        graph[m] = {d for d in deps if d in mods}
    assert graph["errors"] == set()
    color = {}

    def visit(n, path):
        color[n] = 1
        for d in graph[n]:
            assert color.get(d) != 1, f"cycle: {path + [n, d]}"
            if d not in color:
                visit(d, path + [n])
        color[n] = 2
    for m in graph:
        if m not in color:
            visit(m, [])


def test_behaviour_preserved():
    import lib
    line = "2024-03-05 | alice | apollo | 1h30m | #review #docs"
    e = lib.Entry.from_line(line)
    assert str(e) == line and e.project_slug == "apollo"
    assert lib.format_entry(e, delimiter=";") == "2024-03-05 ; alice ; apollo ; 1h30m ; #review #docs"
    s = lib.parse_timesheet(line + "\n# c\n2024-03-06|bob|apollo|45m\n")
    assert len(s) == 2 and s.total_minutes() == 135
    assert s.render().splitlines()[1].startswith("2024-03-06 | bob")
    assert s.render("person") == "alice    1h30m\nbob        45m"
    rep = lib.format_report(s)
    assert rep.startswith("Timesheet\n=========") and "alice: 1h30m (67%)" in rep
    assert lib.format_report(lib.Timesheet()).endswith("(no entries)")
    assert lib.Timesheet().summarize("person").share("x") == 0.0


def test_errors_and_validation_unchanged():
    import lib
    from lib.errors import ParseError
    with pytest.raises(lib.ParseError) as ei:
        lib.parse_timesheet("2024-03-05|a|p|1h\nbad line\n")
    assert ei.value.line_no == 2 and ei.value.text == "bad line"
    assert str(ei.value) == "expected 4 or 5 fields, got 1 (line 2)"
    assert ParseError is lib.ParseError and issubclass(ParseError, lib.LibError)
    with pytest.raises(lib.ValidationError) as vi:
        lib.parse_entry("2024-03-05|a|p|25h")
    assert vi.value.field == "minutes"
    s = lib.parse_timesheet("2024-03-05|a|p|1h\nzzz\n", skip_invalid=True)
    assert len(s) == 1 and s.skipped[0][0] == 2
    with pytest.raises(lib.ParseError):
        lib.parse_duration("1h75m")


def test_report_script_runs(tmp_path):
    p = tmp_path / "s.txt"
    p.write_text("2024-03-05|a|p|1h\n")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "report.py"), str(p)],
                       cwd=ROOT, env=dict(os.environ, PYTHONPATH=ROOT), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("weekly-report")
