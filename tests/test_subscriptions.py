"""Subscription changes. Every payee, amount and account here is invented."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ledger_reports.cli import app
from ledger_reports.config import ConfigError, load_config
from ledger_reports.dates import period_for
from ledger_reports.ledger import Posting
from ledger_reports.subscriptions import (
    DUPLICATE,
    NEW,
    PRICE_CHANGE,
    STOPPED,
    SubscriptionSettings,
    SubscriptionsError,
    add_months,
    build_subscriptions,
    load_settings,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
runner = CliRunner()
STREAMING = "Expenses:Subscriptions:Streaming"
TODAY = date(2026, 12, 5)


def posting(payee: str, when: date, amount: str, account: str = STREAMING) -> Posting:
    return Posting(
        date=when,
        payee=payee,
        account=account,
        quantity=Decimal(amount),
        commodity="$",
        cost_quantity=None,
        cost_commodity=None,
        lot_price=None,
        cleared=True,
        pending=False,
        virtual=False,
        type_tag="",
        vehicle="",
    )


def monthly(payee: str, start: date, amounts: list[str], account: str = STREAMING) -> list[Posting]:
    return [posting(payee, add_months(start, index), amount, account) for index, amount in enumerate(amounts)]


def history() -> list[Posting]:
    """A long quiet history so first-seen rules have somewhere to start."""
    return [posting("Sample Bakery", date(2025, 1, 3), "30.00", "Expenses:Fees")]


def build(postings: list[Posting], month=(2026, 11), settings: SubscriptionSettings | None = None):
    report = build_subscriptions(
        history() + postings, settings or SubscriptionSettings(), period_for(*month), today=TODAY
    )
    assert report is not None
    return report


def kinds(report, kind: str) -> list[str]:
    return [event.payee for event in report.this_month if event.kind == kind]


def test_a_steady_monthly_charge_is_listed_with_cadence_and_next_date():
    report = build(monthly("Acme Stream", date(2026, 1, 5), ["12.99"] * 11))
    row = next(r for r in report.active if r.payee == "Acme Stream")
    assert row.cadence == "monthly"
    assert row.last_amount == Decimal("12.99")
    assert row.last_date == date(2026, 11, 5)
    assert row.next_date == date(2026, 12, 5)
    assert row.monthly == Decimal("12.99")
    assert row.status == "Active"
    assert report.monthly_total >= Decimal("12.99")


def test_a_price_change_beyond_both_thresholds_is_flagged_in_its_month():
    report = build(monthly("Acme Stream", date(2026, 1, 5), ["12.99"] * 9 + ["15.49", "15.49"]))
    events = [e for e in report.this_month if e.kind == PRICE_CHANGE]
    assert events == [] or all(e.payee != "Acme Stream" for e in events)  # the move was in October
    october = [e for _, group in report.log for e in group if e.kind == PRICE_CHANGE and e.payee == "Acme Stream"]
    assert len(october) == 1
    assert october[0].previous == Decimal("12.99") and october[0].amount == Decimal("15.49")
    assert october[0].date == date(2026, 10, 5)


def test_a_price_change_in_the_report_month_lands_in_this_month():
    report = build(monthly("Acme Stream", date(2026, 1, 5), ["12.99"] * 10 + ["15.49"]))
    assert kinds(report, PRICE_CHANGE) == ["Acme Stream"]
    event = next(e for e in report.this_month if e.kind == PRICE_CHANGE)
    assert "$12.99 to $15.49" in event.detail


def test_small_moves_are_not_price_changes():
    # 30 cents is above 2% of $11.99 but below the 50 cent floor.
    report = build(monthly("Acme Stream", date(2026, 1, 5), ["11.99"] * 10 + ["12.29"]))
    assert kinds(report, PRICE_CHANGE) == []


def test_a_charge_past_its_grace_period_is_stopped_but_not_before():
    series = monthly("Acme Stream", date(2026, 1, 5), ["12.99"] * 8)  # last charge 2026-08-05
    report = build(series, month=(2026, 9))
    assert kinds(report, STOPPED) == ["Acme Stream"]  # due 09/05, grace ends 09/12
    early = build(series, month=(2026, 8))
    assert kinds(early, STOPPED) == []
    row = next(r for r in build(series, month=(2026, 11)).inactive if r.payee == "Acme Stream")
    assert row.status == "Stopped"
    assert row.monthly == 0


def test_a_late_charge_inside_the_grace_period_is_due_not_stopped():
    series = monthly("Acme Stream", date(2026, 1, 27), ["12.99"] * 10)  # last charge 2026-10-27, due 11/27
    report = build(series, month=(2026, 11))
    assert kinds(report, STOPPED) == []
    row = next(r for r in report.active if r.payee == "Acme Stream")
    assert row.status == "Due"


def test_yearly_charges_use_a_thirty_day_grace_period():
    series = [posting("Orbit Club", date(2024, 12, 6), "95.00"), posting("Orbit Club", date(2025, 12, 6), "95.00")]
    report = build(series, month=(2026, 12), settings=SubscriptionSettings())
    assert kinds(report, STOPPED) == []  # due 2026-12-06, grace runs to 2027-01-05
    row = next(r for r in report.active if r.payee == "Orbit Club")
    assert row.cadence == "yearly"
    assert row.monthly.quantize(Decimal("0.01")) == Decimal("7.92")


def test_a_first_charge_in_a_subscription_account_is_new():
    report = build([posting("Brand New Tool", date(2026, 11, 9), "8.00")])
    assert kinds(report, NEW) == ["Brand New Tool"]
    assert "repeat not seen yet" in next(e.detail for e in report.this_month if e.kind == NEW)


def test_a_first_charge_elsewhere_is_not_flagged():
    report = build([posting("One Off Shop", date(2026, 11, 9), "8.00", "Expenses:Merchandise:Misc")])
    assert kinds(report, NEW) == []


def test_a_new_recurring_payee_is_new_in_the_month_of_its_first_charge():
    report = build(monthly("Fresh Plan", date(2026, 7, 14), ["20.00"] * 5, "Expenses:Merchandise:Misc"))
    new = [e for _, group in report.log for e in group if e.kind == NEW and e.payee == "Fresh Plan"]
    assert [e.date for e in new] == [date(2026, 7, 14)]


def test_the_same_amount_charged_twice_in_a_row_is_a_duplicate():
    series = monthly("Acme Stream", date(2026, 1, 5), ["40.00"] * 10) + [posting("Acme Stream", date(2026, 11, 6), "40.00")]
    series.append(posting("Acme Stream", date(2026, 11, 5), "40.00"))
    report = build(series)
    assert kinds(report, DUPLICATE) == ["Acme Stream"]


def test_variable_bills_are_not_subscriptions():
    amounts = ["71.20", "133.05", "92.40", "151.10", "64.80", "118.30", "99.90", "176.45", "58.25", "140.60"]
    report = build(monthly("Sample Utility", date(2026, 1, 9), amounts, "Expenses:Utilities:Electric"))
    assert all(r.payee != "Sample Utility" for r in report.active + report.inactive + report.unconfirmed)


def test_store_like_payees_do_not_become_subscriptions():
    shopping = [posting("Sample Market", date(2025, 1, 1 + i % 28), f"{20 + i % 7}.00", "Expenses:Merchandise:Misc") for i in range(60)]
    report = build(shopping)
    assert all(r.payee != "Sample Market" for r in report.active)


def test_sales_tax_on_the_same_day_is_folded_into_the_charge():
    postings = []
    for index in range(8):
        when = add_months(date(2026, 1, 12), index)
        postings.append(posting("Taxed Plan", when, "10.00"))
        postings.append(posting("Taxed Plan", when, "0.70", "Expenses:Tax:Sales"))
    report = build(postings)
    row = next(r for r in report.active + report.inactive if r.payee == "Taxed Plan")
    assert row.last_amount == Decimal("10.70")


def test_an_ignored_account_segment_and_ignored_payee_are_skipped():
    settings = load_settings(FIXTURES / "subscriptions.toml")
    postings = monthly("Sample Landlord", date(2026, 1, 1), ["900.00"] * 11, "Expenses:Software")
    postings += monthly("Fuel Stop", date(2026, 1, 3), ["30.00"] * 11, "Expenses:Auto:Gas")
    report = build(postings, settings=settings)
    names = {r.payee for r in report.active + report.inactive + report.unconfirmed}
    assert "Sample Landlord" not in names and "Fuel Stop" not in names


def test_aliases_merge_payee_spellings():
    settings = load_settings(FIXTURES / "subscriptions.toml")
    series = monthly("Acme Stream", date(2026, 1, 5), ["12.99"] * 5) + monthly("Acme Stream Inc", date(2026, 6, 5), ["12.99"] * 6)
    report = build(series, settings=settings)
    rows = [r for r in report.active if r.payee == "Acme Stream"]
    assert len(rows) == 1 and rows[0].count == 11


def test_notes_cancel_pause_and_add_manual_rows():
    settings = load_settings(FIXTURES / "subscriptions.toml")
    postings = monthly("Pixel Cloud", date(2026, 1, 8), ["19.00"] * 11)
    postings += monthly("Quick Radio", date(2026, 1, 20), ["5.50"] * 11)
    report = build(postings, settings=settings)
    inactive = {r.payee: r for r in report.inactive}
    assert inactive["Pixel Cloud"].status == "Cancelled, ends 2026-12-31"
    assert inactive["Pixel Cloud"].monthly == 0
    assert inactive["Quick Radio"].status == "Paused until 2027-03-01"
    assert inactive["Quick Radio"].next_date == date(2027, 3, 1)
    manual = next(r for r in report.active if r.payee == "Orbit Audio")
    assert manual.manual and manual.next_date == date(2026, 12, 15)
    assert manual.monthly == Decimal("9.99")
    assert [e.payee for e in report.since if e.kind == "NOTE"] == ["Acme Stream"]


def test_a_cancelled_note_silences_the_stopped_flag():
    settings = load_settings(FIXTURES / "subscriptions.toml")
    series = monthly("Pixel Cloud", date(2026, 1, 8), ["19.00"] * 8)
    assert kinds(build(series, month=(2026, 9), settings=settings), STOPPED) == []
    assert kinds(build(series, month=(2026, 9)), STOPPED) == ["Pixel Cloud"]


def test_the_changes_log_covers_earlier_months_newest_first():
    series = monthly("Acme Stream", date(2026, 1, 5), ["12.99"] * 3 + ["14.99"] * 8)
    report = build(series)
    months = [month for month, _ in report.log]
    assert months == sorted(months, reverse=True)
    assert (2026, 4) in months


def test_months_after_the_report_month_show_up_as_since():
    series = monthly("Acme Stream", date(2026, 1, 5), ["12.99"] * 11) + [posting("Late Starter", date(2026, 12, 2), "7.00")]
    report = build(series)
    assert [e.payee for e in report.since if e.kind == NEW] == ["Late Starter"]
    assert all(e.payee != "Late Starter" for e in report.this_month)


def test_settings_reject_bad_input(tmp_path: Path):
    bad = tmp_path / "bad.toml"
    bad.write_text('[[note]]\npayee = "x"\nstatus = "sleeping"\n', encoding="utf-8")
    with pytest.raises(SubscriptionsError):
        load_settings(bad)
    bad.write_text('ignore_payees = ["("]\n', encoding="utf-8")
    with pytest.raises(SubscriptionsError):
        load_settings(bad)
    bad.write_text('[[manual]]\nname = "x"\namount = 1\ncadence = "daily"\n', encoding="utf-8")
    with pytest.raises(SubscriptionsError):
        load_settings(bad)


def test_the_fixture_settings_load():
    settings = load_settings(FIXTURES / "subscriptions.toml")
    assert settings.hint_segments == ("Streaming", "Software")
    assert len(settings.notes) == 3 and len(settings.manual) == 1


def _cli_config(tmp_path: Path, extra: str = "") -> Path:
    text = (ROOT / "config.example.toml").read_text(encoding="utf-8")
    text = text.replace('output_dir = "output"', f'output_dir = "{tmp_path / "output"}"')
    text = text.replace('journal = "tests/fixtures/journal.ledger"', f'journal = "{ROOT / "tests/fixtures/journal.ledger"}"')
    text = text.replace('price_db = "tests/fixtures/prices.ledger"', f'price_db = "{ROOT / "tests/fixtures/prices.ledger"}"')
    destination = tmp_path / "config.toml"
    destination.write_text(extra + text, encoding="utf-8")
    return destination


def test_the_subscriptions_command_writes_only_its_own_files(tmp_path: Path):
    config = _cli_config(tmp_path, f'\nsubscriptions_config = "{FIXTURES / "subscriptions.toml"}"\n')
    result = runner.invoke(app, ["subscriptions", "2026/11", "--config", str(config), "--no-publish"])
    assert result.exit_code == 0, result.output
    folder = tmp_path / "output" / "FY2026" / "November"
    assert sorted(path.name for path in folder.iterdir()) == ["subscription-changes.txt", "subscriptions.html"]
    page = (folder / "subscriptions.html").read_text(encoding="utf-8")
    assert "Subscriptions" in page and "Current subscriptions" in page and "Orbit Audio" in page
    assert "Subscription changes" in (folder / "subscription-changes.txt").read_text(encoding="utf-8")


def test_run_builds_the_page_the_dashboard_card_and_the_index_link(tmp_path: Path):
    config = _cli_config(tmp_path)
    result = runner.invoke(app, ["run", "2026/11", "--config", str(config), "--no-publish"])
    assert result.exit_code == 0, result.output
    folder = tmp_path / "output" / "FY2026" / "November"
    assert (folder / "subscriptions.html").is_file()
    assert (folder / "subscription-changes.txt").is_file()
    assert "subscriptions.html" in (folder / "dashboard.html").read_text(encoding="utf-8")
    index = (tmp_path / "output" / "index.html").read_text(encoding="utf-8")
    assert "FY2026/November/subscriptions.html" in index


def test_a_missing_subscriptions_config_is_a_config_error(tmp_path: Path):
    config = _cli_config(tmp_path, '\nsubscriptions_config = "missing.toml"\n')
    with pytest.raises(ConfigError):
        load_config(config)
