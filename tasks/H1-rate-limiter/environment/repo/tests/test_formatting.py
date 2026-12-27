from shipdesk.formatting import humanize_seconds, render_table


def test_table():
    t = render_table([{"id": 1, "s": "open"}], ["id", "s"])
    assert t.splitlines()[0].split() == ["id", "s"]
    assert "open" in t.splitlines()[2]


def test_humanize():
    assert humanize_seconds(0.25) == "250ms"
    assert humanize_seconds(2) == "2.0s"
    assert humanize_seconds(125) == "2m05s"
