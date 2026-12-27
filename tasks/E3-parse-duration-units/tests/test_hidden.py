import pytest
from durations import parse_duration


def test_uppercase_units():
    assert parse_duration("90S") == 90
    assert parse_duration("2H") == 7200


def test_mixed_case():
    assert parse_duration("1h30M") == 5400
    assert parse_duration("1H30m15S") == 5415


def test_any_unit_order():
    assert parse_duration("30m1h") == 5400
    assert parse_duration("15s2h") == 7215
    assert parse_duration("45S1M") == 105


def test_zero_seconds():
    assert parse_duration("0s") == 0


def test_invalid_inputs_raise():
    for bad in ["", "h", "10", "1.5h", "1 h", "1x", "1d"]:
        with pytest.raises(ValueError):
            parse_duration(bad)


def test_repeated_unit_raises():
    with pytest.raises(ValueError):
        parse_duration("1h1h")
