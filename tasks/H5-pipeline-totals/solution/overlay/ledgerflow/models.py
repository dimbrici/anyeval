from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Txn:
    id: str
    date: str          # ISO yyyy-mm-dd
    account: str
    category: str
    amount: Decimal
    currency: str

    @property
    def month(self):
        return self.date[:7]
