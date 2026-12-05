"""Plain-text rendering of a report."""

from __future__ import annotations

from decimal import Decimal

from ledger_reports.devtools import CATEGORIES, NOT_ITEMIZED, last_charge_text, monthly_text
from ledger_reports.money import fmt_money, fmt_pct, fmt_shares
from ledger_reports.reports import AccountAmount, Flow, Report
from ledger_reports.subscriptions import KINDS, SubEvent, SubscriptionRow

SUBSCRIPTION_TEXT_FILE = "subscription-changes.txt"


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
        "contributions.txt": _contributions_text(report),
        "performance.txt": _performance_text(report),
        "net-worth-series.txt": _series_text(report),
        "cash-flow-trend.txt": _trend_text(report),
        "loans.txt": _loans_text(report),
        "spending-ttm.txt": _spending_text(report),
        "subscriptions.txt": _subscriptions_text(report),
        "reconciliation.txt": _reconciliation_text(report),
        "tax-summary.txt": _tax_text(report),
    }
    if report.dev_tools is not None:
        files["dev-tools.txt"] = _dev_tools_text(report)
    files.update(render_subscription_text(report))
    return files


def render_subscription_text(report: Report) -> dict[str, str]:
    """The subscription changes report on its own, as ``{file name: text}``."""
    if report.subscription_changes is None:
        return {}
    return {SUBSCRIPTION_TEXT_FILE: _subscription_changes_text(report)}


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


def _contributions_text(report: Report) -> str:
    lines = [
        _header(f"Contributions vs IRS limits, {report.contributions.year}", report.period.label),
        f"{'Item':<36}{'Amount':>14}{'Limit':>14}{'Remaining':>14}{'Of limit':>12}",
        "-" * 90,
    ]
    for line in report.contributions.lines:
        lines.append(
            f"{line.name:<36}{fmt_money(line.amount):>14}{fmt_money(line.limit):>14}"
            f"{fmt_money(line.remaining):>14}{fmt_pct(line.percent_of_limit):>12}"
        )
    lines.append("")
    lines.append("401(k) employee is TYPE TRADITIONAL or ROTH. Match is TYPE MATCH.")
    lines.append("IRA totals virtual Contributions:{year}: accounts whose name contains IRA.")
    lines.append("HSA individual is TYPE INDIVIDUAL. HSA company is TYPE COMPANY.")
    return "\n".join(lines) + "\n"


def _performance_text(report: Report) -> str:
    lines = [
        _header("Investment performance", report.period.label, "Cost is lot cost. Market uses the price database."),
        f"{'Account':<42}{'Symbol':<8}{'Shares':>10}{'Cost':>14}{'Market':>14}{'Gain':>14}{'Alloc':>8}",
        "-" * 112,
    ]
    for row in report.performance.positions:
        lines.append(
            f"{row.account:<42}{row.commodity:<8}{fmt_shares(row.shares):>10}{fmt_money(row.cost):>14}"
            f"{fmt_money(row.market):>14}{fmt_money(row.gain):>14}{fmt_pct(row.allocation):>8}"
            + ("  stale" if row.stale else "")
        )
    lines.append("-" * 112)
    lines.append(
        f"{'Total':<42}{'':<8}{'':>10}{fmt_money(report.performance.cost_total):>14}"
        f"{fmt_money(report.performance.market_total):>14}"
        f"{fmt_money(report.performance.market_total - report.performance.cost_total):>14}"
    )
    return "\n".join(lines) + "\n"


def _series_text(report: Report) -> str:
    lines = [
        _header("Net worth by month, at market", report.period.label),
        f"{'Month end':<14}{'Assets':>16}{'Liabilities':>16}{'Net worth':>16}",
        "-" * 62,
    ]
    for point in report.net_worth_series:
        lines.append(
            f"{point.end.isoformat():<14}{fmt_money(point.assets):>16}"
            f"{fmt_money(point.liabilities):>16}{fmt_money(point.net):>16}"
        )
    return "\n".join(lines) + "\n"


def _trend_text(report: Report) -> str:
    lines = [
        _header("Cash flow and savings rate, trailing 12 months", report.period.label),
        f"{'Month':<18}{'Income':>14}{'Taxes':>14}{'Spending':>14}{'Saved':>14}{'Rate':>10}",
        "-" * 84,
    ]
    for point in report.trend:
        lines.append(
            f"{point.label:<18}{fmt_money(point.income):>14}{fmt_money(point.taxes):>14}"
            f"{fmt_money(point.living):>14}{fmt_money(point.saved):>14}{fmt_pct(point.savings_rate):>10}"
        )
    return "\n".join(lines) + "\n"


