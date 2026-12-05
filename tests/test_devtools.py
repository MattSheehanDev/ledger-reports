from __future__ import annotations

import dataclasses
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ledger_reports.cli import app
from ledger_reports.config import ConfigError, load_config
from ledger_reports.dashboard import render_dashboard
from ledger_reports.details import DEV_TOOLS_PAGE, render_details
from ledger_reports.devtools import InventoryError, load_inventory
from ledger_reports.ledger import load_journal
from ledger_reports.reports import build_report
from ledger_reports.text import render_reports

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
runner = CliRunner()


@pytest.fixture(scope="module")
def dev_config(config):
    return dataclasses.replace(
        config,
        journal=FIXTURES / "dev-tools.ledger",
        dev_tools_inventory=FIXTURES / "dev-tools.toml",
        dev_tools_services=load_inventory(FIXTURES / "dev-tools.toml"),
    )


@pytest.fixture(scope="module")
def dev_journal(dev_config):
    return load_journal(dev_config.journal, dev_config.price_db)


@pytest.fixture(scope="module")
def november(dev_journal, dev_config):
    return build_report(dev_journal, dev_config, 2026, 11)


@pytest.fixture(scope="module")
def december(dev_journal, dev_config):
    return build_report(dev_journal, dev_config, 2026, 12)


def _line(report, name):
    return next(line for line in report.dev_tools.lines if line.name == name)


def test_fixture_and_inventory_are_labeled_fictional():
    for name in ("dev-tools.ledger", "dev-tools.toml"):
        text = (FIXTURES / name).read_text(encoding="utf-8")
        assert "FICTIONAL FIXTURE" in text
        assert not any(len(token) >= 9 and token.isdigit() for token in text.replace("-", " ").split())


def test_the_main_fixture_has_no_dev_tools_report(report):
    assert report.dev_tools is None
    assert "dev-tools.txt" not in render_reports(report)


def test_totals_for_the_month(november):
    data = november.dev_tools
    dev, platform, loose = data.totals
    assert (dev.monthly, dev.month_actual, dev.ytd_actual) == (Decimal("162.00"), Decimal("34.00"), Decimal("229.00"))
    assert (platform.monthly, platform.month_actual, platform.ytd_actual) == (
        Decimal("8.50"), Decimal("5.00"), Decimal("55.00"))
    assert (loose.month_actual, loose.ytd_actual) == (Decimal(0), Decimal(0))
    assert data.itemized.monthly == Decimal("170.50")
    assert data.itemized.month_actual == Decimal("39.00")
    assert data.itemized.ytd_actual == Decimal("284.00")
    # The unrelated StreamCo charge is not a dev or platform cost.
    assert data.ledger_month == Decimal("39.00")
    assert data.unknown == 2 and data.estimated == 1


def test_monthly_charge_uses_the_last_positive_charge_and_nets_refunds(november):
    acme = _line(november, "Acme AI")
    assert acme.monthly == Decimal("12.00")
    assert acme.month_actual == Decimal("10.00")
    assert acme.ytd_actual == Decimal("130.00")
    assert (acme.last_date, acme.last_amount) == (date(2026, 11, 10), Decimal("12.00"))
    assert acme.status == "Active"
    assert acme.paying_account == "Sample card x1234"


def test_yearly_and_prepaid_charges_are_spread_over_their_term(november):
    notes = _line(november, "Pixel Notes")
    assert notes.monthly == Decimal("5.00") and notes.month_actual == 0
    assert notes.ytd_actual == Decimal("60.00")
    domains = _line(november, "Example Domains")
    assert domains.monthly == Decimal("1.00")
    assert domains.status == "Prepaid through 2029-03-20"
    assert domains.last_date == date(2025, 3, 20)
    assert domains.last_amount == Decimal("48.00")
    # The mailbox shares the registrar payee and is told apart by its posting note.
    assert _line(november, "Mail Host").last_amount == Decimal("30.00")
    assert _line(november, "Cloud Edge").paying_account == "n/a"


def test_missing_unknown_free_and_inactive_services_are_all_listed(november):
    mail = _line(november, "Mail Host")
    assert mail.status == "Missing charge" and mail.estimated and mail.monthly == Decimal("2.50")
    assistant = _line(november, "Assistant Pro")
    assert assistant.monthly is None and assistant.status == "Unknown price"
    forge = _line(november, "Code Forge")
    assert forge.monthly == 0 and forge.status == "Unconfirmed ($0 in ledger)"
    assert _line(november, "Cloud Edge").status == "Free"
    retired = _line(november, "Retired Hosting")
    assert retired.monthly == 0 and retired.status.startswith("Inactive")
    assert _line(november, "Fruit Store subscriptions").category == "Not itemized"
    assert len(november.dev_tools.lines) == 13


def test_a_charge_missing_from_the_inventory_is_flagged(november):
    mystery = _line(november, "Mystery Tool")
    assert mystery.status == "Not in inventory"
    assert mystery.category == "Dev tooling" and mystery.monthly is None
    assert mystery.month_actual == Decimal("9.00")
    assert november.dev_tools.unmatched == ["Mystery Tool"]


