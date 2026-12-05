"""Self-contained HTML dashboard. Plotly is embedded; the file needs no network."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from html import escape

import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots

from ledger_reports.catalog import INDEX_HREF
from ledger_reports.details import DEV_TOOLS_PAGE, PAGES, SUBSCRIPTIONS_PAGE, issue_count
from ledger_reports.money import fmt_money, fmt_pct, money
from ledger_reports.pages import CHART_JS, CSS, SORT_JS, section, table
from ledger_reports.reports import AccountAmount, Report


def render_dashboard(report: Report) -> str:
    figures = [
        _net_worth_series_chart(report),
        _trend_chart(report),
        _spending_chart(report),
        _allocation_chart(report),
        _contribution_chart(report),
        _loan_chart(report),
    ]
    # The loan chart is optional. Keep placeholders aligned with the figures that exist.
    charts = []
    include_js = True
    for figure in figures:
        if figure is None:
            charts.append("")
            continue
        charts.append(_embed(figure, include_plotlyjs=include_js))
        include_js = False
    issues = issue_count(report)
    dev_tools_card = ""
    if report.dev_tools is not None:
        itemized = report.dev_tools.itemized
        dev_tools_card = _kpi(
            "Dev tools and platform",
            fmt_money(itemized.monthly),
            "per month, free services listed",
            href=DEV_TOOLS_PAGE,
        )
    subscriptions_card = ""
    if report.subscription_changes is not None:
        changes = report.subscription_changes
        flagged = sum(1 for event in changes.this_month if event.kind != "NOTE")
        subscriptions_card = _kpi(
            "Subscriptions",
            fmt_money(changes.monthly_total),
            f"per month, {flagged} change{'' if flagged == 1 else 's'} this month",
            href=SUBSCRIPTIONS_PAGE,
        )
    warnings = "".join(f"<li>{escape(item)}</li>" for item in report.warnings)
    warning_block = f"<section class='banner'><h2>Price warnings</h2><ul>{warnings}</ul></section>" if warnings else ""
    savings = report.savings
    drawdown = report.drawdown
    loan_title, loan_note = _loan_card_copy(report)
    loan_card = (
        f"<div class='card'><h2>{escape(loan_title)}</h2>"
        f"<p class='note'>{escape(loan_note)}</p>{charts[5]}</div>"
        if charts[5]
        else "<div></div>"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ledger reports — {escape(report.period.label)}</title>
<style>
{CSS}
</style>
</head>
<body>
<main>
<header>
  <a class="back" href="{escape(INDEX_HREF)}">&larr; All months</a>
  <p class="eyebrow">Ledger reports</p>
  <h1>{escape(report.period.label)}</h1>
  <p class="sub">Through {report.period.now.isoformat()}. Market values use the price database.
  This file is generated locally. It is gitignored and should not be committed or published.</p>
</header>
{warning_block}
<section class="kpis">
  {_kpi("Net worth, market", fmt_money(report.net_worth.market_total), href=PAGES["networth"] + "#market")}
  {_kpi("Net worth, cost", fmt_money(report.net_worth.cost_total), href=PAGES["networth"] + "#market")}
  {_kpi("Unrealized gain", fmt_money(report.net_worth.market_total - report.net_worth.cost_total), href=PAGES["gain"])}
  {_kpi("Savings rate", fmt_pct(savings.rate_month), "this month, pre-tax", href=PAGES["savings"])}
  {_kpi("Spending", fmt_money(savings.living_expenses.month), "living expenses", href=PAGES["spending"])}
  {_kpi("Open items", str(issues), "reconciliation", href=PAGES["open"])}
  {dev_tools_card}
  {subscriptions_card}
</section>
<div class="card"><h2>Net worth at market</h2>{charts[0]}</div>
<div class="card"><h2>Cash flow and savings rate</h2>{charts[1]}</div>
<section class="grid">
  <div class="card"><h2>Trailing 12-month spending</h2>{charts[2]}</div>
  <div class="card"><h2>Allocation</h2>{charts[3]}</div>
  <div class="card"><h2>Contributions vs limits</h2>{charts[4]}</div>
  {loan_card}
</section>
{_savings_table(report)}
{_contributions_table(report)}
{_performance_table(report)}
{_loan_table(report)}
{_subscription_table(report)}
{_tax_table(report)}
{_reconciliation_table(report)}
<p class="note">Drawdown coverage this month is {fmt_pct(drawdown.coverage_month)} of living expenses
at a {fmt_pct(drawdown.withdrawal_rate)} withdrawal rate.
Withdrawal this month would be {fmt_money(drawdown.withdrawal_month)}.</p>
<footer>
  Generated from the journal named in your local config. Dollar market values use the latest price
  on or before {report.period.now.isoformat()}, the same selection as <code>ledger -X $</code>.
</footer>
</main>
<script>{SORT_JS}</script>
<script>{CHART_JS}</script>
</body>
</html>
"""


