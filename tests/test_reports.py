"""Reports against the fictional fixture journal."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from ledger_reports.dates import period_for
from ledger_reports.ledger import book_dollars
from ledger_reports.money import money
from ledger_reports.reports import build_report, is_living_expense, is_tax_or_deduction

CENT = Decimal("0.01")


def _loan_interest(year: int, month: int) -> Decimal:
    """Independent amortization of the fixture's fictional car loan."""
    balance = Decimal("12000.00")
    rate = Decimal("0.0654") / Decimal(12)
    payment = Decimal("210.00")
    cursor = (2025, 1)
    interest = Decimal(0)
    while cursor <= (year, month):
        interest = (balance * rate).quantize(CENT, rounding=ROUND_HALF_UP)
        balance = (balance - (payment - interest)).quantize(CENT, rounding=ROUND_HALF_UP)
        y, m = cursor
        m += 1
        if m == 13:
            y += 1
            m = 1
        cursor = (y, m)
    return interest


def test_fixture_uses_lot_costs_virtual_accounts_and_tags(journal):
    lots = [
        posting
        for posting in journal.postings
        if posting.commodity == "VTSAX" and posting.account.endswith("Brokerage") and posting.quantity == Decimal(40)
    ]
    assert lots
    assert lots[0].lot_price == Decimal("80")
    assert book_dollars(lots[0]) == Decimal("3200")

    virtual = [
        posting
        for posting in journal.postings
        if posting.virtual and posting.account == "Contributions:2026:Vanguard:Traditional IRA"
    ]
    assert sum(book_dollars(posting) or 0 for posting in virtual) == Decimal("350")
    roth = [
        posting
        for posting in journal.postings
        if posting.virtual and posting.account == "Contributions:2026:Vanguard:Roth IRA"
    ]
    assert sum(book_dollars(posting) or 0 for posting in roth) == Decimal("700")

    traditional = [posting for posting in journal.postings if posting.type_tag == "TRADITIONAL" and not posting.virtual]
    assert len(traditional) == 23
    assert any(posting.type_tag == "MATCH" for posting in journal.postings)
    assert any(posting.type_tag == "INDIVIDUAL" for posting in journal.postings)
    assert any(posting.type_tag == "COMPANY" for posting in journal.postings)

    counters = [posting for posting in journal.postings if posting.account == "Virtual:Subscriptions:Count"]
    subscription_expenses = [
        posting
        for posting in journal.postings
        if posting.account.startswith("Expenses:Subscriptions:") and not posting.virtual
    ]
    assert counters and len(counters) == len(subscription_expenses)

    assert any(posting.date == date(2024, 2, 29) for posting in journal.postings)
    assert journal.prices.price_at("VTSAX", date(2026, 11, 30)) == Decimal("110.00")
    assert journal.prices.price_at("ZZZZ", date(2026, 11, 30)) is None


def test_books_balance_at_cost(journal):
    total = Decimal(0)
    for posting in journal.postings:
        if posting.virtual:
            continue
        amount = book_dollars(posting)
        if amount is not None:
            total += amount
    assert money(total) == Decimal("0.00")


def test_november_cash_flow_savings_and_drawdown(report):
    interest = _loan_interest(2026, 11)
    gas = Decimal(12) * Decimal("3.70")
    living = (
        Decimal("1500")
        + Decimal("400")
        + Decimal("90")
        + gas
        + Decimal("15.99")
        + Decimal("10.99")
        + Decimal("6.99")
        + Decimal("20")
        + Decimal("1.60")
        + interest
    )
    income = Decimal("5200") + Decimal("200") + Decimal("50") + Decimal("8")
    taxes = Decimal("650") + Decimal("190") + Decimal("45") + Decimal("150")
    saved = income - taxes - living

    assert money(report.cash_flow.market.income) == money(income)
    assert money(report.cash_flow.market.expenses) == money(taxes + living)
    assert money(report.savings.living_expenses.month) == money(living)
    assert money(report.savings.income_before_tax.month) == money(income)
    assert money(report.savings.after_expenses.month) == money(saved)
    assert report.savings.rate_month == saved / income

    cost_gas = Decimal(12) * Decimal("3.40")
    assert money(report.cash_flow.cost.expenses) == money(taxes + living - gas + cost_gas)
    assert report.cash_flow.market.expenses != report.cash_flow.cost.expenses

    withdrawal = report.net_worth.market_total * Decimal("0.0385") / Decimal(12)
    assert report.drawdown.withdrawal_month == withdrawal
    assert report.drawdown.withdrawal_rate == Decimal("0.0385")


def test_net_worth_matches_ledger_exchange(report):
    # Dollar totals from `ledger bal -X $` and `ledger bal -B` on this fixture,
    # ignoring the unpriced 2 ZZZZ.
    assert money(report.net_worth.market_total) == Decimal("66171.33")
    assert money(report.net_worth.cost_total) == Decimal("59483.33")
    assert report.net_worth.market_total > report.net_worth.cost_total
    assert report.net_worth.unpriced == ["ZZZZ"]
    assert any("ANCFX" in warning for warning in report.warnings)
    assert any("ZZZZ" in warning for warning in report.warnings)


def test_ytd_gasoline_rewards_and_balance_sheet(report):
    by_vehicle = {row.vehicle: row for row in report.gasoline}
    assert money(by_vehicle["ExampleCar"].gallons) == Decimal("132")
    assert money(by_vehicle["ExampleCar"].cost) == Decimal("448.80")
    assert money(by_vehicle["ExampleTruck"].gallons) == Decimal("24")
    assert by_vehicle["ExampleCar"].per_gallon == Decimal("3.40")

    rewards = {row.account: row.amount for row in report.rewards}
    assert rewards["Assets:Bank:Discover:Cashback"] == Decimal("140")
    assert rewards["Assets:Bank:Huntington:Voice Points"] == Decimal("86")
    assert rewards["Assets:Bank:Citi:Cashback"] == Decimal("38")
    assert sum(row.percent for row in report.rewards) == 1

    assert money(report.balance_sheet.cost_total) == Decimal("0.00")
    salary = next(row for row in report.revenues_ytd if row.account == "Revenues:Salary")
    assert money(salary.total) == Decimal("57200.00")
    assert money(salary.average) == money(Decimal("57200") / Decimal(11))
    assert any(row.account == "Expenses:Food:Groceries" for row in report.expenses_ytd)


def test_account_filters_match_the_shell_scripts():
    assert is_living_expense("Expenses:Food:Groceries")
    assert is_living_expense("Expenses:Tax:Sales")
    assert not is_living_expense("Expenses:Tax:Federal")
    assert not is_living_expense("Expenses:Deductions:Health Insurance")
    assert is_tax_or_deduction("Expenses:Tax:Federal")
    assert is_tax_or_deduction("Expenses:Deductions:Health Insurance")
    assert not is_tax_or_deduction("Expenses:Tax:Sales")


def test_withdrawal_rate_comes_from_config(journal, config):
    config.withdrawal_rate = Decimal("0.05")
    try:
        altered = build_report(journal, config, 2026, 11)
    finally:
        config.withdrawal_rate = Decimal("0.0385")
    assert altered.drawdown.withdrawal_rate == Decimal("0.05")
    assert altered.drawdown.withdrawal_month == altered.net_worth.market_total * Decimal("0.05") / Decimal(12)


def test_portfolio_register_includes_the_november_contribution(report):
    assert report.portfolio
    assert any(row.type_tag == "TRADITIONAL" and row.date == date(2026, 11, 15) for row in report.portfolio)
    assert period_for(2026, 11).label == "November 2026"
