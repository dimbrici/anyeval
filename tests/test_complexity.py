import json
from pathlib import Path

from anyeval.complexity import Measure, cyclomatic, main, measure, nesting, parse, score_job

BASE = "def keep(x):\n    return x\n"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def tree_of(root: Path, **files: str) -> Path:
    for name, text in files.items():
        write(root / name.replace("__", "/").replace("_py", ".py"), text)
    return root


def cc(src: str) -> int:
    return cyclomatic(parse(src).body[0])


def test_cyclomatic_counts_each_decision_point():
    assert cc("def f():\n    return 1\n") == 1
    assert cc("def f(a, b):\n    if a and b:\n        return 1\n    return 2\n") == 3  # if + and
    assert cc("def f(xs):\n    return [x for x in xs if x]\n") == 3  # comprehension loop + its if
    assert cc("def f():\n    try:\n        pass\n    except A:\n        pass\n    except B:\n        pass\n") == 3


def test_a_nested_function_is_counted_on_its_own():
    assert cc("def f(a):\n    def g(b):\n        if b:\n            return 1\n    return g\n") == 1


def depth(src: str) -> int:
    return nesting(parse(src).body[0])


def test_nesting_is_the_deepest_chain_of_blocks_inside_a_function():
    assert depth("def f():\n    return 1\n") == 0
    assert depth("def f(a):\n    if a:\n        return 1\n") == 1
    assert depth("def f(xs):\n    for x in xs:\n        if x:\n            while x:\n                x -= 1\n") == 3
    assert depth("def f(a):\n    if a:\n        pass\n    if a:\n        pass\n") == 1  # side by side is not nested
    assert depth("def f():\n    with a:\n        try:\n            pass\n        except E:\n            if b:\n                pass\n") == 3
    assert depth("async def f(xs):\n    async for x in xs:\n        async with x:\n            pass\n") == 2


def test_elif_is_flat_but_an_if_inside_else_is_nested():
    assert depth("def f(a):\n    if a:\n        pass\n    elif b:\n        pass\n    elif c:\n        pass\n    else:\n        pass\n") == 1
    assert depth("def f(a):\n    if a:\n        pass\n    else:\n        if b:\n            pass\n") == 2


def test_match_is_one_level_and_its_cases_are_not_another():
    assert depth("def f(a):\n    match a:\n        case 1:\n            pass\n") == 1
    assert depth("def f(a):\n    match a:\n        case 1:\n            if a:\n                pass\n") == 2


def test_comprehensions_and_nested_functions_do_not_add_depth():
    assert depth("def f(xs):\n    return [y for x in xs for y in x if y]\n") == 0
    assert depth("def f(a):\n    if a:\n        def g(b):\n            if b:\n                if a:\n                    pass\n    return g\n") == 1  # g is measured on its own


def test_max_nest_is_the_deepest_new_or_changed_function(tmp_path):
    base = tree_of(tmp_path / "base", mod_py=BASE)
    new = tree_of(tmp_path / "new", mod_py=BASE + "\n\ndef deep(a):\n    for x in a:\n        if x:\n            return x\n\n\ndef flat(a):\n    return a\n")

    assert measure(base, new).max_nest == 2


def test_no_change_measures_zero(tmp_path):
    base = tree_of(tmp_path / "base", mod_py=BASE)
    same = tree_of(tmp_path / "same", mod_py=BASE)

    assert measure(base, same) == Measure()


def test_a_new_function_adds_lines_a_file_and_complexity(tmp_path):
    base = tree_of(tmp_path / "base", mod_py=BASE)
    new = tree_of(tmp_path / "new", mod_py=BASE + "\n\ndef pick(a):\n    if a:\n        return 1\n    return 2\n")

    m = measure(base, new)

    assert (m.files, m.new, m.max_cc, m.total_cc) == (1, 1, 2, 2) and m.lines > 0


def test_a_changed_function_counts_but_is_not_new(tmp_path):
    base = tree_of(tmp_path / "base", mod_py="def f(a):\n    return a\n")
    new = tree_of(tmp_path / "new", mod_py="def f(a):\n    if a:\n        return a\n    return 0\n")

    m = measure(base, new)

    assert (m.new, m.total_cc) == (0, 2)


