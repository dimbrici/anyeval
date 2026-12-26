"""Small helpers shared by the library and by scripts."""
import re


def slugify(text):
    text = re.sub(r"[^a-z0-9]+", "-", text.strip().lower())
    return text.strip("-")


def chunks(seq, n):
    if n <= 0:
        raise ValueError("n must be positive")
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def clamp(x, lo, hi):
    return max(lo, min(hi, x))