def _kpi(label: str, value: str, detail: str = "", href: str = "") -> str:
    extra = f"<span>{escape(detail)}</span>" if detail else ""
    inner = f"<span>{escape(label)}</span><strong>{escape(value)}</strong>{extra}"
    if not href:
        return f"<div class='kpi'>{inner}</div>"
    return f"<a class='kpi' href='{escape(href)}' title='Open the detail report'>{inner}<span class='more'>Details &rarr;</span></a>"


def _savings_table(report: Report) -> str:
    savings = report.savings
    columns = (
        ("Revenues before taxes", savings.income_before_tax),
        ("Taxes and deductions", savings.taxes_and_deductions),
        ("Revenues after taxes", savings.income_after_tax),
        ("Expenses", savings.living_expenses),
        ("Revenues after expenses", savings.after_expenses),
    )
    rows = [[label, fmt_money(c.total), fmt_money(c.average), fmt_money(c.month)] for label, c in columns]
    rows.append(["Savings rate, excluding tax", "", fmt_pct(savings.rate_excluding_tax_average),
                 fmt_pct(savings.rate_excluding_tax_month)])
    rows.append(["Savings rate", "", fmt_pct(savings.rate_average), fmt_pct(savings.rate_month)])
    return section("Savings rate", table(["", "Total", "Average", report.period.folder], rows, "lrrr"))


def _contributions_table(report: Report) -> str:
    rows = [
        [line.name, fmt_money(line.amount), fmt_money(line.limit), fmt_money(line.remaining),
         fmt_pct(line.percent_of_limit)]
        for line in report.contributions.lines
    ]
    return section(f"Contributions, {report.contributions.year}",
                   table(["Item", "Amount", "Limit", "Remaining", "Of limit"], rows, "lrrrr"))


def _performance_table(report: Report) -> str:
    rows = [
        [row.commodity, fmt_money(row.cost), fmt_money(row.market), fmt_money(row.gain), fmt_pct(row.allocation),
         "stale" if row.stale else row.price_date.isoformat() if row.price_date else "no price"]
        for row in report.performance.by_commodity
    ]
    return section("Performance by commodity",
                   table(["Symbol", "Cost", "Market", "Gain", "Allocation", "Price"], rows, "lrrrrl"))


def _loan_table(report: Report) -> str:
    if not report.loans:
        return ""
    rows = [
        [loan.name, fmt_money(loan.balance), fmt_money(loan.interest_all), fmt_pct(loan.annual_rate),
         fmt_money(loan.scheduled_payment), loan.payoff_date.isoformat() if loan.payoff_date else "n/a"]
        for loan in report.loans
    ]
    return section("Loans", table(
        ["Loan", "Balance", "Interest paid", "Rate", "Scheduled payment", "Payoff"], rows, "lrrrrl"))


