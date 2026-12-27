from dataclasses import dataclass, field
from decimal import Decimal

from .aggregate import grand_total, totals_by
from .currency import BASE
from .ingest import ingest_csv, ingest_json
from .normalise import normalise


@dataclass
class Report:
    base: str
    count: int
    grand_total: Decimal
    by_category: dict = field(default_factory=dict)
    by_month: dict = field(default_factory=dict)
    by_account: dict = field(default_factory=dict)


def run(csv_text=None, json_text=None, base=BASE):
    txns = []
    if csv_text:
        txns += ingest_csv(csv_text)
    if json_text:
        txns += ingest_json(json_text)
    txns = normalise(txns, base)
    return Report(
        base=base,
        count=len(txns),
        grand_total=grand_total(txns),
        by_category=totals_by(txns, lambda t: t.category),
        by_month=totals_by(txns, lambda t: t.month),
        by_account=totals_by(txns, lambda t: t.account),
    )