def test_tests_and_agent_tests_are_not_counted(tmp_path):
    base = tree_of(tmp_path / "base", mod_py=BASE)
    new = tree_of(tmp_path / "new", mod_py=BASE, tests__test_mod_py="def test_a():\n    pass\n", agent_tests__helper_py="x = 1\n", test_other_py="y = 2\n")

    assert measure(base, new) == Measure()


def test_a_copied_function_is_counted_as_duplicated_lines(tmp_path):
    base = tree_of(tmp_path / "base", mod_py=BASE)
    copy = "def {}(a):\n    if a:\n        return a + 1\n    return 0\n"
    new = tree_of(tmp_path / "new", mod_py=BASE + "\n" + copy.format("one") + "\n" + copy.format("two"))

    assert measure(base, new).dup == 4  # the second copy


def test_a_file_that_does_not_parse_still_counts_lines_but_not_complexity(tmp_path):
    base = tree_of(tmp_path / "base", mod_py=BASE)
    new = tree_of(tmp_path / "new", mod_py=BASE + "def broken(:\n")

    m = measure(base, new)

    assert m.lines == 1 and m.total_cc == 0


def make_task(tasks: Path, *, overlay: str | None) -> None:
    write(tasks / "T1" / "environment" / "repo" / "mod.py", BASE)
    if overlay is not None:
        write(tasks / "T1" / "solution" / "overlay" / "mod.py", overlay)


def make_trial(job: Path, code: str) -> None:
    write(job / "t__1" / "result.json", json.dumps({"task_name": "T1"}))
    write(job / "t__1" / "artifacts" / "app" / "mod.py", code)


REF = BASE + "\n\ndef pick(a):\n    if a:\n        return 1\n    return 2\n"
BIG = BASE + "\n\ndef pick(a, b):\n    if a:\n        if b:\n            return 1\n        return 3\n    elif b:\n        return 4\n    return 2\n"


def test_the_agent_is_compared_with_the_reference_as_a_ratio(tmp_path):
    make_task(tmp_path / "tasks", overlay=REF)
    make_trial(tmp_path / "job", BIG)

    [row] = score_job(tmp_path / "tasks", tmp_path / "job")

    assert row.agent["total_cc"] == 4 and row.reference["total_cc"] == 2 and row.ratio["total_cc"] == 2.0


def test_a_task_whose_reference_is_not_code_is_not_applicable(tmp_path):
    make_task(tmp_path / "tasks", overlay=None)
    make_trial(tmp_path / "job", BIG)

    [row] = score_job(tmp_path / "tasks", tmp_path / "job")

    assert row.agent is None and row.note.startswith("n/a")


def test_a_reference_that_changes_no_code_is_not_applicable(tmp_path):
    make_task(tmp_path / "tasks", overlay=BASE)
    make_trial(tmp_path / "job", BIG)

    [row] = score_job(tmp_path / "tasks", tmp_path / "job")

    assert row.agent is None and "no Python code" in row.note


def test_scoring_never_writes_to_the_job_and_never_runs_the_code(tmp_path):
    make_task(tmp_path / "tasks", overlay=REF)
    make_trial(tmp_path / "job", BASE + "\nraise SystemExit('executed')\nopen('/tmp/anyeval-complexity-ran', 'w')\n")
    before = sorted(p.relative_to(tmp_path / "job").as_posix() for p in (tmp_path / "job").rglob("*"))

    score_job(tmp_path / "tasks", tmp_path / "job")

    assert sorted(p.relative_to(tmp_path / "job").as_posix() for p in (tmp_path / "job").rglob("*")) == before
    assert not Path("/tmp/anyeval-complexity-ran").exists()


def test_the_command_prints_a_table_and_json(tmp_path, capsys):
    make_task(tmp_path / "tasks", overlay=REF)
    make_trial(tmp_path / "job", BIG)

    assert main([str(tmp_path / "tasks"), str(tmp_path / "job")]) == 0
    assert "| t__1 | T1 |" in capsys.readouterr().out
    main([str(tmp_path / "tasks"), str(tmp_path / "job"), "--json"])
    assert json.loads(capsys.readouterr().out)[0]["ratio"]["total_cc"] == 2.0
