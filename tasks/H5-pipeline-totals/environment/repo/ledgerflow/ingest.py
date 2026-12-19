"""Stage 1: parse feeds into Txn objects (original currency)."""
import csv
import io
import json

from .currency import BASE, convert
from .models import Txn

CSV_FIELDS = ("id", "date", "account", "category", "amount", "currency")


def _amount(raw):
    return float(str(raw).replace(",", "").strip())


def ingest_csv(text):
    reader = csv.DictReader(io.StringIO(text))
    missing = set(CSV_FIELDS) - set(reader.fieldnames or ())
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    out = []
    for row in reader:
        out.append(Txn(
            id=row["id"].strip(),
            date=row["date"].strip(),
            account=row["account"].strip(),
            category=row["category"],
            amount=_amount(row["amount"]),
            currency=row["currency"].strip().upper(),
        ))
    return out


def ingest_json(text):
    """JSON feed: a list of objects with the same keys as the CSV."""
    out = []
    for rec in json.loads(text):
        currency = rec["currency"].strip().upper()
        # the JSON feed is used by the finance dashboard, which wants USD figures
        amount = convert(_amount(rec["amount"]), currency, BASE)
        out.append(Txn(
            id=str(rec["id"]).strip(),
            date=rec["date"].strip(),
            account=rec["account"].strip(),
            category=rec["category"],
            amount=amount,
            currency=currency,
        ))
    return out
