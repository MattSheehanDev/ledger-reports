"""Self-contained HTML dashboard. Plotly is embedded; the file needs no network."""

from __future__ import annotations

from html import escape

import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots

from ledger_reports.money import fmt_money, fmt_pct, money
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
    rendered = [
        pio.to_html(
            figure,
            include_plotlyjs=(index == 0),
            full_html=False,
            config={"displayModeBar": False, "responsive": True},
        )
        for index, figure in enumerate(figures)
        if figure is not None
    ]
    # The loan chart is optional. Keep placeholders aligned with the figures that exist.
    charts = []
    cursor = 0
    for figure in figures:
        if figure is None:
            charts.append("")
        else:
            charts.append(rendered[cursor])
            cursor += 1
    recon = report.reconciliation
    issue_count = (
        len(recon.uncleared)
        + len(recon.pending)
        + len(recon.adjustment)
        + len(recon.unknown)
        + len(recon.payables)
        + len(recon.receivables)
        + len(report.warnings)
    )
    warnings = "".join(f"<li>{escape(item)}</li>" for item in report.warnings)
    warning_block = f"<section class='banner'><h2>Price warnings</h2><ul>{warnings}</ul></section>" if warnings else ""
    savings = report.savings
    drawdown = report.drawdown
    loan_card = f"<div class='card'><h2>Loan payoff</h2>{charts[5]}</div>" if charts[5] else "<div></div>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ledger reports — {escape(report.period.label)}</title>
<style>
:root {{
  --ink: #1c2430;
  --muted: #5c6570;
  --paper: #f3efe6;
  --card: #fffdf8;
  --line: #e3d9c8;
  --green: #0f6e56;
  --clay: #9c3b2e;
  --navy: #1f4e79;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: Palatino, "Iowan Old Style", Georgia, serif;
  line-height: 1.45;
}}
main {{ max-width: 1100px; margin: 0 auto; padding: 32px 20px 64px; }}
header {{ border-bottom: 3px solid var(--green); padding-bottom: 16px; margin-bottom: 24px; }}
.eyebrow {{
  margin: 0;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  font-size: 12px;
  color: var(--green);
  font-family: "Segoe UI", sans-serif;
}}
h1 {{ margin: 4px 0 8px; font-weight: 600; font-size: 40px; }}
.sub {{ margin: 0; color: var(--muted); max-width: 70ch; }}
.kpis {{
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 12px;
  margin: 24px 0;
}}
.kpi {{
  background: var(--card);
  border: 1px solid var(--line);
  border-top: 3px solid var(--green);
  padding: 12px 14px;
}}
.kpi span {{ display: block; color: var(--muted); font-size: 13px; font-family: "Segoe UI", sans-serif; }}
.kpi strong {{
  display: block;
  margin-top: 4px;
  font-size: 22px;
  font-variant-numeric: tabular-nums;
  font-family: "Segoe UI", sans-serif;
}}
.grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
.card, .banner, table {{ background: var(--card); border: 1px solid var(--line); }}
.card {{ padding: 8px 8px 0; margin-top: 16px; }}
.card h2, section h2 {{ font-size: 18px; margin: 8px 12px; }}
.banner {{ margin: 16px 0; padding: 8px 16px 12px; border-left: 4px solid var(--clay); }}
.banner ul {{ margin: 0; padding-left: 18px; }}
section.table-wrap {{ margin-top: 22px; }}
table {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }}
th, td {{ padding: 7px 10px; text-align: right; border-bottom: 1px solid var(--line); font-size: 14px; }}
th:first-child, td:first-child {{ text-align: left; }}
th {{ font-family: "Segoe UI", sans-serif; font-weight: 600; color: var(--muted); }}
.note {{ color: var(--muted); font-size: 13px; margin: 4px 12px 12px; }}
footer {{ margin-top: 28px; color: var(--muted); font-size: 13px; }}
@media (max-width: 900px) {{
  .grid, .kpis {{ grid-template-columns: 1fr 1fr; }}
  h1 {{ font-size: 32px; }}
}}
@media (max-width: 640px) {{
  .kpis {{ grid-template-columns: 1fr; }}
}}
</style>
</head>
<body>
<main>
<header>
  <p class="eyebrow">Ledger reports</p>
  <h1>{escape(report.period.label)}</h1>
  <p class="sub">Through {report.period.now.isoformat()}. Market values use the price database.
  This file is generated locally. It is gitignored and should not be committed or published.</p>
