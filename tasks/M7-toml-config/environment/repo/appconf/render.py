import re

_SECRET = re.compile(r"(://[^:/@\s]+:)[^@\s]+(@)")


def redact(value):
    """Hide passwords embedded in URLs like db://user:pw@host."""
    if isinstance(value, str):
        return _SECRET.sub(r"\1***\2", value)
    return value


def render(cfg: dict) -> str:
    lines = []
    for section in sorted(cfg):
        lines.append(f"[{section}]")
        for key in sorted(cfg[section]):
            lines.append(f"{key} = {redact(cfg[section][key])!r}")
        lines.append("")
    return "\n".join(lines)
