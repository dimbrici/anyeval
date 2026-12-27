import re
from pathlib import Path

from billing.cli import main as cli_main
from billing.invoice import build_invoice
from billing.report import daily_report


def test_compute_total_basic():
    from billing.pricing import compute_total
    assert compute_total([{"price": 2.5, "qty": 4}]) == 10.0
    assert compute_total([{"price": 1.0, "qty": 2}, {"price": 0.5, "qty": 3}]) == 3.5


def test_compute_total_empty_and_rounding():
    from billing.pricing import compute_total
    assert compute_total([]) == 0
    assert compute_total([{"price": 0.1, "qty": 3}]) == 0.3


def test_build_invoice_with_several_items():
    inv = build_invoice("cara", [{"price": 5.0, "qty": 1}, {"price": 2.5, "qty": 2}])
    assert inv["subtotal"] == 10.0
    assert inv["tax"] == 2.0
    assert inv["total"] == 12.0
    assert inv["items"] == 2


def test_daily_report_sums_orders():
    orders = [[{"price": 1.0, "qty": 2}], [{"price": 3.0, "qty": 1}]]
    assert daily_report(orders) == 5.0


def test_cli_prints_total(capsys):
    assert cli_main(["2.5:2", "1:1"]) == 0
    assert capsys.readouterr().out == "6.00\n"


def test_old_name_gone_from_package_and_new_name_defined():
    pkg = Path.cwd() / "billing"
    sources = list(pkg.rglob("*.py"))
    assert sources, "no source files found in billing/"
    for src in sources:
        assert not re.search(r"\bcalc_total\b", src.read_text()), f"old name still in {src}"
    assert re.search(r"def compute_total\(", (pkg / "pricing.py").read_text())
    import billing.pricing as pricing
    assert not hasattr(pricing, "calc_total")