</header>
{warning_block}
<section class="kpis">
  {_kpi("Net worth, market", fmt_money(report.net_worth.market_total))}
  {_kpi("Net worth, cost", fmt_money(report.net_worth.cost_total))}
  {_kpi("Unrealized gain", fmt_money(report.net_worth.market_total - report.net_worth.cost_total))}
  {_kpi("Savings rate", fmt_pct(savings.rate_month), "this month, pre-tax")}
  {_kpi("Spending", fmt_money(savings.living_expenses.month), "living expenses")}
  {_kpi("Open items", str(issue_count), "reconciliation")}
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
</body>
</html>
"""


def _kpi(label: str, value: str, detail: str = "") -> str:
    extra = f"<span>{escape(detail)}</span>" if detail else ""
    return f"<div class='kpi'><span>{escape(label)}</span><strong>{escape(value)}</strong>{extra}</div>"


def _savings_table(report: Report) -> str:
    savings = report.savings
    rows = (
        ("Revenues before taxes", savings.income_before_tax),
        ("Taxes and deductions", savings.taxes_and_deductions),
        ("Revenues after taxes", savings.income_after_tax),
        ("Expenses", savings.living_expenses),
        ("Revenues after expenses", savings.after_expenses),
    )
    body = "".join(
        f"<tr><td>{escape(label)}</td><td>{fmt_money(column.total)}</td>"
        f"<td>{fmt_money(column.average)}</td><td>{fmt_money(column.month)}</td></tr>"
        for label, column in rows
    )
    body += (
        f"<tr><td>Savings rate, excluding tax</td><td></td><td>{fmt_pct(savings.rate_excluding_tax_average)}</td>"
        f"<td>{fmt_pct(savings.rate_excluding_tax_month)}</td></tr>"
        f"<tr><td>Savings rate</td><td></td><td>{fmt_pct(savings.rate_average)}</td>"
        f"<td>{fmt_pct(savings.rate_month)}</td></tr>"
    )
    return f"""
<section class="table-wrap"><h2>Savings rate</h2>
<table><thead><tr><th></th><th>Total</th><th>Average</th><th>{escape(report.period.folder)}</th></tr></thead>
<tbody>{body}</tbody></table></section>"""


def _contributions_table(report: Report) -> str:
    body = "".join(
        "<tr>"
        f"<td>{escape(line.name)}</td><td>{fmt_money(line.amount)}</td><td>{fmt_money(line.limit)}</td>"
        f"<td>{fmt_money(line.remaining)}</td><td>{fmt_pct(line.percent_of_limit)}</td></tr>"
        for line in report.contributions.lines
    )
    return f"""
<section class="table-wrap"><h2>Contributions, {report.contributions.year}</h2>
<table><thead><tr><th>Item</th><th>Amount</th><th>Limit</th><th>Remaining</th><th>Of limit</th></tr></thead>
<tbody>{body}</tbody></table></section>"""


def _performance_table(report: Report) -> str:
    body = "".join(
        "<tr>"
        f"<td>{escape(row.commodity)}</td><td>{fmt_money(row.cost)}</td><td>{fmt_money(row.market)}</td>"
        f"<td>{fmt_money(row.gain)}</td><td>{fmt_pct(row.allocation)}</td>"
        f"<td>{'stale' if row.stale else row.price_date.isoformat() if row.price_date else 'no price'}</td></tr>"
        for row in report.performance.by_commodity
    )
    return f"""
<section class="table-wrap"><h2>Performance by commodity</h2>
<table><thead><tr><th>Symbol</th><th>Cost</th><th>Market</th><th>Gain</th><th>Allocation</th><th>Price</th></tr></thead>
<tbody>{body}</tbody></table></section>"""


def _loan_table(report: Report) -> str:
    if not report.loans:
        return ""
    body = "".join(
        "<tr>"
        f"<td>{escape(loan.name)}</td><td>{fmt_money(loan.balance)}</td><td>{fmt_money(loan.interest_all)}</td>"
        f"<td>{fmt_pct(loan.annual_rate)}</td><td>{fmt_money(loan.scheduled_payment)}</td>"
        f"<td>{escape(loan.payoff_date.isoformat()) if loan.payoff_date else 'n/a'}</td></tr>"
        for loan in report.loans
    )
    return f"""
<section class="table-wrap"><h2>Loans</h2>
<table><thead><tr><th>Loan</th><th>Balance</th><th>Interest paid</th><th>Rate</th><th>Scheduled payment</th><th>Payoff</th></tr></thead>
<tbody>{body}</tbody></table></section>"""


def _subscription_table(report: Report) -> str:
    body = "".join(
        "<tr>"
        f"<td>{escape(row.payee)}</td><td>{escape(row.cadence)}</td><td>{row.count}</td>"
        f"<td>{fmt_money(row.typical)}</td><td>{fmt_money(row.annualized)}</td></tr>"
        for row in report.subscriptions
    )
    return f"""