def _loans_text(report: Report) -> str:
    lines = [_header("Loans", report.period.label)]
    if not report.loans:
        lines.append("No loans are configured.")
        return "\n".join(lines) + "\n"
    for loan in report.loans:
        lines.extend(
            [
                loan.name,
                f"{'Remaining balance':<32}{fmt_money(loan.balance):>14}",
                f"{'Interest paid, year to date':<32}{fmt_money(loan.interest_ytd):>14}",
                f"{'Interest paid, all time':<32}{fmt_money(loan.interest_all):>14}",
                f"{'Annual rate':<32}{fmt_pct(loan.annual_rate):>14}",
                f"{'Maturity':<32}{loan.maturity.isoformat():>14}",
                f"{'Payments left':<32}{loan.payments_left:>14}",
                f"{'Payment to finish on time':<32}{fmt_money(loan.scheduled_payment):>14}",
                f"{'Interest still to pay':<32}{fmt_money(loan.remaining_interest):>14}",
                f"{'Projected payoff':<32}{(loan.payoff_date.isoformat() if loan.payoff_date else 'n/a'):>14}",
                f"{'Most recent payment':<32}{fmt_money(loan.recent_payment):>14}",
                f"{'Payoff at that payment':<32}{(loan.recent_payoff_date.isoformat() if loan.recent_payoff_date else 'n/a'):>14}",
                "",
            ]
        )
    return "\n".join(lines) + "\n"


def _spending_text(report: Report) -> str:
    lines = [
        _header("Trailing 12-month spending", report.period.label, "Top-level expense categories, at the amount paid."),
        f"{'Category':<24}{'Amount':>14}",
        "-" * 38,
    ]
    for row in report.spending:
        lines.append(f"{row.category:<24}{fmt_money(row.amount):>14}")
    return "\n".join(lines) + "\n"


def _subscriptions_text(report: Report) -> str:
    lines = [
        _header("Subscriptions and recurring charges", report.period.label),
        f"{'Payee':<28}{'Cadence':<12}{'Count':>6}{'Typical':>12}{'Annualized':>14}{'Last':>12}",
        "-" * 86,
    ]
    for row in report.subscriptions:
        lines.append(
            f"{row.payee:<28}{row.cadence:<12}{row.count:>6}{fmt_money(row.typical):>12}"
            f"{fmt_money(row.annualized):>14}{row.last_date.isoformat():>12}"
        )
    if not report.subscriptions:
        lines.append("No repeated payee and amount was found.")
    return "\n".join(lines) + "\n"


def _reconciliation_text(report: Report) -> str:
    recon = report.reconciliation
    lines = [_header("Reconciliation", report.period.label)]

    def items(title: str, rows) -> None:
        lines.append(title)
        if not rows:
            lines.append("  none")
            return
        for row in rows:
            lines.append(f"  {row.date.isoformat()}  {row.payee or '-'}  {row.account}  {fmt_money(row.amount)}")

    items("Uncleared", recon.uncleared)
    lines.append("")
    items("Pending", recon.pending)
    lines.append("")

    def balances(title: str, rows) -> None:
        lines.append(title)
        if not rows:
            lines.append("  none")
            return
        for row in rows:
            lines.append(f"  {row.account}  {fmt_money(row.amount)}")

    balances("Equity:Adjustment", recon.adjustment)
    lines.append("")
    balances("Unknown or uncategorized", recon.unknown)
    lines.append("")
    balances("Payables", recon.payables)
    lines.append("")
    balances("Receivables", recon.receivables)
    lines.append("")
    lines.append("Commodity prices")
    if report.warnings:
        lines.extend(f"  {warning}" for warning in report.warnings)
    else:
        lines.append("  none")
    return "\n".join(lines) + "\n"


def _tax_text(report: Report) -> str:
    tax = report.tax
    lines = [
        _header(f"Tax-year income, {report.period.year}", report.period.label, "Year to date through the report month."),
        f"{'Wages':<32}{fmt_money(tax.wages):>14}",
        f"{'Employer 401(k) match':<32}{fmt_money(tax.employer_match):>14}",
        f"{'Employer HSA':<32}{fmt_money(tax.employer_hsa):>14}",
        f"{'Dividends':<32}{fmt_money(tax.dividends):>14}",
        f"{'Capital gains':<32}{fmt_money(tax.capital_gains):>14}",
        f"{'Other income':<32}{fmt_money(tax.other_income):>14}",
        "",
        f"{'Federal withholding':<32}{fmt_money(tax.federal):>14}",
        f"{'State withholding':<32}{fmt_money(tax.state):>14}",
        f"{'City withholding':<32}{fmt_money(tax.city):>14}",
    ]
    return "\n".join(lines) + "\n"


