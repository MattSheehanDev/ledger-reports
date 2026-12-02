"""Phase 3 reports on the fictional fixture."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from ledger_reports.money import money
from ledger_reports.reports import account_has_segment, build_report

CENT = Decimal("0.01")


def _loan_after(year: int, month: int) -> tuple[Decimal, Decimal]:
    balance = Decimal("12000.00")
    rate = Decimal("0.0654") / Decimal(12)
    payment = Decimal("210.00")
    interest_paid = Decimal(0)
    cursor = (2025, 1)
    while cursor <= (year, month):
        interest = (balance * rate).quantize(CENT, rounding=ROUND_HALF_UP)
        interest_paid += interest
        balance = (balance - (payment - interest)).quantize(CENT, rounding=ROUND_HALF_UP)
        y, m = cursor
        m += 1
        if m == 13:
            y += 1
            m = 1
        cursor = (y, m)
    return balance, interest_paid


def test_contributions_cover_every_ira_and_the_limits(report):
    contributions = report.contributions
    assert contributions.employee_401k == Decimal("4400")
    assert contributions.match_401k == Decimal("2200")
    assert contributions.ira == Decimal("1050")
    assert contributions.hsa_individual == Decimal("1100")
    assert contributions.hsa_company == Decimal("550")
    by_name = {line.name: line for line in contributions.lines}
    assert by_name["401(k) employee"].limit == Decimal("24500")
    assert by_name["401(k) employee"].remaining == Decimal("20100")
    assert by_name["401(k) employee and match"].limit == Decimal("72000")
    assert by_name["IRA"].remaining == Decimal("6450")
    assert by_name["HSA total"].amount == Decimal("1650")
    assert by_name["HSA total"].remaining == Decimal("2750")


def test_performance_cost_market_and_stale_prices(report):
    positions = {(row.account, row.commodity): row for row in report.performance.positions}
    vtsax = positions[("Assets:Portfolio:Vanguard:Brokerage", "VTSAX")]
    assert vtsax.shares == Decimal(54)
    assert vtsax.cost == Decimal("4460")
    assert vtsax.market == Decimal("5940")
    assert vtsax.gain == Decimal("1480")
    assert vtsax.stale is False

    apple = positions[("Assets:Portfolio:Vanguard:Brokerage", "AAPL")]
    assert apple.shares == Decimal(6)
    assert apple.cost == Decimal("600")
    assert apple.market == Decimal("1080")

    ancfx = positions[("Assets:Portfolio:John Hancock:401k", "ANCFX")]
    assert ancfx.shares == Decimal(145)
    assert ancfx.cost == Decimal("5800")
    assert ancfx.market == Decimal("6960")
    assert ancfx.stale is True
    assert ancfx.price_date == date(2026, 6, 30)

    zzzz = positions[("Assets:Portfolio:Vanguard:Brokerage", "ZZZZ")]
    assert zzzz.shares == Decimal(2)
    assert zzzz.market is None
    assert zzzz.stale is True

    priced = [row.allocation for row in report.performance.positions if row.allocation is not None]
    assert money(sum(priced, Decimal(0))) == Decimal("1.00")
    assert report.performance.market_total > report.performance.cost_total


def test_net_worth_series_and_cash_flow_trend(report):
    assert len(report.net_worth_series) == 35
    assert report.net_worth_series[0].end == date(2024, 1, 31)
    assert report.net_worth_series[-1].end == date(2026, 11, 30)
    assert money(report.net_worth_series[-1].net) == money(report.net_worth.market_total)
    assert report.net_worth_series[-1].net > report.net_worth_series[0].net

    assert len(report.trend) == 12
    assert report.trend[0].end == date(2025, 12, 31)
    assert report.trend[-1].end == date(2026, 11, 30)
    assert money(report.trend[-1].income) == money(report.savings.income_before_tax.month)
    assert money(report.trend[-1].living) == money(report.savings.living_expenses.month)
    assert report.trend[-1].savings_rate == report.savings.rate_month


def test_loan_payoff_matches_the_fixture_schedule(report):
    balance, interest_paid = _loan_after(2026, 11)
    loan = report.loans[0]
    assert loan.name == "Car loan"
    assert money(loan.balance) == money(balance)
    assert money(loan.interest_all) == money(interest_paid)
    assert loan.interest_ytd < loan.interest_all
    assert loan.payments_left == 57
    assert loan.scheduled_payment > 0
    assert loan.remaining_interest > 0
    assert loan.payoff_date is not None
    assert loan.payoff_date.year == 2031
    assert loan.projection[-1][1] == Decimal("0.00")
    assert loan.projection[0][0] == date(2026, 11, 30)
    assert money(loan.projection[0][1]) == money(loan.balance)
    assert loan.history
    assert loan.history[0][0] == date(2024, 1, 31)
    assert loan.history[-1][0] == date(2026, 11, 30)
    assert money(loan.history[-1][1]) == money(loan.balance)
    assert loan.recent_payment == Decimal("210.00")
    assert loan.recent_payoff_date is not None


def test_loan_history_meets_the_projection_without_duplicate_dates(report, journal, config):
    """The actual line ends at the same point the projection begins."""
    for year, month in ((2026, 11), (2026, 12)):
        built = report if month == 11 else build_report(journal, config, year, month)
        loan = built.loans[0]
        assert loan.history[-1] == loan.projection[0]
        hist_dates = [when for when, _ in loan.history]
        proj_dates = [when for when, _ in loan.projection]
        assert len(hist_dates) == len(set(hist_dates))
        assert len(proj_dates) == len(set(proj_dates))
        assert (loan.projection[1][0] - loan.projection[0][0]).days >= 28


def test_loan_schedule_holds_steady_until_the_next_payment(journal, config, report):
    """December has the same balance and payment as November until a payment posts."""
    later = build_report(journal, config, 2026, 12)
    assert later.loans[0].payments_left == report.loans[0].payments_left
    assert money(later.loans[0].scheduled_payment) == money(report.loans[0].scheduled_payment)
    assert money(later.loans[0].balance) == money(report.loans[0].balance)
    assert later.loans[0].projection[0][0] == date(2026, 11, 30)
    assert later.loans[0].history[-1] == later.loans[0].projection[0]
    assert later.loans[0].history[-1] == report.loans[0].history[-1]
    assert later.loans[0].payoff_date == report.loans[0].payoff_date


def test_trailing_spending_and_subscriptions(report):

    spending = {row.category: row.amount for row in report.spending}
    assert spending["Housing"] == Decimal("19140.00")
    assert spending["Food"] == Decimal("4800.00")
    assert spending["Leisure"] == Decimal("250.00")
    assert report.spending[0].category == "Housing"

    stream = next(row for row in report.subscriptions if row.payee == "StreamCo")
    assert stream.cadence == "monthly"
    assert stream.count == 23
    assert stream.typical == Decimal("15.99")
    assert money(stream.annualized) == money(Decimal("15.99") * 12)
    assert all(row.payee != "Bike Shop" for row in report.subscriptions)


def test_reconciliation_and_tax_summary(report):
    recon = report.reconciliation
    assert any(item.payee == "Example Grocery" and item.account == "Expenses:Food:Groceries" for item in recon.uncleared)
    assert any(item.payee == "Northwind Power" for item in recon.pending)
    assert recon.adjustment[0].account == "Equity:Adjustment"
    assert recon.adjustment[0].amount == Decimal("-1.23")
    assert recon.unknown[0].account == "Expenses:Unknown:Misc"
    assert recon.unknown[0].amount == Decimal("12.00")
    payables = {row.account: row.amount for row in recon.payables}
    receivables = {row.account: row.amount for row in recon.receivables}
    assert payables["Liabilities:Payables:City Services"] == Decimal("-60.00")
    assert payables["Liabilities:Accounts Payable:Example Power"] == Decimal("-75.00")
    assert receivables["Assets:Receivables:Roommate"] == Decimal("40.00")
    assert receivables["Assets:Accounts Receivable:Example Client"] == Decimal("80.00")

    tax = report.tax
    assert tax.wages == Decimal("57200.00")
    assert tax.dividends == Decimal("108.00")
    assert tax.capital_gains == Decimal("320.00")
    assert tax.employer_match == Decimal("2200.00")
    assert tax.employer_hsa == Decimal("550.00")
    assert tax.other_income == Decimal("88.00")
    assert tax.federal == Decimal("7150.00")
    assert tax.state == Decimal("2090.00")
    assert tax.city == Decimal("495.00")


def test_payable_and_receivable_segments():
    payables = ("Payable", "Payables", "Accounts Payable")
    receivables = ("Receivable", "Receivables", "Accounts Receivable")
    assert account_has_segment("Liabilities:Accounts Payable:Example Power", payables)
    assert account_has_segment("Liabilities:Payables:City Services", payables)
    assert account_has_segment("Liabilities:Payable:Rent", payables)
    assert account_has_segment("assets:accounts receivable:example client", receivables)
    assert account_has_segment("Assets:Receivables:Roommate", receivables)
    assert account_has_segment("Assets:Receivable:Invoice", receivables)
    assert not account_has_segment("Expenses:Housing:Rent", payables)
    assert not account_has_segment("Revenues:Payroll", payables)
    assert not account_has_segment("Liabilities:Accounts Payables:Nope", payables)


def test_reconciliation_names_come_from_config(journal, config):
    previous = (config.payable_accounts, config.receivable_accounts)
    config.payable_accounts = ("Vendor Bills",)
    config.receivable_accounts = ("Client Credits",)
    try:
        altered = build_report(journal, config, 2026, 11)
    finally:
        config.payable_accounts, config.receivable_accounts = previous
    assert altered.reconciliation.payables == []
    assert altered.reconciliation.receivables == []