def _subscription_table(report: Report) -> str:
    rows = [
        [row.payee, row.cadence, str(row.count), fmt_money(row.typical), fmt_money(row.annualized)]
        for row in report.subscriptions
    ]
    return section("Recurring charges",
                   table(["Payee", "Cadence", "Count", "Typical", "Annualized"], rows, "llrrr"))


def _tax_table(report: Report) -> str:
    tax = report.tax
    items = (
        ("Wages", tax.wages),
        ("Employer 401(k) match", tax.employer_match),
        ("Employer HSA", tax.employer_hsa),
        ("Dividends", tax.dividends),
        ("Capital gains", tax.capital_gains),
        ("Other income", tax.other_income),
        ("Federal withholding", tax.federal),
        ("State withholding", tax.state),
        ("City withholding", tax.city),
    )
    rows = [[label, fmt_money(amount)] for label, amount in items]
    return section(f"Tax year {report.period.year}", table(["Item", "Year to date"], rows, "lr"))


def _reconciliation_table(report: Report) -> str:
    recon = report.reconciliation
    rows = []
    for kind, items in (("Uncleared", recon.uncleared), ("Pending", recon.pending)):
        for item in items:
            rows.append([kind, item.date.isoformat(), item.payee or "-", item.account, fmt_money(item.amount)])
    for kind, items in (
        ("Adjustment", recon.adjustment),
        ("Unknown", recon.unknown),
        ("Payable", recon.payables),
        ("Receivable", recon.receivables),
    ):
        for item in items:
            rows.append([kind, "", "", item.account, fmt_money(item.amount)])
    return section(
        "Reconciliation",
        table(["Status", "Date", "Payee", "Account", "Amount"], rows, "llllr", sortable=True,
              empty="Nothing open."),
        "Click a header to sort. Counts by account are on the Open items page.",
    )


def _embed(figure: go.Figure, include_plotlyjs: bool) -> str:
    """Wrap a figure in a sized container so Plotly cannot collapse to height 100%."""
    height = int(figure.layout.height)
    snippet = pio.to_html(
        figure,
        include_plotlyjs=include_plotlyjs,
        full_html=False,
        config={"displayModeBar": False, "responsive": True},
        default_width="100%",
        default_height=f"{height}px",
    )
    snippet = snippet.replace(
        'style="height:100%; width:100%;"',
        f'style="height:{height}px; width:100%;"',
        1,
    )
    return f"<div class='chart' style='height:{height}px'>{snippet}</div>"


def _bar_height(count: int, *, row: int = 32, pad: int = 110, minimum: int = 360) -> int:
    """Tall enough for one horizontal bar per category, with room for axes."""
    return max(minimum, row * max(count, 1) + pad)


def _apply(figure: go.Figure, height: int = 400, margin: dict | None = None, *, axes: bool = True) -> go.Figure:
    figure.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Palatino, Georgia, serif", "color": "#1c2430", "size": 13},
        margin=margin or {"l": 72, "r": 48, "t": 32, "b": 64},
        colorway=["#0f6e56", "#9c3b2e", "#1f4e79", "#c4a35a", "#5c4d7a", "#3d6b4f"],
        legend={"orientation": "h", "y": 1.12, "x": 0, "xanchor": "left"},
        height=height,
        autosize=True,
    )
    if axes:
        figure.update_xaxes(automargin=True)
        figure.update_yaxes(automargin=True)
    return figure


def _children(rows: list[AccountAmount], parent: str) -> list[AccountAmount]:
    depth = parent.count(":") + 1
    prefix = parent + ":"
    return [row for row in rows if row.account.startswith(prefix) and row.account.count(":") == depth]


def _net_worth_series_chart(report: Report) -> go.Figure:
    points = report.net_worth_series
    figure = go.Figure(
        go.Scatter(
            x=[point.end.isoformat() for point in points],
            y=[float(money(point.net)) for point in points],
            mode="lines",
            fill="tozeroy",
            line={"color": "#0f6e56", "width": 2},
            name="Net worth",
        )
    )
    figure.update_yaxes(title="Dollars", gridcolor="#e3d9c8")
    return _apply(figure, height=400, margin={"l": 80, "r": 32, "t": 24, "b": 56})


