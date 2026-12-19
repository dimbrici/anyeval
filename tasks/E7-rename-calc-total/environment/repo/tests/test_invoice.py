from billing.invoice import build_invoice


def test_invoice_totals_include_tax():
    inv = build_invoice("ann", [{"price": 10.0, "qty": 2}])
    assert inv["subtotal"] == 20.0
    assert inv["total"] == 24.0


def test_invoice_counts_items():
    inv = build_invoice("bob", [{"price": 1.0, "qty": 1}])
    assert inv["items"] == 1
