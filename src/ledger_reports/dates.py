"""Month parsing. February follows the real calendar, including leap years."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

_MONTH = re.compile(r"^(\d{4})/(\d{1,2})$")


class MonthError(ValueError):
    pass


@dataclass(frozen=True)
class Period:
    year: int
    month: int
    begin: date
    end: date
    now: date

    @property
    def label(self) -> str:
        return f"{calendar.month_name[self.month]} {self.year}"

    @property
    def folder(self) -> str:
        return calendar.month_name[self.month]


def parse_month(text: str) -> tuple[int, int]:
    match = _MONTH.fullmatch(text.strip())
    if not match:
        raise MonthError(f"Month must look like 2026/11, not {text!r}.")
    year = int(match.group(1))
    month = int(match.group(2))
    if not 1 <= month <= 12:
        raise MonthError(f"Month must be between 1 and 12, not {month}.")
    return year, month


def period_for(year: int, month: int) -> Period:
    last_day = calendar.monthrange(year, month)[1]
    begin = date(year, month, 1)
    now = date(year, month, last_day)
    if month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)
    return Period(year=year, month=month, begin=begin, end=end, now=now)


def trailing_months(year: int, month: int, count: int = 12) -> list[Period]:
    """The ``count`` months ending at ``year``/``month``, oldest first."""
    cursor = (year, month)
    found: list[tuple[int, int]] = []
    for _ in range(count):
        found.append(cursor)
        y, m = cursor
        m -= 1
        if m == 0:
            y -= 1
            m = 12
        cursor = (y, m)
    found.reverse()
    return [period_for(y, m) for y, m in found]


def month_ends_through(first: date, last: date) -> list[Period]:
    """Month-end periods from ``first``'s month through ``last``'s month."""
    periods: list[Period] = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        periods.append(period_for(year, month))
        month += 1
        if month == 13:
            month = 1
            year += 1
    return periods
