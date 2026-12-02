"""An index of generated monthly dashboards.

Each month's HTML lives beside its text reports under FY<year>/<Month>/.
``output/index.html`` lists those months, newest first, and is rewritten by
scanning the folders that already have a dashboard.
"""

from __future__ import annotations

import calendar
from html import escape
from pathlib import Path

from ledger_reports.dates import Period
from ledger_reports.pages import CSS

# From FY<year>/<Month>/dashboard.html up to the output directory.
INDEX_HREF = "../../index.html"

_MONTH_NUMBER = {name: index for index, name in enumerate(calendar.month_name) if name}


def period_folder(output_dir: Path, period: Period) -> Path:
    return output_dir / f"FY{period.year}" / period.folder


def discover_period_dashboards(output_dir: Path) -> list[tuple[int, int, Path]]:
    """Return ``(year, month, folder)`` for each period that has a dashboard, newest first."""
    found: list[tuple[int, int, Path]] = []
    if not output_dir.is_dir():
        return found
    for fy_dir in output_dir.iterdir():
        if not fy_dir.is_dir() or not fy_dir.name.startswith("FY"):
            continue
        try:
            year = int(fy_dir.name[2:])
        except ValueError:
            continue
        for month_dir in fy_dir.iterdir():
            month = _MONTH_NUMBER.get(month_dir.name)
            if month is None or not (month_dir / "dashboard.html").is_file():
                continue
            found.append((year, month, month_dir))
    found.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return found


def render_index(entries: list[tuple[str, str]]) -> str:
    """Render the month list. Each entry is ``(label, href)``."""
    if entries:
        items = "".join(
            f'<li><a href="{escape(href, quote=True)}">{escape(label)}</a></li>'
            for label, href in entries
        )
        body = f'<ul class="months">{items}</ul>'
    else:
        body = '<p class="note">No monthly dashboards yet.</p>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ledger reports</title>
<style>
{CSS}
</style>
</head>
<body>
<main>
<header>
  <p class="eyebrow">Ledger reports</p>
  <h1>Monthly reports</h1>
  <p class="sub">Each month lives in its own folder. These files are generated locally
  and should not be committed or published.</p>
</header>
{body}
<footer>Generated locally. This file is gitignored and should not be committed or published.</footer>
</main>
</body>
</html>
"""


def write_index(output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    entries: list[tuple[str, str]] = []
    for year, month, folder in discover_period_dashboards(output_dir):
        href = (folder / "dashboard.html").resolve().relative_to(output_dir.resolve()).as_posix()
        entries.append((f"{calendar.month_name[month]} {year}", href))
    destination = output_dir / "index.html"
    destination.write_text(render_index(entries), encoding="utf-8")
    return destination
