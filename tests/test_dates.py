from datetime import date

import pytest

from ledger_reports.dates import MonthError, month_ends_through, parse_month, period_for, trailing_months


def test_parse_month():
    assert parse_month("2026/11") == (2026, 11)
    assert parse_month("2026/2") == (2026, 2)
    with pytest.raises(MonthError):
        parse_month("November")
    with pytest.raises(MonthError):
        parse_month("2026/13")


def test_february_respects_leap_years():
    assert period_for(2024, 2).now == date(2024, 2, 29)
    assert period_for(2023, 2).now == date(2023, 2, 28)
    assert period_for(1900, 2).now == date(1900, 2, 28)
    assert period_for(2000, 2).now == date(2000, 2, 29)


def test_period_end_is_exclusive():
    period = period_for(2026, 11)
    assert period.begin == date(2026, 11, 1)
    assert period.end == date(2026, 12, 1)
    assert period.now == date(2026, 11, 30)


def test_trailing_and_month_ends():
    months = trailing_months(2026, 11, 12)
    assert len(months) == 12
    assert months[0].begin == date(2025, 12, 1)
    assert months[-1].now == date(2026, 11, 30)
    series = month_ends_through(date(2024, 2, 29), date(2024, 3, 1))
    assert [item.now.isoformat() for item in series] == ["2024-02-29", "2024-03-31"]
