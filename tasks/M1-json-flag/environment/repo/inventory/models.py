from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    qty: int
    price: float
    tags: tuple = ()

    @property
    def value(self) -> float:
        return round(self.qty * self.price, 2)

    def to_record(self) -> dict:
        return {
            "sku": self.sku,
            "name": self.name,
            "qty": self.qty,
            "price": self.price,
            "tags": list(self.tags),
        }

    @classmethod
    def from_record(cls, rec: dict) -> "Item":
        return cls(
            sku=rec["sku"],
            name=rec["name"],
            qty=int(rec["qty"]),
            price=float(rec["price"]),
            tags=tuple(rec.get("tags", ())),
        )
