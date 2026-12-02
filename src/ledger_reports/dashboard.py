"""Self-contained HTML dashboard. Plotly is embedded; the file needs no network."""

from __future__ import annotations

from html import escape

import plotly.graph_objects as go
import plotly.io as pio

from ledger_reports.money import fmt_money, fmt_pct, money
from ledger_reports.reports import AccountAmount, Report


def render_dashboard(report: Report) -> str:
    charts = [
        _expense_chart(report),
        _net_worth_chart(report),
    ]
    bodies = []
    for index, figure in enumerate(charts):
        bodies.append(
            pio.to_html(
                figure,
                include_plotlyjs=(index == 0),
                full_html=False,
                config={"displayModeBar": False, "responsive": True},
            )
        )
    warnings = "".join(f"<li>{escape(warning)}</li>" for warning in report.warnings)
    warning_block = (
        f"<section class='banner'><h2>Price warnings</h2><ul>{warnings}</ul></section>" if warnings else ""
    )
    savings = report.savings
    drawdown = report.drawdown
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
main {{ max-width: 1080px; margin: 0 auto; padding: 32px 20px 64px; }}
header {{
  border-bottom: 3px solid var(--green);
  padding-bottom: 16px;
  margin-bottom: 24px;
}}
.eyebrow {{
  margin: 0;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  font-size: 12px;
  color: var(--green);
  font-family: "Segoe UI", sans-serif;
}}
h1 {{ margin: 4px 0 8px; font-weight: 600; font-size: 40px; }}
.sub {{ margin: 0; color: var(--muted); max-width: 68ch; }}
.kpis {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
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
  font-size: 26px;
  font-variant-numeric: tabular-nums;
  font-family: "Segoe UI", sans-serif;
}}
.grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
.card, .banner, table {{
  background: var(--card);
  border: 1px solid var(--line);
}}
.card {{ padding: 8px 8px 0; }}
.card h2, section h2 {{
  font-size: 18px;
  margin: 8px 12px;
}}
.banner {{
  margin: 16px 0;
  padding: 8px 16px 12px;
  border-left: 4px solid var(--clay);
}}
.banner ul {{ margin: 0; padding-left: 18px; }}
section.table-wrap {{ margin-top: 22px; }}
table {{ width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }}
th, td {{ padding: 7px 10px; text-align: right; border-bottom: 1px solid var(--line); font-size: 14px; }}
th:first-child, td:first-child {{ text-align: left; }}
th {{ font-family: "Segoe UI", sans-serif; font-weight: 600; color: var(--muted); }}
footer {{ margin-top: 28px; color: var(--muted); font-size: 13px; }}
@media (max-width: 800px) {{
  .grid {{ grid-template-columns: 1fr; }}
  h1 {{ font-size: 32px; }}
}}
</style>
</head>
<body>
<main>
<header>
  <p class="eyebrow">Ledger reports</p>
  <h1>{escape(report.period.label)}</h1>
  <p class="sub">Through {report.period.now.isoformat()}. Investments are shown at cost and at the price database.
  This file is generated locally. It is gitignored and should not be committed or published.</p>
</header>
{warning_block}
<section class="kpis">
  {_kpi("Net worth, market", fmt_money(report.net_worth.market_total))}
  {_kpi("Net worth, cost", fmt_money(report.net_worth.cost_total))}
  {_kpi("Unrealized gain", fmt_money(report.net_worth.market_total - report.net_worth.cost_total))}
  {_kpi("Savings rate", fmt_pct(savings.rate_month), "this month, pre-tax")}
  {_kpi("Spending", fmt_money(savings.living_expenses.month), "living expenses")}
  {_kpi("Withdrawal coverage", fmt_pct(drawdown.coverage_month))}
</section>
<section class="grid">
  <div class="card"><h2>Spending this month</h2>{bodies[0]}</div>
  <div class="card"><h2>Net worth</h2>{bodies[1]}</div>
