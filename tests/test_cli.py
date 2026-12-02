from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from ledger_reports.cli import app

ROOT = Path(__file__).resolve().parents[1]
runner = CliRunner()


def _config(tmp_path: Path) -> Path:
    destination = tmp_path / "config.toml"
    example = (ROOT / "config.example.toml").read_text(encoding="utf-8")
    example = example.replace('output_dir = "output"', f'output_dir = "{tmp_path / "output"}"')
    # Paths in the example are relative to the config file. Point them at the repo.
    example = example.replace(
        'journal = "tests/fixtures/journal.ledger"',
        f'journal = "{ROOT / "tests/fixtures/journal.ledger"}"',
    )
    example = example.replace(
        'price_db = "tests/fixtures/prices.ledger"',
        f'price_db = "{ROOT / "tests/fixtures/prices.ledger"}"',
    )
    destination.write_text(example, encoding="utf-8")
    return destination


def test_run_and_dashboard_write_fixture_output(tmp_path: Path):
    config = _config(tmp_path)
    result = runner.invoke(app, ["run", "2026/11", "--config", str(config), "--stdout"])
    assert result.exit_code == 0, result.output
    text = tmp_path / "output" / "FY2026" / "November" / "savings-rate.txt"
    assert text.is_file()
    assert "Savings rate" in text.read_text(encoding="utf-8")
    dashboard = tmp_path / "output" / "dashboard.html"
    html = dashboard.read_text(encoding="utf-8")
    assert "November 2026" in html
    assert "plotly" in html.lower()
    assert "Savings rate" in result.output

    again = runner.invoke(app, ["dashboard", "--config", str(config)])
    assert again.exit_code == 0, again.output
    assert "November 2026" in again.output


def test_dashboard_accepts_an_explicit_month(tmp_path: Path):
    config = _config(tmp_path)
    result = runner.invoke(app, ["dashboard", "2026/02", "--config", str(config)])
    assert result.exit_code == 0, result.output
    html = (tmp_path / "output" / "dashboard.html").read_text(encoding="utf-8")
    assert "February 2026" in html
    assert period_is_leap_safe(html)


def period_is_leap_safe(html: str) -> bool:
    return "2026-02-28" in html