def _trend_chart(report: Report) -> go.Figure:
    figure = make_subplots(specs=[[{"secondary_y": True}]])
    labels = [point.end.strftime("%b %Y") for point in report.trend]
    figure.add_trace(go.Bar(x=labels, y=[float(money(point.income)) for point in report.trend], name="Income", marker_color="#0f6e56"), secondary_y=False)
    figure.add_trace(go.Bar(x=labels, y=[float(money(point.living)) for point in report.trend], name="Spending", marker_color="#9c3b2e"), secondary_y=False)
    figure.add_trace(
        go.Scatter(
            x=labels,
            y=[float(money((point.savings_rate if point.savings_rate is not None else Decimal(0)) * 100)) for point in report.trend],
            name="Savings rate %",
            mode="lines+markers",
            line={"color": "#1f4e79"},
        ),
        secondary_y=True,
    )
    figure.update_xaxes(tickangle=-40, automargin=True)
    figure.update_yaxes(title="Dollars", gridcolor="#e3d9c8", secondary_y=False, automargin=True)
    figure.update_yaxes(title="Savings %", secondary_y=True, showgrid=False, rangemode="tozero", automargin=True)
    _apply(
        figure,
        height=420,
        margin={"l": 72, "r": 64, "t": 56, "b": 96},
        axes=False,
    )
    figure.update_layout(
        barmode="group",
        legend={"orientation": "h", "y": 1.16, "x": 0, "xanchor": "left"},
    )
    return figure


def _spending_chart(report: Report) -> go.Figure:
    rows = list(reversed(report.spending))
    figure = go.Figure(
        go.Bar(
            x=[float(money(row.amount)) for row in rows],
            y=[row.category for row in rows],
            orientation="h",
            marker_color="#1f4e79",
            showlegend=False,
        )
    )
    figure.update_xaxes(title="Dollars", gridcolor="#e3d9c8")
    return _apply(figure, height=_bar_height(len(rows)), margin={"l": 120, "r": 32, "t": 16, "b": 56})


OTHER_SLICE = Decimal("0.02")


def _allocation_slices(report: Report) -> tuple[list[str], list[float]]:
    """Group holdings under 2% of the portfolio into a single Other slice."""
    rows = [row for row in report.performance.by_commodity if row.market]
    total = sum((row.market or Decimal(0) for row in rows), Decimal(0))
    named: list[tuple[str, Decimal]] = []
    other = Decimal(0)
    for row in sorted(rows, key=lambda item: -(item.market or Decimal(0))):
        value = row.market or Decimal(0)
        share = (value / total) if total else Decimal(0)
        if share < OTHER_SLICE:
            other += value
        else:
            named.append((row.commodity, value))
    labels = [name for name, _ in named]
    values = [float(money(value)) for _, value in named]
    if other:
        labels.append("Other")
        values.append(float(money(other)))
    return labels, values


def _allocation_chart(report: Report) -> go.Figure:
    labels, values = _allocation_slices(report)
    total = sum(values) or 1.0
    textpositions = ["inside" if value / total >= 0.05 else "none" for value in values]
    figure = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.45,
            sort=False,
            textposition=textpositions,
            textinfo="percent",
            insidetextorientation="horizontal",
            hovertemplate="%{label}: %{percent}<br>%{value:$,.0f}<extra></extra>",
        )
    )
    return _apply(
        figure,
        height=460,
        margin={"l": 16, "r": 16, "t": 16, "b": 96},
        axes=False,
    ).update_layout(
        showlegend=True,
        legend={"orientation": "h", "y": -0.12, "x": 0.5, "xanchor": "center", "font": {"size": 12}},
    )


