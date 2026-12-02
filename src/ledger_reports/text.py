"""Plain-text rendering of a report."""

from __future__ import annotations

from decimal import Decimal

from ledger_reports.money import fmt_money, fmt_pct, fmt_shares
from ledger_reports.reports import AccountAmount, Flow, Report


def render_reports(report: Report) -> dict[str, str]:
    period = report.period.label
    files = {
        "cash-flow.txt": _flow_text("Cash flow (cost)", period, report.cash_flow.cost, "Commodity expenses are at lot cost."),
        "cash-flow-market.txt": _flow_text(
            "Cash flow (market)",
            period,
            report.cash_flow.market,
            "Commodities are marked to the price on the report date.",
        ),
        "savings-rate.txt": _savings_text(report),
        "drawdown.txt": _drawdown_text(report),
        "net-worth.txt": _net_worth_text(report, market=False),
        "net-worth-market.txt": _net_worth_text(report, market=True),
        "expenses-ytd.txt": _ytd_text("Expenses year to date (market)", period, report.expenses_ytd),
        "revenues-ytd.txt": _ytd_text("Revenues year to date (market)", period, report.revenues_ytd),
        "balance-sheet.txt": _sheet_text("Balance sheet (cost)", period, report.balance_sheet.cost_rows, report.balance_sheet.cost_total),
        "balance-sheet-market.txt": _sheet_text(
            "Balance sheet (market)",
            period,
            report.balance_sheet.market_rows,
            report.balance_sheet.market_total,
        ),
        "gasoline-ytd.txt": _gas_text(report),
        "cc-rewards-snapshot.txt": _rewards_text(report),
        "portfolio-monthly-register.txt": _portfolio_text(report),
        "warnings.txt": _warnings_text(report),
    }
    return files


def _header(title: str, period: str, note: str = "") -> str:
    lines = [title, period, "=" * 72]
    if note:
        lines.append(note)
        lines.append("")
    return "\n".join(lines)


def _account_label(account: str) -> str:
    return "  " * account.count(":") + account.split(":")[-1]


def _flow_text(title: str, period: str, flow: Flow, note: str) -> str:
    lines = [_header(title, period, note)]
    lines.append(f"{'Account':<42}{'Amount':>14}")
    lines.append("-" * 56)
    for row in flow.rows:
        lines.append(f"{_account_label(row.account):<42}{fmt_money(row.total):>14}")
    lines.append("-" * 56)
    lines.append(f"{'Income':<42}{fmt_money(flow.income):>14}")
    lines.append(f"{'Expenses':<42}{fmt_money(flow.expenses):>14}")
    lines.append(f"{'Net':<42}{fmt_money(flow.net):>14}")
    return "\n".join(lines) + "\n"


def _savings_text(report: Report) -> str:
    savings = report.savings
    month = report.period.folder
    lines = [
        _header(
            "Savings rate",
            report.period.label,
            "Living expenses exclude taxes and deductions, except sales tax. "
            "Savings rate uses pre-tax income. Savings rate, excluding tax uses income after taxes and deductions.",
        ),
        f"{'':<32}{'Total':>14}{'Average':>14}{month:>14}",
        "-" * 74,
    ]
    rows = (
        ("Revenues before taxes", savings.income_before_tax),
        ("Taxes and deductions", savings.taxes_and_deductions),
        ("Revenues after taxes", savings.income_after_tax),
        ("Expenses", savings.living_expenses),
        ("Revenues after expenses", savings.after_expenses),
    )
    for label, column in rows:
        lines.append(
            f"{label:<32}{fmt_money(column.total):>14}{fmt_money(column.average):>14}{fmt_money(column.month):>14}"
        )
    lines.append("-" * 74)
    lines.append(
        f"{'Savings rate, excluding tax':<32}{'':>14}{fmt_pct(savings.rate_excluding_tax_average):>14}"
        f"{fmt_pct(savings.rate_excluding_tax_month):>14}"
    )
    lines.append(
        f"{'Savings rate':<32}{'':>14}{fmt_pct(savings.rate_average):>14}{fmt_pct(savings.rate_month):>14}"
    )
    return "\n".join(lines) + "\n"


