import json

import pytest

from inventory.cli import main

KEYS = {"sku", "name", "qty", "price", "value", "tags"}


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "stock.json"
    path.write_text(json.dumps([
        {"sku": "B200", "name": "Bolt", "qty": 100, "price": 0.25, "tags": ["hw"]},
        {"sku": "A100", "name": "Anvil", "qty": 2, "price": 149.5, "tags": ["hw", "heavy"]},
        {"sku": "C300", "name": "Cable", "qty": 0, "price": 3.0},
        {"sku": "D400", "name": "Caf\u00e9 m\u00fcsli", "qty": 3, "price": 4.1, "tags": ["food"]},
    ], ensure_ascii=False), encoding="utf-8")
    return str(path)


def run(capsys, *argv):
    rc = main(list(argv))
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def test_list_json_shape(db, capsys):
    rc, out, err = run(capsys, "--db", db, "list", "--json")
    assert rc == 0
    doc = json.loads(out)
    assert set(doc) == {"count", "total_value", "items"}
    assert doc["count"] == 4 == len(doc["items"])
    assert doc["total_value"] == pytest.approx(336.3)
    assert all(set(i) == KEYS for i in doc["items"])


def test_list_json_order_and_types(db, capsys):
    _, out, _ = run(capsys, "--db", db, "list", "--json")
    items = json.loads(out)["items"]
    assert [i["sku"] for i in items] == ["A100", "B200", "C300", "D400"]
    a = items[0]
    assert a == {"sku": "A100", "name": "Anvil", "qty": 2, "price": 149.5,
                 "value": 299.0, "tags": ["hw", "heavy"]}
    assert isinstance(a["qty"], int) and isinstance(a["tags"], list)
    assert items[2]["tags"] == []


def test_list_json_tag_filter_either_flag_order(db, capsys):
    for argv in (["list", "--tag", "hw", "--json"], ["list", "--json", "--tag", "hw"]):
        rc, out, _ = run(capsys, "--db", db, *argv)
        doc = json.loads(out)
        assert rc == 0
        assert [i["sku"] for i in doc["items"]] == ["A100", "B200"]
        assert doc["count"] == 2
        assert doc["total_value"] == pytest.approx(324.0)


def test_list_json_empty(db, capsys):
    rc, out, _ = run(capsys, "--db", db, "list", "--tag", "nope", "--json")
    assert rc == 0
    assert json.loads(out) == {"count": 0, "total_value": 0, "items": []}


def test_show_json(db, capsys):
    rc, out, err = run(capsys, "--db", db, "show", "A100", "--json")
    assert rc == 0 and err == ""
    assert json.loads(out) == {"sku": "A100", "name": "Anvil", "qty": 2,
                               "price": 149.5, "value": 299.0, "tags": ["hw", "heavy"]}


def test_show_json_missing_exit_code_and_streams(db, capsys):
    rc, out, err = run(capsys, "--db", db, "show", "NOPE", "--json")
    assert rc == 1
    assert out == ""
    assert "no such item: NOPE" in err


def test_json_unicode_roundtrip(db, capsys):
    _, out, _ = run(capsys, "--db", db, "show", "D400", "--json")
    assert json.loads(out)["name"] == "Caf\u00e9 m\u00fcsli"


def test_human_output_unchanged(db, capsys):
    _, out, _ = run(capsys, "--db", db, "list")
    assert out == (
        "SKU      NAME         QTY     PRICE\n"
        "A100     Anvil          2    149.50\n"
        "B200     Bolt         100      0.25\n"
        "C300     Cable          0      3.00\n"
        "D400     Café müsli     3      4.10\n"
        "Total value: 336.30\n"
    )
    _, out, _ = run(capsys, "--db", db, "show", "A100")
    assert out == ("SKU:    A100\nName:   Anvil\nQty:    2\nPrice:  149.50\n"
                   "Value:  299.00\nTags:   hw, heavy\n")
    rc, out, err = run(capsys, "--db", db, "show", "NOPE")
    assert (rc, out) == (1, "") and "no such item: NOPE" in err


def test_add_unaffected_and_usage_error(db, capsys):
    rc, out, _ = run(capsys, "--db", db, "add", "E1", "Eel", "1", "2")
    assert rc == 0 and out == "added E1\n"
    rc, _, _ = run(capsys, "--db", db, "add", "E2", "Eel", "1", "2", "--json")
    assert rc == 2
