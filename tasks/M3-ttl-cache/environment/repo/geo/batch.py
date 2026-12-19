from dataclasses import dataclass, field

from .lookup import normalize_key


@dataclass
class BatchResult:
    found: dict = field(default_factory=dict)
    missing: list = field(default_factory=list)

    @property
    def hit_rate(self) -> float:
        total = len(self.found) + len(self.missing)
        return len(self.found) / total if total else 0.0


def resolve_many(resolver, keys) -> BatchResult:
    """Resolve each distinct (normalised) key once, preserving first-seen order."""
    result = BatchResult()
    seen = set()
    for key in keys:
        norm = normalize_key(key)
        if norm in seen or not norm:
            continue
        seen.add(norm)
        rec = resolver.resolve(norm)
        if rec is None:
            result.missing.append(norm)
        else:
            result.found[norm] = rec
    return result


def countries(result: BatchResult) -> dict:
    counts = {}
    for rec in result.found.values():
        counts[rec["country"]] = counts.get(rec["country"], 0) + 1
    return dict(sorted(counts.items()))
