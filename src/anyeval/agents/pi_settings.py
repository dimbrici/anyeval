"""An arm's pi settings on top of the ones the image already has.

The image's settings.json is what loads its packages, such as pi-meter and the model
provider, so an arm's settings are merged into it and never written over it.
"""

from __future__ import annotations

import json
from typing import Any

# Pi's lists of things to load. An arm adds to them; any other list, such as `npmCommand`,
# is one value and the arm's replaces it.
RESOURCE_LISTS = {"packages", "extensions", "skills", "prompts", "themes"}


def parse_settings(text: str, path: str) -> dict[str, Any]:
    """The settings in `text`, the content of `path`; no content means no settings."""
    if not text.strip():
        return {}
    try:
        settings = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"{path} is not valid JSON, so pi_settings cannot be added to it: {error}") from error
    if not isinstance(settings, dict):
        raise ValueError(f"{path} is not a JSON object, so pi_settings cannot be added to it")
    return settings


def merge_settings(image: dict[str, Any], arm: dict[str, Any]) -> dict[str, Any]:
    """`image` with `arm` on top: objects merge key by key, resource lists are joined."""
    merged = dict(image)
    for key, value in arm.items():
        old = merged.get(key)
        if isinstance(old, dict) and isinstance(value, dict):
            merged[key] = merge_settings(old, value)
        elif key in RESOURCE_LISTS and isinstance(old, list) and isinstance(value, list):
            merged[key] = _join(old, value)
        else:
            merged[key] = value
    return merged


def _join(image: list[Any], arm: list[Any]) -> list[Any]:
    """The image's entries, then the arm's. An arm's entry for the same thing takes its place.

    Pi keeps the first of two entries for one package, so a second one would be ignored.
    """
    joined = list(image)
    for entry in arm:
        same = [i for i, old in enumerate(joined) if _identity(old) == _identity(entry)]
        if same:
            joined[same[0]] = entry
        else:
            joined.append(entry)
    return joined


def _identity(entry: Any) -> str:
    """What an entry loads, as pi tells packages apart: without the npm version or git ref."""
    source = entry.get("source") if isinstance(entry, dict) else entry
    source = str(source)
    if source.startswith(("npm:", "git:")):
        # The `@` that starts an npm scope or an ssh address is not a version.
        head, at, tail = source.rpartition("@")
        if at and head[-1] not in ":/" and "/" not in tail and ":" not in tail:
            return head
    return source
