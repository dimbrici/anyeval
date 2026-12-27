"""Invoice construction."""
from billing.pricing import TAX_RATE, compute_total


def build_invoice(customer, items) -> dict:
    subtotal = compute_total(items)
    tax = round(subtotal * TAX_RATE, 2)
    return {
        "customer": customer,
        "items": len(items),
        "subtotal": subtotal,
        "tax": tax,
        "total": round(subtotal + tax, 2),
    }
