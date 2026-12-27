import json
from decimal import Decimal as D

import pytest

from ledgerflow import run
from ledgerflow.ingest import ingest_csv, ingest_json
from ledgerflow.report import render

HEADER = "id,date,account,category,amount,currency\n"


def big_fixture():
    cats = ["Food", "Travel", "Rent", "Fun"]
    amounts = {"USD": "0.10", "EUR": "19.99", "GBP": "9.50", "JPY": "150", "CHF": "3.33"}
    rows = ["id,date,account,category,amount,currency"]
    for i in range(60):
        cat = cats[i % 4]
        cur = ["USD", "EUR", "GBP", "JPY", "CHF"][i % 5]
        acct = "main" if i % 2 else "side"
        shown = cat if i % 7 else " " + cat.lower() + "  "
        rows.append(f"c{i},2024-{1 + i % 3:02d}-{1 + i % 27:02d},{acct},{shown},{amounts[cur]},{cur}")
    recs = []
    jam = {"EUR": "80.00", "GBP": "13.50", "JPY": "150"}
    for i in range(20):
        cur = ["EUR", "GBP", "JPY"][i % 3]
        recs.append({"id": f"j{i}", "date": f"2024-{1 + i % 3:02d}-{1 + i:02d}",
                     "account": "main" if i % 3 else "side", "category": cats[(i * 3) % 4],
                     "amount": jam[cur], "currency": cur})
    return "\n".join(rows) + "\n", json.dumps(recs)


def test_big_fixture_exact_totals():
    csv_text, json_text = big_fixture()
    r = run(csv_text, json_text)
    assert r.count == 80
    assert r.grand_total == D("1192.91")
    assert isinstance(r.grand_total, D)
    assert r.by_category == {"food": D("323.61"), "fun": D("238.22"), "rent": D("307.47"), "travel": D("323.61")}
    assert r.by_month == {"2024-01": D("758.80"), "2024-02": D("274.05"), "2024-03": D("160.06")}
    assert r.by_account == {"main": D("357.11"), "side": D("835.80")}
    assert all(isinstance(v, D) for d in (r.by_category, r.by_month, r.by_account) for v in d.values())
    assert list(r.by_category) == sorted(r.by_category) and list(r.by_month) == sorted(r.by_month)


def test_sum_of_cents_is_exact_not_float():
    rows = "".join(f"{i},2024-01-01,main,x,0.10,USD\n" for i in range(100))
    r = run(HEADER + rows)
    assert r.grand_total == D("10.00") and isinstance(r.grand_total, D)
    assert str(r.grand_total) == "10.00"
    r = run(HEADER + "a,2024-01-01,m,x,0.10,USD\nb,2024-01-01,m,x,0.20,USD\n")
    assert r.by_category["x"] == D("0.30")


@pytest.mark.parametrize("amount,cur,expected", [
    ("9.50", "GBP", "12.07"),      # 12.065 -> half up
    ("13.50", "GBP", "17.15"),     # 17.145
    ("150", "JPY", "1.01"),        # 1.005
    ("250", "JPY", "1.68"),        # 1.675
    ("-9.50", "GBP", "-12.07"),    # half-up is away from zero
    ("0.01", "EUR", "0.01"),       # 0.0108
    ("1,000.50", "USD", "1000.50"),
])
def test_conversion_rounds_half_up_once(amount, cur, expected):
    r = run(f'{HEADER}1,2024-05-05,main,x,"{amount}",{cur}\n')
    assert r.grand_total == D(expected)
    assert r.by_category["x"] == D(expected)


def test_grouping_does_not_depend_on_input_order():
    rows = ("1,2024-01-01,a,Food,1.00,USD\n2,2024-02-01,b,Rent,2.00,USD\n"
            "3,2024-01-02,a,Food,4.00,USD\n4,2024-02-03,b,Rent,8.00,USD\n"
            "5,2024-01-09,c,Food,16.00,USD\n")
    r = run(HEADER + rows)
    assert r.by_category == {"food": D("21.00"), "rent": D("10.00")}
    assert r.by_month == {"2024-01": D("21.00"), "2024-02": D("10.00")}
    assert r.by_account == {"a": D("5.00"), "b": D("10.00"), "c": D("16.00")}
    r2 = run(HEADER + "".join(reversed(rows.splitlines(True))))
    assert (r2.by_category, r2.by_month, r2.by_account) == (r.by_category, r.by_month, r.by_account)


def test_json_amounts_converted_exactly_once():
    js = json.dumps([{"id": "j1", "date": "2024-03-01", "account": "m", "category": "Travel",
                      "amount": "100.00", "currency": "EUR"},
                     {"id": "j2", "date": "2024-03-02", "account": "m", "category": "Travel",
                      "amount": 10.5, "currency": "gbp"}])
    r = run(None, js)
    assert r.by_category == {"travel": D("108.00") + D("13.34")}  # 10.5*1.27 = 13.335 -> 13.34
    csv_r = run(HEADER + "1,2024-03-01,m,Travel,100.00,EUR\n")
    assert csv_r.grand_total == D("108.00")


def test_ingest_stage_keeps_original_currency_and_decimals():
    js = json.dumps([{"id": "j1", "date": "2024-03-01", "account": "m", "category": "T",
                      "amount": "80.00", "currency": "eur"}])
    (t,) = ingest_json(js)
    assert t.amount == D("80.00") and isinstance(t.amount, D) and t.currency == "EUR"
    (c,) = ingest_csv(HEADER + '1,2024-03-01,m,T,"1,234.56",chf\n')
    assert c.amount == D("1234.56") and c.currency == "CHF"


def test_other_base_currency():
    r = run(HEADER + "1,2024-01-01,m,x,100,USD\n2,2024-01-02,m,x,100,JPY\n3,2024-01-03,m,x,50,GBP\n", base="EUR")
    # 100/1.08=92.592..->92.59 ; 100*0.0067/1.08=0.62037->0.62 ; 50*1.27/1.08=58.796..->58.80
    assert r.grand_total == D("92.59") + D("0.62") + D("58.80")
    assert r.base == "EUR"


def test_dedupe_first_wins_and_refunds():
    csv_text = HEADER + "1,2024-01-01,m,x,10.00,USD\n2,2024-01-02,m,x,-4.25,USD\n"
    js = json.dumps([{"id": 1, "date": "2024-01-03", "account": "m", "category": "x",
                      "amount": "999", "currency": "USD"}])
    r = run(csv_text, js)
    assert r.count == 2 and r.grand_total == D("5.75")


def test_render_output_format_unchanged():
    out = render(run(HEADER + "1,2024-01-05,main,Food,10.00,USD\n2,2024-02-09,main,Rent,9.50,GBP\n"))
    assert out.splitlines() == [
        "Report (USD) - 2 transactions",
        "Category totals",
        "  food         10.00",
        "  rent         12.07",
        "Month totals",
        "  2024-01         10.00",
        "  2024-02         12.07",
        "Account totals",
        "  main         22.07",
        "Grand total  22.07",
    ]