def _contribution_chart(report: Report) -> go.Figure:
    lines = [line for line in report.contributions.lines if line.limit]
    figure = go.Figure(
        go.Bar(
            x=[float(line.percent_of_limit * 100) if line.percent_of_limit is not None else 0 for line in lines],
            y=[line.name for line in lines],
            orientation="h",
            marker_color="#0f6e56",
            showlegend=False,
        )
    )
    figure.update_xaxes(title="Percent of limit", gridcolor="#e3d9c8", range=[0, 100], title_standoff=16)
    return _apply(figure, height=_bar_height(len(lines), minimum=360), margin={"l": 160, "r": 32, "t": 16, "b": 72})


def _loan_card_copy(report: Report) -> tuple[str, str]:
    loans = [loan for loan in report.loans if loan.projection or loan.history]
    if not loans:
        return "Loan payoff", ""
    if len(loans) == 1:
        loan = loans[0]
        payoff = _friendly_date(loan.payoff_date)
        note = (
            f"Balance {fmt_money(loan.balance)} at {fmt_pct(loan.annual_rate)}, "
            f"{fmt_money(loan.scheduled_payment)}/mo, projected payoff {payoff}."
        )
        return f"Loan payoff: {loan.name}", note
    return (
        "Loan payoff",
        "One line per loan. Solid is the actual balance; dashed is the projection from this report date.",
    )


def _friendly_date(value: date | None) -> str:
    if value is None:
        return "n/a"
    return f"{value.strftime('%B')} {value.day}, {value.year}"


def _loan_chart(report: Report) -> go.Figure | None:
    loans = [loan for loan in report.loans if loan.projection or loan.history]
    if not loans:
        return None
    colors = ["#9c3b2e", "#1f4e79", "#0f6e56", "#5c4d7a", "#c4a35a"]
    figure = go.Figure()
    for index, loan in enumerate(loans):
        color = colors[index % len(colors)]
        if len(loans) == 1:
            actual_name, projected_name = "Actual", "Projected"
        else:
            actual_name, projected_name = f"{loan.name} (actual)", f"{loan.name} (projected)"
        if loan.history:
            figure.add_trace(
                go.Scatter(
                    x=[point[0].isoformat() for point in loan.history],
                    y=[float(money(point[1])) for point in loan.history],
                    mode="lines",
                    line={"color": color, "width": 2.4},
                    name=actual_name,
                    hovertemplate="%{x}: %{y:$,.2f}<extra>%{fullData.name}</extra>",
                )
            )
        if loan.projection:
            figure.add_trace(
                go.Scatter(
                    x=[point[0].isoformat() for point in loan.projection],
                    y=[float(money(point[1])) for point in loan.projection],
                    mode="lines",
                    line={"color": color, "width": 2.4, "dash": "dash"},
                    name=projected_name,
                    hovertemplate="%{x}: %{y:$,.2f}<extra>%{fullData.name}</extra>",
                )
            )
    starts, ends = [], []
    for loan in loans:
        if loan.history:
            starts.append(loan.history[0][0])
            ends.append(loan.history[-1][0])
        if loan.projection:
            starts.append(loan.projection[0][0])
            ends.append(loan.projection[-1][0])
    if starts:
        first, last = min(starts), max(ends)
        figure.update_xaxes(
            title="Date",
            range=[date(first.year, 1, 1).isoformat(), date(last.year, 12, 31).isoformat()],
            tickformat="%Y",
            dtick="M12",
            tick0=f"{first.year}-01-01",
            automargin=True,
        )
    else:
        figure.update_xaxes(title="Date", automargin=True)
    figure.update_yaxes(title="Balance", gridcolor="#e3d9c8", title_standoff=12)
    return _apply(
        figure,
        height=400,
        margin={"l": 80, "r": 24, "t": 36, "b": 56},
    ).update_layout(
        legend={"orientation": "h", "y": 1.08, "x": 0, "xanchor": "left", "font": {"size": 12}},
    )
