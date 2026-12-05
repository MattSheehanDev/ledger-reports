"""Command line: ``reports run 2026/11``, ``reports dashboard`` and ``reports subscriptions``."""

from __future__ import annotations

from pathlib import Path

import typer

from ledger_reports import __version__
from ledger_reports.catalog import period_folder, write_index
from ledger_reports.config import ConfigError, find_config, load_config
from ledger_reports.dashboard import render_dashboard
from ledger_reports.details import render_details, render_subscription_pages
from ledger_reports.dates import MonthError, parse_month
from ledger_reports.ledger import LedgerError, load_journal
from ledger_reports.publish import PublishError, publish
from ledger_reports.reports import build_report
from ledger_reports.text import render_reports, render_subscription_text

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Reports for a ledger-cli 3.x journal.")


def _prepare(config_path: Path | None, month: str | None):
    try:
        path = find_config(config_path)
        config = load_config(path)
    except ConfigError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc
    try:
        journal = load_journal(config.journal, config.price_db)
    except LedgerError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    if month is None:
        if not journal.postings:
            typer.secho("The journal has no postings.", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=2)
        latest = max(posting.date for posting in journal.postings)
        year, month_number = latest.year, latest.month
    else:
        try:
            year, month_number = parse_month(month)
        except MonthError as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            raise typer.Exit(code=2) from exc
    report = build_report(journal, config, year, month_number)
    return config, report, journal


def _period_dir(config, report) -> Path:
    folder = period_folder(config.output_dir, report.period)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _write_text(config, report) -> Path:
    folder = _period_dir(config, report)
    for name, body in render_reports(report).items():
        (folder / name).write_text(body, encoding="utf-8")
    return folder


def _write_dashboard(config, report, journal) -> Path:
    folder = _period_dir(config, report)
    destination = folder / "dashboard.html"
    destination.write_text(render_dashboard(report), encoding="utf-8")
    for name, page in render_details(report, journal).items():
        (folder / name).write_text(page, encoding="utf-8")
    return destination


def _publish(config, report, enabled: bool) -> None:
    if not enabled or config.publish_repo is None:
        return
    try:
        result = publish(config.publish_repo, report.period.label)
    except PublishError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(result.message)


@app.callback()
def main() -> None:
    """Monthly ledger reports. Configuration lives in config.toml."""


@app.command()
def run(
    month: str = typer.Argument(..., help="Report month, as YYYY/mm."),
    config: Path | None = typer.Option(None, "--config", "-c", help="TOML config. Defaults to ./config.toml."),
    stdout: bool = typer.Option(False, "--stdout", help="Also print the text reports."),
    dashboard: bool = typer.Option(True, "--dashboard/--no-dashboard", help="Also write the HTML dashboard."),
    publish_site: bool = typer.Option(True, "--publish/--no-publish", help="Commit and push publish_repo when it is configured."),
) -> None:
    """Write text reports for one month, and the dashboard unless disabled."""
    loaded, report, journal = _prepare(config, month)
    folder = _write_text(loaded, report)
    typer.echo(f"Wrote text reports to {folder}")
    if dashboard:
        html = _write_dashboard(loaded, report, journal)
        typer.echo(f"Wrote {html}")
    index = write_index(loaded.output_dir)
    typer.echo(f"Wrote {index}")
    if stdout:
        for name, body in render_reports(report).items():
            typer.echo(f"\n# {name}\n")
            typer.echo(body, nl=False)
    _publish(loaded, report, publish_site)


@app.command()
def dashboard(
    month: str | None = typer.Argument(None, help="Report month, as YYYY/mm. Defaults to the latest posting."),
    config: Path | None = typer.Option(None, "--config", "-c", help="TOML config. Defaults to ./config.toml."),
    publish_site: bool = typer.Option(True, "--publish/--no-publish", help="Commit and push publish_repo when it is configured."),
) -> None:
    """Write the self-contained HTML dashboard."""
    loaded, report, journal = _prepare(config, month)
    html = _write_dashboard(loaded, report, journal)
    typer.echo(f"Wrote {html} for {report.period.label}")
    index = write_index(loaded.output_dir)
    typer.echo(f"Wrote {index}")
    _publish(loaded, report, publish_site)


@app.command()
def subscriptions(
    month: str | None = typer.Argument(None, help="Report month, as YYYY/mm. Defaults to the latest posting."),
    config: Path | None = typer.Option(None, "--config", "-c", help="TOML config. Defaults to ./config.toml."),
    stdout: bool = typer.Option(False, "--stdout", help="Also print the text report."),
    publish_site: bool = typer.Option(True, "--publish/--no-publish", help="Commit and push publish_repo when it is configured."),
) -> None:
    """Write only the subscription changes report (text and HTML page) for one month."""
    loaded, report, _journal = _prepare(config, month)
    if report.subscription_changes is None:
        typer.secho("The journal has no postings to build a subscriptions report from.", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    folder = _period_dir(loaded, report)
    texts = render_subscription_text(report)
    for name, body in texts.items():
        (folder / name).write_text(body, encoding="utf-8")
    for name, page in render_subscription_pages(report).items():
        (folder / name).write_text(page, encoding="utf-8")
        typer.echo(f"Wrote {folder / name}")
    index = write_index(loaded.output_dir)
    typer.echo(f"Wrote {index}")
    if stdout:
        for name, body in texts.items():
            typer.echo(f"\n# {name}\n")
            typer.echo(body, nl=False)
    _publish(loaded, report, publish_site)


@app.command()
def version() -> None:
    """Print the package version."""
    typer.echo(__version__)


if __name__ == "__main__":
    app()