def _dev_tools_text(report: Report) -> str:
    data = report.dev_tools
    assert data is not None
    note = (
        "Monthly is the amortized monthly equivalent: yearly and prepaid charges are spread over their term, "
        "and ~ marks an estimate from the last charge."
    )
    lines = [_header("Dev tooling and platform costs", report.period.label, note)]
    lines.append(f"{'Category':<16}{'Monthly':>12}{'This month':>14}{'Year to date':>16}")
    lines.append("-" * 58)
    for total in data.totals:
        monthly = "-" if total.category == NOT_ITEMIZED else fmt_money(total.monthly)
        lines.append(f"{total.category:<16}{monthly:>12}{fmt_money(total.month_actual):>14}{fmt_money(total.ytd_actual):>16}")
    lines.append("-" * 58)
    lines.append(
        f"{'Total itemized':<16}{fmt_money(data.itemized.monthly):>12}"
        f"{fmt_money(data.itemized.month_actual):>14}{fmt_money(data.itemized.ytd_actual):>16}"
    )
    lines.append(f"{'All ledger':<16}{'-':>12}{fmt_money(data.ledger_month):>14}{fmt_money(data.ledger_ytd):>16}")
    if data.unknown:
        lines.append(f"{data.unknown} service(s) have no known price and are left out of the monthly total.")
    if data.estimated:
        lines.append(f"{data.estimated} monthly amount(s) are estimates (~).")
    for category in CATEGORIES:
        rows = data.lines_for(category)
        if not rows:
            continue
        lines.append("")
        lines.append(category)
        lines.append("-" * 160)
        lines.append(
            f"{'Service':<34}{'Plan':<33}{'Monthly':>10}{'Month':>10}{'YTD':>11}  "
            f"{'Paid by':<24}{'Last charge':<22}Status"
        )
        for row in rows:
            lines.append(
                f"{row.name[:33]:<34}{row.plan[:32]:<33}{monthly_text(row):>10}"
                f"{fmt_money(row.month_actual):>10}{fmt_money(row.ytd_actual):>11}  "
                f"{row.paying_account[:23]:<24}{last_charge_text(row):<22}{row.status}"
            )
    return "\n".join(lines) + "\n"


def _event_line(event: SubEvent) -> str:
    return f"  {event.date.isoformat()}  {event.kind:<13}{event.payee[:34]:<35}{event.detail}"


def _row_line(row: SubscriptionRow) -> str:
    last = fmt_money(row.last_amount) if row.last_amount is not None else "-"
    last_date = row.last_date.isoformat() if row.last_date else "-"
    following = row.next_date.isoformat() if row.next_date else "-"
    if row.next_amount is not None:
        following += f" ({fmt_money(row.next_amount)})"
    monthly = fmt_money(row.monthly) if row.monthly else "-"
    return (
        f"{row.payee[:33]:<34}{row.cadence:<10}{last:>10}  {last_date:<12}{following:<24}{monthly:>10}  {row.status}"
        + (f" - {row.note}" if row.note else "")
    )


def _subscription_changes_text(report: Report) -> str:
    data = report.subscription_changes
    assert data is not None
    note = (
        "Recurring charges found in the journal. NEW, PRICE CHANGE, STOPPED and DUPLICATE are flagged for the month; "
        "the log below repeats earlier months."
    )
    lines = [_header("Subscription changes", data.period_label, note)]
    counts = ", ".join(f"{data.count(kind)} {kind}" for kind in KINDS if kind != "NOTE")
    lines.append(f"Monthly equivalent: {fmt_money(data.monthly_total)} across {len([r for r in data.active])} subscriptions.")
    lines.append(f"This month: {counts}.")
    lines.append("")
    lines.append(f"Changes in {data.period_label}")
    if data.this_month:
        lines.extend(_event_line(e) for e in data.this_month)
    else:
        lines.append("  None flagged.")
    if data.since:
        lines.append("")
        lines.append(f"Since month end (books run through {data.data_through.isoformat() if data.data_through else 'n/a'})")
        lines.extend(_event_line(e) for e in data.since)
    header = f"{'Payee':<34}{'Cadence':<10}{'Last':>10}  {'Last date':<12}{'Next expected':<24}{'Monthly':>10}  Status"
    lines.append("")
    lines.append("Current subscriptions")
    lines.append(header)
    lines.append("-" * 118)
    lines.extend(_row_line(r) for r in data.active)
    lines.append("-" * 118)
    lines.append(f"{'Total':<34}{'':<10}{'':>10}  {'':<12}{'':<24}{fmt_money(data.monthly_total):>10}")
    if data.unconfirmed:
        lines.append("")
        lines.append(f"Unconfirmed, two charges so far ({fmt_money(data.unconfirmed_monthly)} a month, not in the total)")
        lines.append(header)
        lines.extend(_row_line(r) for r in data.unconfirmed)
    if data.inactive:
        lines.append("")
        lines.append("Stopped, cancelled or paused")
        lines.append(header)
        lines.extend(_row_line(r) for r in data.inactive)
    if data.log:
        lines.append("")
        lines.append("Changes log")
        for (year, month), events in data.log:
            lines.append(f"{year}-{month:02d}")
            lines.extend(_event_line(e) for e in events)
    return "\n".join(lines) + "\n"
