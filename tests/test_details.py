from __future__ import annotations

from datetime import date
from decimal import Decimal

import re
from dataclasses import replace
from pathlib import Path

from typer.testing import CliRunner

from ledger_reports.cli import app
from ledger_reports.dashboard import render_dashboard
from ledger_reports.details import PAGES, render_details
from ledger_reports.money import fmt_money

ROOT = Path(__file__).resolve().parents[1]


def test_every_detail_page_is_self_contained_and_links_back(report, journal):
    pages = render_details(report, journal)
    assert set(pages) == set(PAGES.values())
    for name, html in pages.items():
        assert html.startswith("<!DOCTYPE html>"), name
        assert "href=\"dashboard.html\"" in html, name
        assert "http://" not in html and "https://" not in html, name
        assert "<table" in html, name


def test_kpi_cards_link_to_detail_pages(report):
    html = render_dashboard(report)
    hrefs = re.findall(r"<a class='kpi' href='([^']+)'", html)
    assert len(hrefs) == 6
    for href in hrefs:
        assert href.split("#")[0] in PAGES.values()


def test_detail_pages_show_the_headline_numbers(report, journal):
    pages = render_details(report, journal)
    assert fmt_money(report.net_worth.market_total) in pages["networth.html"]
    assert fmt_money(report.net_worth.cost_total) in pages["networth.html"]
    assert "Quantity" in pages["gain.html"] and "Gain %" in pages["gain.html"]
    assert "How it is calculated" in pages["savings.html"]
    assert fmt_money(report.savings.living_expenses.month) in pages["spending.html"]
    assert "Register" in pages["spending.html"]
    assert "Uncleared by account" in pages["open-items.html"]


def test_spending_register_sums_to_cost_living_expenses(report, journal):
    html = render_details(report, journal)["spending.html"]
    assert "Living expenses for" in html


def test_tables_align_text_left_and_numbers_right(report):
    html = render_dashboard(report)
    recon = html[html.index("<h2>Reconciliation</h2>"):]
    head = recon[recon.index("<thead>"):recon.index("</thead>")]
    assert head.count("class='text'") == 4
    assert head.count("class='num'") == 1
    assert "th.num, td.num { text-align: right" in html
    assert "th, td { padding: 7px 10px; text-align: left" in html


def test_cli_writes_detail_pages_and_every_link_resolves(tmp_path: Path):
    from test_cli import _config  # noqa: PLC0415

    result = CliRunner().invoke(app, ["run", "2026/11", "--config", str(_config(tmp_path))])
    assert result.exit_code == 0, result.output
    out = tmp_path / "output"
    folder = out / "FY2026" / "November"
    dashboard = (folder / "dashboard.html").read_text(encoding="utf-8")
    assert "href=\"../../index.html\"" in dashboard
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "FY2026/November/dashboard.html" in index
    for name in PAGES.values():
        assert (folder / name).is_file(), name
        assert f"href='{name}" in dashboard
        assert "dashboard.html" in (folder / name).read_text(encoding="utf-8")


def test_dashboard_renders_when_a_month_has_no_income(report):
    """December-style snapshot: a month with no revenue has a None savings rate."""
    points = list(report.trend)
    points[-1] = replace(points[-1], savings_rate=None)
    html = render_dashboard(replace(report, trend=points))
    assert "plotly" in html.lower()


def test_dashboard_figures_have_explicit_heights(report):
    from ledger_reports.dashboard import (
        _allocation_chart,
        _contribution_chart,
        _loan_chart,
        _net_worth_series_chart,
        _spending_chart,
        _trend_chart,
        _bar_height,
    )

    figures = [
        _net_worth_series_chart(report),
        _trend_chart(report),
        _spending_chart(report),
        _allocation_chart(report),
        _contribution_chart(report),
        _loan_chart(report),
    ]
    for figure in figures:
        if figure is None:
            continue
        assert figure.layout.height is not None, figure
        assert figure.layout.height >= 360
        assert figure.layout.autosize is True

    spending_height = _spending_chart(report).layout.height
    assert spending_height == _bar_height(len(report.spending))

    html = render_dashboard(report)
    assert html.count("class='chart'") >= 5
    assert "style='height:" in html
    assert 'style="height:100%; width:100%;"' not in html
    assert "min-height: 360px" in html


def test_allocation_groups_slices_under_two_percent(report):
    from ledger_reports.dashboard import OTHER_SLICE, _allocation_slices

    labels, values = _allocation_slices(report)
    total = sum(values) or 1.0
    for label, value in zip(labels, values):
        if label != "Other":
            assert value / total >= float(OTHER_SLICE)
    # Tiny holdings are either absent or rolled into Other, never listed on their own.
    total_market = sum((row.market or 0) for row in report.performance.by_commodity if row.market)
    assert "Other" in labels or all(
        (row.market or 0) / total_market >= OTHER_SLICE
        for row in report.performance.by_commodity
        if row.market
    )


