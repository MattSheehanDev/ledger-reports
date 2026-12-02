from __future__ import annotations

from pathlib import Path

import pytest

from ledger_reports.config import load_config
from ledger_reports.ledger import load_journal
from ledger_reports.reports import build_report

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def config():
    return load_config(ROOT / "config.example.toml")


@pytest.fixture(scope="session")
def journal(config):
    return load_journal(config.journal, config.price_db)


@pytest.fixture(scope="session")
def report(journal, config):
    return build_report(journal, config, 2026, 11)
