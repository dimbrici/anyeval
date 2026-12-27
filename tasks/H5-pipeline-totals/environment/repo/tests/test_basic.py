from ledgerflow import run
from ledgerflow.currency import convert
from ledgerflow.ingest import ingest_csv
from ledgerflow.normalise import normalise_category
from ledgerflow.report import render

CSV = """id,date,account,category,amount,currency
1,2024-01-05,main,Food,10.00,USD
2,2024-01-09,main,food ,"1,000.50",USD
3,2024-02-01,side,Rent,500.00,USD
"""


def test_ingest_and_counts():
    assert len(ingest_csv(CSV)) == 3
    r = run(CSV)
    assert r.count == 3 and r.by_month["2024-02"] == 500


def test_helpers():
    assert normalise_category("  Eating   Out ") == "eating out"
    assert convert(100, "USD") == 100


def test_render():
    out = render(run(CSV))
    assert out.splitlines()[0] == "Report (USD) - 3 transactions"
    assert "Grand total  1510.50" in out