</section>
<section class="table-wrap">
  <h2>Savings rate</h2>
  <table>
    <thead><tr><th></th><th>Total</th><th>Average</th><th>{escape(report.period.folder)}</th></tr></thead>
    <tbody>
      {_money_row("Revenues before taxes", savings.income_before_tax)}
      {_money_row("Taxes and deductions", savings.taxes_and_deductions)}
      {_money_row("Revenues after taxes", savings.income_after_tax)}
      {_money_row("Expenses", savings.living_expenses)}
      {_money_row("Revenues after expenses", savings.after_expenses)}
      <tr><td>Savings rate, excluding tax</td><td></td><td>{fmt_pct(savings.rate_excluding_tax_average)}</td><td>{fmt_pct(savings.rate_excluding_tax_month)}</td></tr>
      <tr><td>Savings rate</td><td></td><td>{fmt_pct(savings.rate_average)}</td><td>{fmt_pct(savings.rate_month)}</td></tr>
    </tbody>
  </table>
</section>
<section class="table-wrap">
  <h2>Drawdown</h2>
  <table>
    <thead><tr><th></th><th>Average</th><th>{escape(report.period.folder)}</th></tr></thead>
    <tbody>
      <tr><td>Target withdrawal rate</td><td>{fmt_pct(drawdown.withdrawal_rate)}</td><td>{fmt_pct(drawdown.withdrawal_rate)}</td></tr>
      <tr><td>Expenses</td><td>{fmt_money(drawdown.expenses_average)}</td><td>{fmt_money(drawdown.expenses_month)}</td></tr>
      <tr><td>Withdrawal amount</td><td>{fmt_money(drawdown.withdrawal_month)}</td><td>{fmt_money(drawdown.withdrawal_month)}</td></tr>
      <tr><td>Coverage of expenses</td><td>{fmt_pct(drawdown.coverage_average)}</td><td>{fmt_pct(drawdown.coverage_month)}</td></tr>
      <tr><td>Required withdrawal rate</td><td>{fmt_pct(drawdown.required_rate_average)}</td><td>{fmt_pct(drawdown.required_rate_month)}</td></tr>
      <tr><td>Savings required</td><td colspan="2">{fmt_money(drawdown.savings_required)}</td></tr>
    </tbody>
  </table>
</section>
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


def _money_row(label: str, column) -> str:
    return (
        f"<tr><td>{escape(label)}</td><td>{fmt_money(column.total)}</td>"
        f"<td>{fmt_money(column.average)}</td><td>{fmt_money(column.month)}</td></tr>"
    )


def _children(rows: list[AccountAmount], parent: str) -> list[AccountAmount]:
    depth = parent.count(":") + 1
    prefix = parent + ":"
    return [row for row in rows if row.account.startswith(prefix) and row.account.count(":") == depth]


def _apply(figure: go.Figure) -> go.Figure:
    figure.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "Palatino, Georgia, serif", "color": "#1c2430", "size": 13},
        margin={"l": 10, "r": 16, "t": 10, "b": 10},
        colorway=["#0f6e56", "#9c3b2e", "#1f4e79", "#c4a35a", "#5c4d7a", "#3d6b4f"],
        showlegend=False,
    )
    return figure


def _expense_chart(report: Report) -> go.Figure:
    rows = _children(report.cash_flow.market.rows, "Expenses")
    rows = [row for row in rows if row.total > 0]
    rows.sort(key=lambda row: row.total)
    figure = go.Figure(
        go.Bar(
            x=[float(money(row.total)) for row in rows],
            y=[row.account.split(":")[-1] for row in rows],
            orientation="h",
            marker_color="#0f6e56",
        )
    )
    figure.update_xaxes(title="Dollars", gridcolor="#e3d9c8")
    figure.update_yaxes(gridcolor="rgba(0,0,0,0)")
    return _apply(figure)


def _net_worth_chart(report: Report) -> go.Figure:
    net = report.net_worth
    figure = go.Figure(
        go.Bar(
            x=["Cost", "Market"],
            y=[float(money(net.cost_total)), float(money(net.market_total))],
            marker_color=["#1f4e79", "#0f6e56"],
        )
    )
    figure.update_yaxes(title="Dollars", gridcolor="#e3d9c8")
    return _apply(figure)
