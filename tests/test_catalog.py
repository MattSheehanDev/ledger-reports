from __future__ import annotations

from pathlib import Path

from ledger_reports.catalog import discover_period_dashboards, render_index, write_index
from ledger_reports.dates import period_for


def _touch_dashboard(root: Path, year: int, month: int) -> Path:
    period = period_for(year, month)
    folder = root / f"FY{period.year}" / period.folder
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "dashboard.html").write_text("ok", encoding="utf-8")
    return folder


def test_discover_period_dashboards_skips_incomplete_folders_and_sorts_newest_first(tmp_path: Path):
    _touch_dashboard(tmp_path, 2026, 2)
    _touch_dashboard(tmp_path, 2026, 11)
    _touch_dashboard(tmp_path, 2025, 12)
    # Text reports only — no dashboard, so it stays off the index.
    (tmp_path / "FY2026" / "October").mkdir(parents=True)
    (tmp_path / "FY2026" / "October" / "savings-rate.txt").write_text("x", encoding="utf-8")
    (tmp_path / "not-a-year" / "November").mkdir(parents=True)
    (tmp_path / "not-a-year" / "November" / "dashboard.html").write_text("x", encoding="utf-8")
    found = discover_period_dashboards(tmp_path)
    assert [(year, month) for year, month, _ in found] == [(2026, 11), (2026, 2), (2025, 12)]


def test_write_index_lists_relative_links_newest_first(tmp_path: Path):
    _touch_dashboard(tmp_path, 2026, 11)
    _touch_dashboard(tmp_path, 2026, 2)
    path = write_index(tmp_path)
    html = path.read_text(encoding="utf-8")
    assert path == tmp_path / "index.html"
    nov = html.index("FY2026/November/dashboard.html")
    feb = html.index("FY2026/February/dashboard.html")
    assert nov < feb
    assert "November 2026" in html and "February 2026" in html
    assert "http://" not in html and "https://" not in html


def test_render_index_handles_an_empty_catalog():
    html = render_index([])
    assert "No monthly dashboards yet." in html