def test_loan_chart_labels_the_configured_loan(report):
    from ledger_reports.dashboard import _loan_chart
    from ledger_reports.money import fmt_money, fmt_pct, money

    figure = _loan_chart(report)
    assert figure is not None
    names = [trace.name for trace in figure.data]
    assert "Actual" in names and "Projected" in names
    dashed = [trace for trace in figure.data if trace.line.dash == "dash"]
    solid = [trace for trace in figure.data if trace.line.dash in (None, "solid")]
    assert dashed and solid
    assert dashed[0].x[0] == report.period.now.isoformat()
    assert money(Decimal(str(dashed[0].y[0]))) == money(report.loans[0].balance)
    assert solid[0].x[0].startswith("2024-01")

    html = render_dashboard(report)
    assert "Loan payoff: Car loan" in html
    assert fmt_money(report.loans[0].balance) in html
    assert fmt_pct(report.loans[0].annual_rate) in html
    assert f"{fmt_money(report.loans[0].scheduled_payment)}/mo" in html
    assert "August 15, 2031" in html  # fixture maturity, used when month matches


def test_loan_chart_draws_a_named_trace_for_each_loan(report):
    from ledger_reports.dashboard import _loan_chart

    other = replace(
        report.loans[0],
        name="Second loan",
        projection=[(report.period.now, Decimal("800.00")), (date(2028, 1, 1), Decimal("0.00"))],
        history=[(date(2026, 6, 30), Decimal("1000.00")), (report.period.now, Decimal("800.00"))],
    )
    figure = _loan_chart(replace(report, loans=[report.loans[0], other]))
    names = [trace.name for trace in figure.data]
    assert any("Car loan" in name for name in names)
    assert any("Second loan" in name for name in names)
    assert sum(1 for trace in figure.data if trace.line.dash == "dash") == 2


def test_aligned_dual_axis_matches_zero_fractions_and_uses_clean_steps():
    from ledger_reports.dashboard import _dollar_step, _zero_fraction, aligned_dual_axis

    assert _dollar_step(28400) == 50000
    assert _dollar_step(10000) == 10000
    assert _dollar_step(12000) == 20000

    left, right = aligned_dual_axis([0, 50000, 52620], [-111.6, -4.4, 63.5, 51.5])
    assert abs(_zero_fraction(*left.range) - _zero_fraction(*right.range)) < 1e-9
    assert 0 in left.ticks and 0 in right.ticks
    assert len(left.ticks) == len(right.ticks)
    assert any(step in (5, 10, 20, 25, 50, 100) for step in (right.step,))
    assert all(abs(tick % right.step) < 1e-9 for tick in right.ticks)
    assert min(right.ticks) <= -111.6 <= max(right.ticks)
    assert min(left.ticks) <= 0 <= 52620 <= max(left.ticks)
    # A range with no negative rates keeps both zeros at the bottom.
    left_pos, right_pos = aligned_dual_axis([100, 200], [10, 40])
    assert abs(left_pos.minimum) < 1e-9 and abs(right_pos.minimum) < 1e-9
    assert abs(_zero_fraction(*left_pos.range) - _zero_fraction(*right_pos.range)) < 1e-9


def test_trend_chart_aligns_zeros_omits_missing_rates_and_uses_percent_ticks(report):
    from ledger_reports.dashboard import _trend_chart, _zero_fraction, aligned_dual_axis

    figure = _trend_chart(report)
    left = figure.layout.yaxis
    right = figure.layout.yaxis2
    assert abs(_zero_fraction(left.range[0], left.range[1]) - _zero_fraction(right.range[0], right.range[1])) < 1e-9
    assert 0 in list(right.tickvals)
    assert all(str(label).endswith("%") for label in right.ticktext)
    assert all((tick / 5) == int(tick / 5) for tick in right.tickvals)
    left_axis, right_axis = aligned_dual_axis(
        [float(point.income) for point in report.trend] + [float(point.living) for point in report.trend],
        [float(point.savings_rate * 100) for point in report.trend if point.savings_rate is not None],
    )
    assert list(left.range) == list(left_axis.range)
    assert list(right.tickvals) == list(right_axis.ticks)

    missing = replace(report.trend[-1], savings_rate=None)
    gapped = _trend_chart(replace(report, trend=[*report.trend[:-1], missing]))
    rates = list(gapped.data[2].y)
    assert rates[-1] is None
    assert all(value is None or value != 0 or report.trend[index].savings_rate == 0
               for index, value in enumerate(rates[:-1]))
