"""timesheet library: parse, model and format time-tracking entries.

Line format (``DEFAULT_DELIMITER`` separated)::

    2024-03-05 | alice | apollo | 1h30m | #review #docs
"""
from ._constants import DEFAULT_DELIMITER, MAX_MINUTES_PER_ENTRY
from .errors import LibError, ParseError, ValidationError
from .formatting import _pad, format_duration, format_entry, format_report, format_timesheet
from .models import Entry, Summary, Timesheet
from .parsing import (_split_fields, parse_date, parse_duration, parse_entry, parse_tags,
                      parse_timesheet)

__version__ = "1.3.0"
__all__ = [
    "LibError", "ParseError", "ValidationError",
    "Entry", "Timesheet", "Summary",
    "parse_duration", "parse_date", "parse_tags", "parse_entry", "parse_timesheet",
    "format_duration", "format_entry", "format_timesheet", "format_report",
    "DEFAULT_DELIMITER", "MAX_MINUTES_PER_ENTRY",
]
