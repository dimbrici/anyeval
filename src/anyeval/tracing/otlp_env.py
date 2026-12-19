"""The OTLP exporter settings an agent inside a container needs to reach our endpoint.

anyeval runs on the host and sends to an endpoint such as http://127.0.0.1:5000. Inside a
container 127.0.0.1 is the container itself, so a loopback host is swapped for the name the
container uses for the host. host.docker.internal works on Docker Desktop and on Colima.
ANYEVAL_AGENT_OTLP_ENDPOINT overrides the result when neither fits.
"""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlsplit, urlunsplit

LOOPBACK = {"127.0.0.1", "localhost", "::1"}
FORWARDED = (
    "OTEL_EXPORTER_OTLP_ENDPOINT",
    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    "OTEL_EXPORTER_OTLP_HEADERS",
    "OTEL_EXPORTER_OTLP_TRACES_HEADERS",
)
ENDPOINTS = ("OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")


def agent_otlp_env(env: Mapping[str, str], container_host: str = "host.docker.internal") -> dict[str, str]:
    """The standard OTEL_EXPORTER_OTLP_* variables from `env`, with endpoints the container can reach."""
    out = {key: env[key] for key in FORWARDED if env.get(key)}
    if override := env.get("ANYEVAL_AGENT_OTLP_ENDPOINT"):
        for key in ENDPOINTS:
            out.pop(key, None)
        out["OTEL_EXPORTER_OTLP_ENDPOINT"] = override
        return out
    for key in ENDPOINTS:
        if key in out:
            out[key] = _reachable(out[key], container_host)
    return out


def _reachable(url: str, container_host: str) -> str:
    parts = urlsplit(url)
    if parts.hostname not in LOOPBACK:
        return url
    netloc = container_host + (f":{parts.port}" if parts.port else "")
    return urlunsplit(parts._replace(netloc=netloc))
