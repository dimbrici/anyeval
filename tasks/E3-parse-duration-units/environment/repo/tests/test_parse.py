import pytest
from durations import parse_duration


def test_hours_only():
    assert parse_duration("1h") == 3600


def test_minutes_and_seconds():
    assert parse_duration("2m30s") == 150


def test_invalid_unit_raises():
    with pytest.raises(ValueError):
        parse_duration("1x")
