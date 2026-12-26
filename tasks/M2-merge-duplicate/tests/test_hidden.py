import ast
import pathlib

import pytest

import contentkit
from contentkit.blog import Post, post_url, unique_slugs
from contentkit.catalog import build_catalog, find
from contentkit.handles import product_handle
from contentkit.slug import slugify

PKG = pathlib.Path(contentkit.__file__).parent


@pytest.mark.parametrize("text,kw,expected", [
    ("Hello, World!", {}, "hello-world"),
    ("Hello, World!", {"sep": "_"}, "hello_world"),
    ("  --Hello---World--  ", {"sep": "."}, "hello.world"),
    ("Crème brûlée à la façon", {"sep": "--"}, "creme--brulee--a--la--facon"),
    ("???", {"empty": "n/a"}, "n/a"),
    ("???", {}, "untitled"),
    ("alpha beta gamma", {"max_len": 11, "sep": "_"}, "alpha_beta"),
    ("alpha beta gamma", {"max_len": 10}, "alpha-beta"),
])
def test_slugify_params(text, kw, expected):
    assert slugify(text, **kw) == expected


def test_slugify_positional_max_len_unchanged():
    assert slugify("a" * 70, 5) == "aaaaa"
    assert len(slugify("word " * 30)) <= 60


@pytest.mark.parametrize("name,expected", [
    ("Blue Widget (XL)", "blue_widget_xl"),
    ("???", "item"),
    ("  Ünïcödé  Mug ", "unicode_mug"),
    ("x" * 60, "x" * 40),
    ("one two three four five six seven eight nine", "one_two_three_four_five_six_seven_eight"),
])
def test_product_handle_behaviour_preserved(name, expected):
    assert product_handle(name) == expected


def test_product_handle_max_len():
    assert product_handle("alpha beta gamma", 10) == "alpha_beta"
    assert product_handle("alpha beta gamma", max_len=5) == "alpha"


def test_callers_unchanged():
    assert post_url(Post("Why Tests Matter?")) == "https://blog.example.com/posts/why-tests-matter/"
    assert unique_slugs([Post("Hi"), Post("hi!"), Post("???"), Post("")]) == ["hi", "hi-2", "untitled", "untitled-2"]
    cat = build_catalog([{"name": "Red Mug", "price": 5}, {"name": "red  MUG", "price": 6}, {"name": "!!", "price": 1}])
    assert set(cat) == {"red_mug", "item"}
    assert cat["red_mug"]["price"] == 6
    assert find(cat, "Red-Mug")["handle"] == "red_mug"


def test_handles_module_only_delegates():
    tree = ast.parse((PKG / "handles.py").read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert "re" not in imported and "unicodedata" not in imported
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "product_handle")
    body = [s for s in fn.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    assert len(body) == 1 and isinstance(body[0], ast.Return)
    call = body[0].value
    assert isinstance(call, ast.Call) and getattr(call.func, "id", getattr(call.func, "attr", None)) == "slugify"


def test_folding_logic_in_exactly_one_module():
    hits = [p.name for p in PKG.rglob("*.py") if "unicodedata.normalize" in p.read_text()]
    assert hits == ["slug.py"]