def _drawdown_text(report: Report) -> str:
    drawdown = report.drawdown
    month = report.period.folder
    lines = [
        _header("Drawdown", report.period.label, "Net worth and living expenses are marked to market."),
        f"{'Net worth (market)':<32}{fmt_money(drawdown.net_worth_market):>14}",
        f"{'Net worth (cost)':<32}{fmt_money(drawdown.net_worth_cost):>14}",
        "",
        f"{'':<32}{'Average':>14}{month:>14}",
        "-" * 60,
        f"{'Target withdrawal rate':<32}{fmt_pct(drawdown.withdrawal_rate):>14}{fmt_pct(drawdown.withdrawal_rate):>14}",
        f"{'Expenses':<32}{fmt_money(drawdown.expenses_average):>14}{fmt_money(drawdown.expenses_month):>14}",
        f"{'Withdrawal amount':<32}{fmt_money(drawdown.withdrawal_month):>14}{fmt_money(drawdown.withdrawal_month):>14}",
        "-" * 60,
        f"{'Coverage of expenses':<32}{fmt_pct(drawdown.coverage_average):>14}{fmt_pct(drawdown.coverage_month):>14}",
        f"{'Required withdrawal rate':<32}{fmt_pct(drawdown.required_rate_average):>14}{fmt_pct(drawdown.required_rate_month):>14}",
        f"{'Savings required':<32}{fmt_money(drawdown.savings_required):>14}",
        "",
        "Annualized living expenses",
        f"{'Account':<28}{'Daily':>12}{'Monthly':>12}{'Annually':>14}{'Savings required':>18}",
        "-" * 84,
    ]
    for row in drawdown.annualized:
        lines.append(
            f"{_account_label(row.account):<28}{fmt_money(row.daily):>12}{fmt_money(row.monthly):>12}"
            f"{fmt_money(row.annual):>14}{fmt_money(row.savings_required):>18}"
        )
    return "\n".join(lines) + "\n"


def _net_worth_text(report: Report, market: bool) -> str:
    rows = report.net_worth.market_rows if market else report.net_worth.cost_rows
    total = report.net_worth.market_total if market else report.net_worth.cost_total
    kind = "market" if market else "cost"
    note = "Market prices come from the price database." if market else "Investments are at lot cost."
    lines = [_header(f"Net worth ({kind})", report.period.label, note)]
    lines.extend(_amount_lines(rows))
    lines.append("-" * 56)
    lines.append(f"{'Net worth':<42}{fmt_money(total):>14}")
    if report.net_worth.unpriced:
        lines.append("")
        lines.append("Omitted, no price: " + ", ".join(report.net_worth.unpriced))
    return "\n".join(lines) + "\n"


def _ytd_text(title: str, period: str, rows: list[AccountAmount]) -> str:
    lines = [_header(title, period), f"{'Account':<42}{'Total':>14}{'Average':>14}", "-" * 70]
    for row in rows:
        lines.append(f"{_account_label(row.account):<42}{fmt_money(row.total):>14}{fmt_money(row.average):>14}")
    return "\n".join(lines) + "\n"


def _sheet_text(title: str, period: str, rows: list[AccountAmount], total: Decimal) -> str:
    lines = [_header(title, period), *_amount_lines(rows), "-" * 56, f"{'Total':<42}{fmt_money(total):>14}"]
    if "market" in title:
        lines.append("")
        lines.append("The market total is unrealized gain. The cost total is the balanced books.")
    return "\n".join(lines) + "\n"


def _amount_lines(rows: list[AccountAmount]) -> list[str]:
    lines = [f"{'Account':<42}{'Amount':>14}", "-" * 56]
    for row in rows:
        lines.append(f"{_account_label(row.account):<42}{fmt_money(row.total):>14}")
    return lines


def _gas_text(report: Report) -> str:
    lines = [
        _header("Gasoline year to date", report.period.label),
        f"{'Vehicle':<24}{'Gallons':>12}{'Cost':>14}{'$/Gal':>12}",
        "-" * 62,
    ]
    for row in report.gasoline:
        lines.append(
            f"{row.vehicle:<24}{fmt_shares(row.gallons):>12}{fmt_money(row.cost):>14}{fmt_money(row.per_gallon):>12}"
        )
    return "\n".join(lines) + "\n"


def _rewards_text(report: Report) -> str:
    lines = [
        _header("Credit card rewards", report.period.label),
        f"{'Account':<48}{'Amount':>14}{'Percent':>10}",
        "-" * 72,
    ]
    for row in report.rewards:
        lines.append(f"{row.account:<48}{fmt_money(row.amount):>14}{fmt_pct(row.percent):>10}")
    return "\n".join(lines) + "\n"


def _portfolio_text(report: Report) -> str:
    lines = [
        _header("Portfolio register", report.period.label),
        f"{'Date':<12}{'Account':<42}{'Type':<14}{'Qty':>10}{'Symbol':<8}{'Lot':>10}{'Value':>14}",
        "-" * 112,
    ]
    for row in report.portfolio:
        lines.append(
            f"{row.date.isoformat():<12}{row.account:<42}{(row.type_tag or '-'):<14}"
            f"{fmt_shares(row.quantity):>10}{row.commodity:<8}"
            f"{fmt_money(row.lot_price) if row.lot_price is not None else '-':>10}{fmt_money(row.value):>14}"
        )
    return "\n".join(lines) + "\n"


def _warnings_text(report: Report) -> str:
    lines = [_header("Price warnings", report.period.label)]
    if not report.warnings:
        lines.append("No stale or missing prices for held commodities.")
    else:
        lines.extend(f"- {warning}" for warning in report.warnings)
    return "\n".join(lines) + "\n"
