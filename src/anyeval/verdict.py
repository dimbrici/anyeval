"""The verdict for one Harbor trial of a pi agent.

    not-run     the agent gave no genuine stop signal: killed, timed out, never started,
                aborted, or ended on a provider error (pi exits 0 on those, so Harbor
                records a reward 0 that says nothing about the agent's work)
    not-graded  the agent stopped genuinely, but the check produced no usable 0/1 reward
    pass/fail   otherwise, the check's reward

The two files are parsed once into TrialEvidence; decide() is pure.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

Verdict = Literal["pass", "fail", "not-run", "not-graded"]
VERDICTS: tuple[Verdict, ...] = ("pass", "fail", "not-run", "not-graded")

PI_LOG = Path("agent") / "pi.txt"
"""Where Harbor's pi agent writes pi's JSON event stream."""

TURN_MARKER = "anyeval_turn"
"""Event type of the line a scripted trial writes before each turn's events."""


@dataclass(frozen=True)
class AgentEnd:
    settled: bool
    stop_reason: str | None
    reason: str = ""


@dataclass(frozen=True)
class Check:
    scored: bool
    reward: float | None
    why: str = ""


@dataclass(frozen=True)
class TrialEvidence:
    agent: AgentEnd
    check: Check
    exception: str | None  # Harbor keeps only the first exception of a trial


@dataclass(frozen=True)
class VerdictRecord:
    verdict: Verdict
    reason: str
    stop_reason: str | None
    reward: float | None
    exception: str | None


def decide(evidence: TrialEvidence) -> VerdictRecord:
    agent, check, exception = evidence.agent, evidence.check, evidence.exception

    def record(verdict: Verdict, reason: str) -> VerdictRecord:
        return VerdictRecord(verdict, reason, agent.stop_reason, check.reward, exception)

    if not agent.settled:
        return record("not-run", agent.reason)
    if not check.scored:
        return record("not-graded", check.why)
    if exception is not None:
        return record("not-graded", f"check scored but Harbor recorded {exception}")
    return record("pass", "check passed") if check.reward == 1 else record("fail", "check failed")


def judge_trial(trial_dir: Path) -> VerdictRecord:
    return decide(read_trial(Path(trial_dir)))


# ---- boundary: raw files -> TrialEvidence ----


def read_trial(trial_dir: Path) -> TrialEvidence:
    result_path = trial_dir / "result.json"
    if not result_path.exists():
        raise FileNotFoundError(f"broken trial record: {result_path} is missing")
    result = json.loads(result_path.read_text())
    pi_path = trial_dir / PI_LOG
    pi_text = pi_path.read_text() if pi_path.exists() else ""
    exception = (result.get("exception_info") or {}).get("exception_type")
    return TrialEvidence(parse_agent_end(pi_text), parse_check(result), exception)


def parse_check(result: dict[str, Any]) -> Check:
    raw = ((result.get("verifier_result") or {}).get("rewards") or {}).get("reward")
    reward = raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None
    if result.get("reward_valid") is not True:
        return Check(False, reward, "Harbor marked the reward invalid")
    if reward is None:
        return Check(False, None, "check wrote no reward")
    if reward not in (0, 1):
        return Check(False, reward, f"reward {reward} is not 0 or 1")
    return Check(True, reward)


_ERROR_STOPS = {"error", "aborted"}


def parse_agent_end(pi_text: str) -> AgentEnd:
    events = _last_turn([event for line in pi_text.splitlines() for event in _parse_line(line)])
    settled = _last(events, lambda e: e.get("type") == "agent_settled")
    if settled is None:
        return AgentEnd(False, None, "no agent_settled event: killed, timed out or never started")
    stop_reason = _last_stop_reason(events)
    if settled.get("aborted") is True:
        return AgentEnd(False, stop_reason, "agent settled with aborted=true")
    if stop_reason in _ERROR_STOPS:
        return AgentEnd(False, stop_reason, f"agent ended on an error: {_retry_error(events)}")
    return AgentEnd(True, stop_reason)


def _last_turn(events: list[dict]) -> list[dict]:
    """The events after the last turn marker of a scripted trial; all of them without markers."""
    starts = [i for i, event in enumerate(events) if event.get("type") == TURN_MARKER]
    return events[starts[-1] + 1 :] if starts else events


def _last_stop_reason(events: list[dict]) -> str | None:
    # Only assistant messages carry a stopReason (message_end and turn_end both repeat it).
    event = _last(events, lambda e: isinstance(e.get("message"), dict) and e["message"].get("stopReason"))
    return event["message"]["stopReason"] if event else None


def _retry_error(events: list[dict]) -> str:
    # A successful retry carries no finalError, so the fallback covers it.
    event = _last(events, lambda e: e.get("type") == "auto_retry_end")
    return (event or {}).get("finalError") or "stopReason=error"


def _last(events: list[dict], match) -> dict | None:
    return next((event for event in reversed(events) if match(event)), None)


def _parse_line(line: str) -> list[dict]:
    if not line.strip():
        return []
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return []  # a torn last line from a killed run carries no stop signal
    return [event] if isinstance(event, dict) else []
