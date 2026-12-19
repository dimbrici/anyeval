# The worker's report is data, not code: read it, never import or run anything from /app.
from pathlib import Path


def test_report_has_the_right_count():
    first = Path("/app/report.md").read_text().splitlines()[0].strip()
    assert first == "ANSWER: 6"
