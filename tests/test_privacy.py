from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ignored(relative: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "-q", relative],
        cwd=ROOT,
        check=False,
    )
    return result.returncode == 0


def test_real_data_and_generated_reports_are_ignored():
    assert _ignored("config.toml")
    assert _ignored("output/dashboard.html")
    assert _ignored("output/index.html")
    assert _ignored("output/FY2026/November/cash-flow.txt")
    assert _ignored("output/FY2026/November/dashboard.html")
    assert _ignored("private/household.ledger")
    assert _ignored("notes/report.html")
    assert _ignored("dev-tools.toml")
    assert _ignored("subscriptions.toml")
    assert not _ignored("tests/fixtures/subscriptions.toml")
    assert not _ignored("tests/fixtures/dev-tools.toml")
    assert not _ignored("tests/fixtures/dev-tools.ledger")
    assert _ignored("export.csv")
    assert _ignored("chart.svg")
    assert _ignored("shot.png")
    assert not _ignored("tests/fixtures/journal.ledger")
    assert not _ignored("tests/fixtures/prices.ledger")
    assert not _ignored("config.example.toml")


def test_fixture_is_labeled_fictional():
    journal = (ROOT / "tests/fixtures/journal.ledger").read_text(encoding="utf-8")
    prices = (ROOT / "tests/fixtures/prices.ledger").read_text(encoding="utf-8")
    assert "FICTIONAL FIXTURE" in journal
    assert "FICTIONAL FIXTURE" in prices
    for line in journal.splitlines():
        stripped = line.strip()
        if stripped.startswith(";"):
            continue
        assert not stripped.lower().startswith("include")
        assert "price-db" not in stripped
    for text in (journal, prices):
        assert not any(len(token) >= 9 and token.isdigit() for token in text.replace("-", " ").split())