<section class="table-wrap"><h2>Recurring charges</h2>
<table><thead><tr><th>Payee</th><th>Cadence</th><th>Count</th><th>Typical</th><th>Annualized</th></tr></thead>
<tbody>{body}</tbody></table></section>"""


def _tax_table(report: Report) -> str:
    tax = report.tax
    rows = (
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
    body = "".join(f"<tr><td>{escape(label)}</td><td>{fmt_money(amount)}</td></tr>" for label, amount in rows)
    return f"""
<section class="table-wrap"><h2>Tax year {report.period.year}</h2>
<table><thead><tr><th>Item</th><th>Year to date</th></tr></thead>
<tbody>{body}</tbody></table></section>"""


def _reconciliation_table(report: Report) -> str:
    recon = report.reconciliation
    rows = []
    for item in recon.uncleared:
        rows.append(("Uncleared", item.date.isoformat(), item.payee, item.account, fmt_money(item.amount)))
    for item in recon.pending:
        rows.append(("Pending", item.date.isoformat(), item.payee, item.account, fmt_money(item.amount)))
    for item in recon.adjustment:
        rows.append(("Adjustment", "", "", item.account, fmt_money(item.amount)))
    for item in recon.unknown:
        rows.append(("Unknown", "", "", item.account, fmt_money(item.amount)))
    for item in recon.payables:
        rows.append(("Payable", "", "", item.account, fmt_money(item.amount)))
    for item in recon.receivables:
        rows.append(("Receivable", "", "", item.account, fmt_money(item.amount)))
    body = "".join(
        f"<tr><td>{escape(kind)}</td><td>{escape(when)}</td><td>{escape(payee)}</td>"
        f"<td>{escape(account)}</td><td>{amount}</td></tr>"
        for kind, when, payee, account, amount in rows
    ) or "<tr><td colspan='5'>Nothing open.</td></tr>"
    return f"""
<section class="table-wrap"><h2>Reconciliation</h2>
<table><thead><tr><th>Status</th><th>Date</th><th>Payee</th><th>Account</th><th>Amount</th></tr></thead>
<tbody>{body}</tbody></table></section>"""


def _apply(figure: go.Figure) -> go.Figure:
    figure.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Palatino, Georgia, serif", "color": "#1c2430", "size": 13},
        margin={"l": 16, "r": 16, "t": 10, "b": 10},
        colorway=["#0f6e56", "#9c3b2e", "#1f4e79", "#c4a35a", "#5c4d7a", "#3d6b4f"],
        legend={"orientation": "h", "y": -0.2},
    )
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
    return _apply(figure)


def _trend_chart(report: Report) -> go.Figure:
    figure = make_subplots(specs=[[{"secondary_y": True}]])
    labels = [point.end.strftime("%b %Y") for point in report.trend]
    figure.add_trace(go.Bar(x=labels, y=[float(money(point.income)) for point in report.trend], name="Income", marker_color="#0f6e56"), secondary_y=False)
    figure.add_trace(go.Bar(x=labels, y=[float(money(point.living)) for point in report.trend], name="Spending", marker_color="#9c3b2e"), secondary_y=False)
    figure.add_trace(
        go.Scatter(
            x=labels,
            y=[float(money((point.savings_rate or 0) * 100)) for point in report.trend],
            name="Savings rate %",
            mode="lines+markers",
            line={"color": "#1f4e79"},
        ),
        secondary_y=True,
    )
    figure.update_xaxes(tickangle=-40)
    figure.update_yaxes(title="Dollars", gridcolor="#e3d9c8", secondary_y=False)
    figure.update_yaxes(title="Savings %", secondary_y=True, showgrid=False, rangemode="tozero")
    _apply(figure)
    figure.update_layout(
        barmode="group",
        height=420,
        margin={"l": 56, "r": 56, "t": 48, "b": 90},
        legend={"orientation": "h", "y": 1.16},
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
    figure.update_xaxes(gridcolor="#e3d9c8")
    return _apply(figure)


def _allocation_chart(report: Report) -> go.Figure:
    rows = [row for row in report.performance.by_commodity if row.market]
    figure = go.Figure(
        go.Pie(
            labels=[row.commodity for row in rows],
            values=[float(money(row.market or 0)) for row in rows],
            hole=0.45,
            sort=False,
        )
    )
    figure.update_layout(showlegend=True)
    return _apply(figure)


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
    figure.update_xaxes(title="Percent of limit", gridcolor="#e3d9c8", range=[0, 100])
    return _apply(figure)


def _loan_chart(report: Report) -> go.Figure | None:
    if not report.loans or not report.loans[0].projection:
        return None
    loan = report.loans[0]
    figure = go.Figure(
        go.Scatter(
            x=[point[0].isoformat() for point in loan.projection],
            y=[float(money(point[1])) for point in loan.projection],
            mode="lines",
            line={"color": "#9c3b2e"},
            name=loan.name,
        )
    )
    figure.update_yaxes(title="Balance", gridcolor="#e3d9c8")
    return _apply(figure)
