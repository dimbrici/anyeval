from dataclasses import dataclass


@dataclass(frozen=True)
class Txn:
    id: str
    date: str          # ISO yyyy-mm-dd
    account: str
    category: str
    amount: float
    currency: str

    @property
    def month(self):
        return self.date[:7]