def test_a_cancelled_service_stops_costing_money_after_it_ends(november, december):
    assert _line(november, "Voice Bot").monthly == Decimal("15.00")
    bot = _line(december, "Voice Bot")
    assert bot.monthly == 0
    assert bot.status == "Cancelled (ended 2026-12-01)"
    assert bot.ytd_actual == Decimal("30.00")
    assert december.dev_tools.itemized.monthly == Decimal("155.50")
    assert december.dev_tools.itemized.month_actual == 0


def test_a_service_is_not_started_before_its_start_date(dev_journal, dev_config):
    from ledger_reports.devtools import Service

    later = dataclasses.replace(dev_config.dev_tools_services[0], started=date(2027, 1, 1))
    config = dataclasses.replace(dev_config, dev_tools_services=(later,))
    line = _line(build_report(dev_journal, config, 2026, 11), "Acme AI")
    assert line.monthly == 0 and line.status == "Not started until 2027-01-01"
    assert isinstance(later, Service)


def test_text_report_lists_every_service_and_the_totals(november):
    text = render_reports(november)["dev-tools.txt"]
    assert text.startswith("Dev tooling and platform costs\nNovember 2026")
    for line in november.dev_tools.lines:
        assert line.name[:25] in text
    assert "Total itemized" in text and "$170.50" in text and "$284.00" in text
    assert "~$2.50" in text and "unknown" in text
    assert "Dev tooling\n" in text and "Platform\n" in text


def test_detail_page_is_mobile_friendly_and_linked_from_the_dashboard(november, dev_journal):
    page = render_details(november, dev_journal)[DEV_TOOLS_PAGE]
    assert 'name="viewport"' in page
    assert 'href="dashboard.html"' in page
    assert "section.table-wrap table { min-width: 36rem; }" in page
    assert "Code Forge" in page and "Free" in page and "Total itemized" in page
    assert "http://" not in page and "https://" not in page
    dashboard = render_dashboard(november)
    assert f"href='{DEV_TOOLS_PAGE}'" in dashboard
    assert "Dev tools and platform" in dashboard


def test_dashboard_has_no_dev_tools_card_without_the_report(report):
    assert DEV_TOOLS_PAGE not in render_dashboard(report)


def test_cli_writes_the_text_report_and_page(tmp_path: Path):
    config = tmp_path / "config.toml"
    config.write_text(
        f'journal = "{FIXTURES / "dev-tools.ledger"}"\n'
        f'price_db = "{FIXTURES / "prices.ledger"}"\n'
        f'output_dir = "{tmp_path / "output"}"\n'
        f'dev_tools_inventory = "{FIXTURES / "dev-tools.toml"}"\n'
        "withdrawal_rate = 0.0385\n",
        encoding="utf-8",
    )
    result = runner.invoke(app, ["run", "2026/11", "--config", str(config)])
    assert result.exit_code == 0, result.output
    folder = tmp_path / "output" / "FY2026" / "November"
    assert "Total itemized" in (folder / "dev-tools.txt").read_text(encoding="utf-8")
    assert "Acme AI" in (folder / DEV_TOOLS_PAGE).read_text(encoding="utf-8")


def _inventory(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "inventory.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_a_known_price_with_no_journal_charge_is_called_out(november, december):
    for report in (november, december):
        studio = _line(report, "Studio Super")
        assert studio.monthly == Decimal("130.00")
        assert studio.month_actual == 0 and studio.last_date is None
        assert studio.status == "Known price, no charge in the books"
        assert not studio.estimated


def test_inventory_rejects_bad_entries(tmp_path: Path):
    bad = {
        "category": '[[service]]\nname = "X"\ncategory = "toys"\n',
        "cadence": '[[service]]\nname = "X"\ncategory = "platform"\ncadence = "daily"\n',
        "prepaid": '[[service]]\nname = "X"\ncategory = "platform"\ncadence = "prepaid"\n',
        "account": '[[service]]\nname = "X"\ncategory = "platform"\npaying_account = "Card 1234567890"\n',
        "regex": '[[service]]\nname = "X"\ncategory = "platform"\nmatch = ["("]\n',
        "twice": '[[service]]\nname = "X"\ncategory = "platform"\n[[service]]\nname = "x"\ncategory = "platform"\n',
    }
    for label, body in bad.items():
        with pytest.raises(InventoryError):
            load_inventory(_inventory(tmp_path, body))
        assert label


def test_config_requires_the_inventory_file_to_exist(tmp_path: Path):
    config = tmp_path / "config.toml"
    config.write_text(
        f'journal = "{FIXTURES / "dev-tools.ledger"}"\n'
        f'price_db = "{FIXTURES / "prices.ledger"}"\n'
        'output_dir = "output"\n'
        'dev_tools_inventory = "missing.toml"\n'
        "withdrawal_rate = 0.0385\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        load_config(config)
