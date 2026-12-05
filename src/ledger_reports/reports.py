"""Monthly reports.

Account filters follow the original shell scripts:

- living expenses are ``Expenses`` except ``Expenses:Tax`` and ``Expenses:Deductions``,
  but ``Expenses:Tax:Sales`` is spending
- taxes and deductions are ``Expenses:Tax`` (except sales tax) and ``Expenses:Deductions``
- net worth is ``Assets`` plus ``Liabilities``
- cash flow is ``Revenues`` and ``Expenses``
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ledger_reports.config import Config, LoanSpec
from ledger_reports.dates import Period, month_ends_through, period_for, trailing_months
from ledger_reports.devtools import DevToolsReport, build_dev_tools
from ledger_reports.ledger import Journal, Posting, book_dollars, market_dollars
from ledger_reports.money import money
from ledger_reports.subscriptions import SubscriptionsReport, build_subscriptions

REWARD_ACCOUNTS = (
    "Assets:Bank:Discover:Cashback",
    "Assets:Bank:Huntington:Voice Points",
    "Assets:Bank:Citi:Cashback",
)


@dataclass(frozen=True)
class AccountAmount:
    account: str
    total: Decimal
    average: Decimal | None = None


@dataclass(frozen=True)
class Flow:
    rows: list[AccountAmount]
    income: Decimal
    expenses: Decimal

    @property
    def net(self) -> Decimal:
        return self.income - self.expenses


@dataclass(frozen=True)
class CashFlowReport:
    cost: Flow
    market: Flow


@dataclass(frozen=True)
class SavingsColumn:
    total: Decimal
    average: Decimal
    month: Decimal


@dataclass(frozen=True)
class SavingsReport:
    income_before_tax: SavingsColumn
    taxes_and_deductions: SavingsColumn
    income_after_tax: SavingsColumn
    living_expenses: SavingsColumn
    after_expenses: SavingsColumn
    rate_average: Decimal | None
    rate_month: Decimal | None
    rate_excluding_tax_average: Decimal | None
    rate_excluding_tax_month: Decimal | None


@dataclass(frozen=True)
class AnnualizedRow:
    account: str
    daily: Decimal
    monthly: Decimal
    annual: Decimal
    savings_required: Decimal


@dataclass(frozen=True)
class DrawdownReport:
    net_worth_market: Decimal
    net_worth_cost: Decimal
    withdrawal_rate: Decimal
    expenses_average: Decimal
    expenses_month: Decimal
    withdrawal_month: Decimal
    coverage_average: Decimal | None
    coverage_month: Decimal | None
    required_rate_average: Decimal | None
    required_rate_month: Decimal | None
    savings_required: Decimal | None
    annualized: list[AnnualizedRow]


@dataclass(frozen=True)
class NetWorthReport:
    cost_rows: list[AccountAmount]
    market_rows: list[AccountAmount]
    cost_total: Decimal
    market_total: Decimal
    unpriced: list[str]


@dataclass(frozen=True)
class BalanceSheetReport:
    cost_rows: list[AccountAmount]
    market_rows: list[AccountAmount]
    cost_total: Decimal
    market_total: Decimal


@dataclass(frozen=True)
class GasRow:
    vehicle: str
    gallons: Decimal
    cost: Decimal

    @property
    def per_gallon(self) -> Decimal | None:
        if self.gallons == 0:
            return None
        return self.cost / self.gallons


@dataclass(frozen=True)
class RewardRow:
    account: str
    amount: Decimal
    percent: Decimal | None


@dataclass(frozen=True)
class PortfolioRow:
    date: date
    account: str
    type_tag: str
    quantity: Decimal
    commodity: str
    lot_price: Decimal | None
    value: Decimal | None


@dataclass(frozen=True)
class ContributionLine:
    name: str
    amount: Decimal
    limit: Decimal | None

    @property
    def remaining(self) -> Decimal | None:
        if self.limit is None:
            return None
        return self.limit - self.amount

    @property
    def percent_of_limit(self) -> Decimal | None:
        if not self.limit:
            return None
        return self.amount / self.limit


@dataclass(frozen=True)
class ContributionsReport:
    year: int
    employee_401k: Decimal
    match_401k: Decimal
    ira: Decimal
    hsa_individual: Decimal
    hsa_company: Decimal
    lines: list[ContributionLine]


@dataclass(frozen=True)
class Position:
    account: str
    commodity: str
    shares: Decimal
    cost: Decimal | None
    market: Decimal | None
    price: Decimal | None
    price_date: date | None
    stale: bool
    gain: Decimal | None
    allocation: Decimal | None


@dataclass(frozen=True)
class PerformanceReport:
    positions: list[Position]
    by_commodity: list[Position]
    market_total: Decimal
    cost_total: Decimal


@dataclass(frozen=True)
class NetWorthPoint:
    end: date
    assets: Decimal
    liabilities: Decimal
    net: Decimal


@dataclass(frozen=True)
class TrendPoint:
    end: date
    label: str
    income: Decimal
    taxes: Decimal
    living: Decimal
    saved: Decimal
    savings_rate: Decimal | None


@dataclass(frozen=True)
class LoanReport:
    name: str
    balance: Decimal
    interest_ytd: Decimal
    interest_all: Decimal
    annual_rate: Decimal
    maturity: date
    scheduled_payment: Decimal
    remaining_interest: Decimal
    payments_left: int
    payoff_date: date | None
    recent_payment: Decimal | None
    recent_payoff_date: date | None
    projection: list[tuple[date, Decimal]]
    history: list[tuple[date, Decimal]]


@dataclass(frozen=True)
class SpendingRow:
    category: str
    amount: Decimal


@dataclass(frozen=True)
class RecurringCharge:
    payee: str
    cadence: str
    count: int
    typical: Decimal
    annualized: Decimal
    last_date: date
    last_amount: Decimal


@dataclass(frozen=True)
class ReconItem:
    date: date
    payee: str
    account: str
    amount: Decimal
    status: str


@dataclass(frozen=True)
class BalanceFlag:
    account: str
    amount: Decimal


@dataclass(frozen=True)
class ReconciliationReport:
    uncleared: list[ReconItem]
    pending: list[ReconItem]
    adjustment: list[BalanceFlag]
    unknown: list[BalanceFlag]
    payables: list[BalanceFlag]
    receivables: list[BalanceFlag]


@dataclass(frozen=True)
class TaxSummary:
    wages: Decimal
    employer_match: Decimal
    employer_hsa: Decimal
    dividends: Decimal
    capital_gains: Decimal
    other_income: Decimal
    federal: Decimal
    state: Decimal
    city: Decimal


@dataclass
class Report:
    period: Period
    cash_flow: CashFlowReport
    savings: SavingsReport
    drawdown: DrawdownReport
    net_worth: NetWorthReport
    expenses_ytd: list[AccountAmount]
    revenues_ytd: list[AccountAmount]
    balance_sheet: BalanceSheetReport
    gasoline: list[GasRow]
    rewards: list[RewardRow]
    portfolio: list[PortfolioRow]
    contributions: ContributionsReport
    performance: PerformanceReport
    net_worth_series: list[NetWorthPoint]
    trend: list[TrendPoint]
    loans: list[LoanReport]
    spending: list[SpendingRow]
    subscriptions: list[RecurringCharge]
    reconciliation: ReconciliationReport
    tax: TaxSummary
    warnings: list[str] = field(default_factory=list)
    dev_tools: DevToolsReport | None = None
    subscription_changes: SubscriptionsReport | None = None


def is_revenue(account: str) -> bool:
    return account == "Revenues" or account.startswith("Revenues:")


def is_expense(account: str) -> bool:
    return account == "Expenses" or account.startswith("Expenses:")


def is_asset(account: str) -> bool:
    return account == "Assets" or account.startswith("Assets:")


def is_liability(account: str) -> bool:
    return account == "Liabilities" or account.startswith("Liabilities:")


def is_sales_tax(account: str) -> bool:
    return account == "Expenses:Tax:Sales" or account.startswith("Expenses:Tax:Sales:")


def is_tax_or_deduction(account: str) -> bool:
    if account == "Expenses:Deductions" or account.startswith("Expenses:Deductions:"):
        return True
    if account == "Expenses:Tax" or account.startswith("Expenses:Tax:"):
        return not is_sales_tax(account)
    return False


def is_living_expense(account: str) -> bool:
    """Spending, matching ``/^Expenses:(?!Tax|Deductions)/`` plus sales tax."""
    if not is_expense(account) or account == "Expenses":
        return False
    return not is_tax_or_deduction(account)


def build_report(journal: Journal, config: Config, year: int, month: int) -> Report:
    period = period_for(year, month)
    year_begin = date(year, 1, 1)
    warnings = _price_warnings(journal, period.now, config.stale_price_days)
    net_worth = _net_worth(journal, period.end, period.now)
    return Report(
        period=period,
        cash_flow=CashFlowReport(
            cost=_flow(journal, period.begin, period.end, period.now, market=False),
            market=_flow(journal, period.begin, period.end, period.now, market=True),
        ),
        savings=_savings(journal, config, period, year_begin),
        drawdown=_drawdown(journal, config, period, year_begin, net_worth),
        net_worth=net_worth,
        expenses_ytd=_ytd_tree(journal, year_begin, period.end, period.now, month, kind="expense"),
        revenues_ytd=_ytd_tree(journal, year_begin, period.end, period.now, month, kind="revenue"),
        balance_sheet=_balance_sheet(journal, period.end, period.now),
        gasoline=_gasoline(journal, year_begin, period.end),
        rewards=_rewards(journal, period.end),
        portfolio=_portfolio(journal, period.begin, period.end),
        contributions=_contributions(journal, config, period),
        performance=_performance(journal, period.now, config.stale_price_days),
        net_worth_series=_net_worth_series(journal, period),
        trend=_trend(journal, period),
        loans=_loans(journal, config, period),
        spending=_spending(journal, period),
        subscriptions=_subscriptions(journal, period.now),
        reconciliation=_reconciliation(journal, period.end, config),
        tax=_tax_summary(journal, year_begin, period.end),
        warnings=warnings,
        dev_tools=build_dev_tools(journal, config.dev_tools_services, period),
        subscription_changes=build_subscriptions(journal.postings, config.subscriptions, period),
    )


def _real(journal: Journal, begin: date | None, end: date) -> list[Posting]:
    rows = []
    for posting in journal.postings:
        if posting.virtual or posting.date >= end:
            continue
        if begin is not None and posting.date < begin:
            continue
        rows.append(posting)
    return rows


def _amount(posting: Posting, journal: Journal, on: date, market: bool) -> Decimal | None:
    if market:
        amount, _priced = market_dollars(posting, journal.prices, on)
        return amount
    return book_dollars(posting)


def _flow(journal: Journal, begin: date, end: date, on: date, market: bool) -> Flow:
    income_parts: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    expense_parts: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for posting in _real(journal, begin, end):
        amount = _amount(posting, journal, on, market)
        if amount is None:
            continue
        if is_revenue(posting.account):
            _add_ancestors(income_parts, posting.account, -amount)
        elif is_expense(posting.account):
            _add_ancestors(expense_parts, posting.account, amount)
    rows = _rows(income_parts) + _rows(expense_parts)
    return Flow(
        rows=rows,
        income=income_parts.get("Revenues", Decimal(0)),
        expenses=expense_parts.get("Expenses", Decimal(0)),
    )


def _add_ancestors(totals: dict[str, Decimal], account: str, amount: Decimal) -> None:
    parts = account.split(":")
    for index in range(1, len(parts) + 1):
        totals[":".join(parts[:index])] += amount


def _rows(totals: dict[str, Decimal]) -> list[AccountAmount]:
    rows = []
    for account in sorted(totals):
        total = totals[account]
        if abs(total) < Decimal("0.005"):
            continue
        rows.append(AccountAmount(account, total))
    return rows


def _sum_accounts(journal: Journal, begin: date | None, end: date, on: date, predicate, market: bool) -> Decimal:
    total = Decimal(0)
    for posting in _real(journal, begin, end):
        if not predicate(posting.account):
            continue
        amount = _amount(posting, journal, on, market)
        if amount is None:
            continue
        total += amount
    return total


def _column(month_total: Decimal, ytd_total: Decimal, months: int) -> SavingsColumn:
    return SavingsColumn(total=ytd_total, average=ytd_total / Decimal(months), month=month_total)


def _savings(journal: Journal, config: Config, period: Period, year_begin: date) -> SavingsReport:
    def pair(predicate, negate: bool = False) -> tuple[Decimal, Decimal]:
        month_total = _sum_accounts(journal, period.begin, period.end, period.now, predicate, True)
        ytd_total = _sum_accounts(journal, year_begin, period.end, period.now, predicate, True)
        if negate:
            month_total = -month_total
            ytd_total = -ytd_total
        return month_total, ytd_total

    income_m, income_y = pair(is_revenue, negate=True)
    tax_m, tax_y = pair(is_tax_or_deduction)
    living_m, living_y = pair(is_living_expense)
    after_tax_m, after_tax_y = income_m - tax_m, income_y - tax_y
    saved_m, saved_y = after_tax_m - living_m, after_tax_y - living_y
    months = period.month
    return SavingsReport(
        income_before_tax=_column(income_m, income_y, months),
        taxes_and_deductions=_column(tax_m, tax_y, months),
        income_after_tax=_column(after_tax_m, after_tax_y, months),
        living_expenses=_column(living_m, living_y, months),
        after_expenses=_column(saved_m, saved_y, months),
        rate_average=_rate(saved_y, income_y),
        rate_month=_rate(saved_m, income_m),
        rate_excluding_tax_average=_rate(saved_y, after_tax_y),
        rate_excluding_tax_month=_rate(saved_m, after_tax_m),
    )


def _rate(numerator: Decimal, denominator: Decimal) -> Decimal | None:
    if denominator == 0:
        return None
    return numerator / denominator


def _drawdown(
    journal: Journal,
    config: Config,
    period: Period,
    year_begin: date,
    net_worth: NetWorthReport,
) -> DrawdownReport:
    living_m = _sum_accounts(journal, period.begin, period.end, period.now, is_living_expense, True)
    living_y = _sum_accounts(journal, year_begin, period.end, period.now, is_living_expense, True)
    average = living_y / Decimal(period.month)
    withdrawal = net_worth.market_total * config.withdrawal_rate / Decimal(12)
    annual = average * Decimal(12)
    savings_required = annual / config.withdrawal_rate if config.withdrawal_rate else None
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for posting in _real(journal, year_begin, period.end):
        if not is_living_expense(posting.account):
            continue
        amount = _amount(posting, journal, period.now, True)
        if amount is None:
            continue
        _add_ancestors(totals, posting.account, amount)
    annualized = []
    for account in sorted(totals):
        total = totals[account]
        if abs(total) < Decimal("0.005"):
            continue
        monthly = total / Decimal(period.month)
        yearly = monthly * Decimal(12)
        annualized.append(
            AnnualizedRow(
                account=account,
                daily=yearly / Decimal(365),
                monthly=monthly,
                annual=yearly,
                savings_required=yearly / config.withdrawal_rate,
            )
        )
    return DrawdownReport(
        net_worth_market=net_worth.market_total,
        net_worth_cost=net_worth.cost_total,
        withdrawal_rate=config.withdrawal_rate,
        expenses_average=average,
        expenses_month=living_m,
        withdrawal_month=withdrawal,
        coverage_average=_rate(withdrawal, average),
        coverage_month=_rate(withdrawal, living_m),
        required_rate_average=_rate(annual, net_worth.market_total),
        required_rate_month=_rate(living_m * Decimal(12), net_worth.market_total),
        savings_required=savings_required,
        annualized=annualized,
    )


def _scoped_tree(journal: Journal, end: date, on: date, market: bool, predicate) -> tuple[list[AccountAmount], Decimal]:
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for posting in _real(journal, None, end):
        if not predicate(posting.account):
            continue
        amount = _amount(posting, journal, on, market)
        if amount is None:
            continue
        _add_ancestors(totals, posting.account, amount)
    rows = _rows(totals)
    total = sum((amount for account, amount in totals.items() if ":" not in account), Decimal(0))
    return rows, total


def _net_worth(journal: Journal, end: date, on: date) -> NetWorthReport:
    def balance_sheet_accounts(account: str) -> bool:
        return is_asset(account) or is_liability(account)

    cost_rows, cost_total = _scoped_tree(journal, end, on, False, balance_sheet_accounts)
    market_rows, market_total = _scoped_tree(journal, end, on, True, balance_sheet_accounts)
    return NetWorthReport(
        cost_rows=cost_rows,
        market_rows=market_rows,
        cost_total=cost_total,
        market_total=market_total,
        unpriced=_unpriced_commodities(journal, end, on),
    )


def _unpriced_commodities(journal: Journal, end: date, on: date) -> list[str]:
    quantities: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for posting in _real(journal, None, end):
        if posting.commodity == "$":
            continue
        if not (is_asset(posting.account) or is_liability(posting.account)):
            continue
        quantities[posting.commodity] += posting.quantity
    missing = []
    for commodity, quantity in sorted(quantities.items()):
        if abs(quantity) < Decimal("0.0000001"):
            continue
        if journal.prices.price_at(commodity, on) is None:
            missing.append(commodity)
    return missing


def _price_warnings(journal: Journal, on: date, stale_days: int) -> list[str]:
    quantities: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for posting in journal.postings:
        if posting.virtual or posting.date > on or posting.commodity == "$":
            continue
        if is_asset(posting.account) or is_liability(posting.account):
            quantities[posting.commodity] += posting.quantity
    warnings = []
    cutoff = on - timedelta(days=stale_days)
    for commodity, quantity in sorted(quantities.items()):
        if abs(quantity) < Decimal("0.0000001"):
            continue
        latest = journal.prices.latest(commodity)
        if latest is None:
            warnings.append(f"{commodity} has no price; {quantity:f} units are omitted from dollar market value.")
        elif latest[0] < cutoff:
            age = (on - latest[0]).days
            warnings.append(
                f"{commodity} was last priced on {latest[0].isoformat()} ({age} days before the report date)."
            )
    return warnings


def _ytd_tree(journal: Journal, begin: date, end: date, on: date, months: int, kind: str) -> list[AccountAmount]:
    predicate = is_revenue if kind == "revenue" else is_expense
    sign = Decimal(-1) if kind == "revenue" else Decimal(1)
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for posting in _real(journal, begin, end):
        if not predicate(posting.account):
            continue
        amount = _amount(posting, journal, on, True)
        if amount is None:
            continue
        _add_ancestors(totals, posting.account, sign * amount)
    rows = []
    for account in sorted(totals):
        total = totals[account]
        if abs(total) < Decimal("0.005"):
            continue
        rows.append(AccountAmount(account, total, total / Decimal(months)))
    return rows


def _balance_sheet(journal: Journal, end: date, on: date) -> BalanceSheetReport:
    cost_rows, cost_total = _scoped_tree(journal, end, on, False, lambda _account: True)
    market_rows, market_total = _scoped_tree(journal, end, on, True, lambda _account: True)
    return BalanceSheetReport(cost_rows, market_rows, cost_total, market_total)


def _gasoline(journal: Journal, begin: date, end: date) -> list[GasRow]:
    gallons: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    cost: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for posting in _real(journal, begin, end):
        if not (posting.account == "Expenses:Auto:Gas" or posting.account.startswith("Expenses:Auto:Gas:")):
            continue
        vehicle = posting.vehicle or "(untagged)"
        if posting.commodity == "GAL":
            gallons[vehicle] += posting.quantity
        book = book_dollars(posting)
        if book is not None:
            cost[vehicle] += book
    rows = [
        GasRow(vehicle=vehicle, gallons=gallons[vehicle], cost=cost[vehicle])
        for vehicle in sorted(set(gallons) | set(cost))
    ]
    return rows


def _rewards(journal: Journal, end: date) -> list[RewardRow]:
    amounts = []
    for prefix in REWARD_ACCOUNTS:
        total = Decimal(0)
        for posting in _real(journal, None, end):
            if posting.account == prefix or posting.account.startswith(prefix + ":"):
                book = book_dollars(posting)
                if book is not None:
                    total += book
        amounts.append((prefix, total))
    grand = sum((amount for _, amount in amounts), Decimal(0))
    return [
        RewardRow(account=account, amount=amount, percent=(amount / grand) if grand else None)
        for account, amount in amounts
    ]


def _portfolio(journal: Journal, begin: date, end: date) -> list[PortfolioRow]:
    rows = []
    for posting in _real(journal, begin, end):
        if not posting.account.startswith("Assets:Portfolio"):
            continue
        rows.append(
            PortfolioRow(
                date=posting.date,
                account=posting.account,
                type_tag=posting.type_tag,
                quantity=posting.quantity,
                commodity=posting.commodity,
                lot_price=posting.lot_price,
                value=book_dollars(posting),
            )
        )
    rows.sort(key=lambda row: (row.date, row.account, row.commodity))
    return rows


def _tagged_sum(journal: Journal, begin: date, end: date, predicate) -> Decimal:
    total = Decimal(0)
    for posting in _real(journal, begin, end):
        if not predicate(posting):
            continue
        amount = book_dollars(posting)
        if amount is not None:
            total += amount
    return total


def _contributions(journal: Journal, config: Config, period: Period) -> ContributionsReport:
    begin = date(period.year, 1, 1)
    end = period.end

    def is_401k(posting: Posting) -> bool:
        return "401k" in posting.account.casefold()

    def tag_is(posting: Posting, *names: str) -> bool:
        return posting.type_tag.casefold() in {name.casefold() for name in names}

    employee = _tagged_sum(
        journal, begin, end, lambda posting: is_401k(posting) and tag_is(posting, "TRADITIONAL", "ROTH")
    )
    match = _tagged_sum(journal, begin, end, lambda posting: is_401k(posting) and tag_is(posting, "MATCH"))
    individual = _tagged_sum(
        journal,
        begin,
        end,
        lambda posting: "hsa" in posting.account.casefold() and tag_is(posting, "INDIVIDUAL"),
    )
    company = _tagged_sum(
        journal,
        begin,
        end,
        lambda posting: "hsa" in posting.account.casefold() and tag_is(posting, "COMPANY"),
    )
    ira = Decimal(0)
    prefix = f"Contributions:{period.year}:"
    for posting in journal.postings:
        if not posting.virtual or posting.date < begin or posting.date >= end:
            continue
        if posting.account.startswith(prefix) and "IRA" in posting.account:
            amount = book_dollars(posting)
            if amount is not None:
                ira += amount
    limits = config.limits_for(period.year)
    employee_limit = limits.k401_employee if limits else None
    combined_limit = limits.k401_combined if limits else None
    ira_limit = limits.ira if limits else None
    hsa_limit = limits.hsa if limits else None
    lines = [
        ContributionLine("401(k) employee", employee, employee_limit),
        ContributionLine("401(k) match", match, None),
        ContributionLine("401(k) employee and match", employee + match, combined_limit),
        ContributionLine("IRA", ira, ira_limit),
        ContributionLine("HSA individual", individual, None),
        ContributionLine("HSA company", company, None),
        ContributionLine("HSA total", individual + company, hsa_limit),
    ]
    return ContributionsReport(period.year, employee, match, ira, individual, company, lines)


def _performance(journal: Journal, on: date, stale_days: int) -> PerformanceReport:
    shares: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal(0))
    cost: dict[tuple[str, str], Decimal] = defaultdict(lambda: Decimal(0))
    cost_known: dict[tuple[str, str], bool] = defaultdict(lambda: True)
    for posting in _real(journal, None, on + timedelta(days=1)):
        if posting.commodity == "$" or not is_asset(posting.account):
            continue
        if not posting.account.startswith("Assets:Portfolio") and "HSA" not in posting.account:
            continue
        key = (posting.account, posting.commodity)
        shares[key] += posting.quantity
        book = book_dollars(posting)
        if book is None:
            cost_known[key] = False
        else:
            cost[key] += book
    cutoff = on - timedelta(days=stale_days)
    draft: list[Position] = []
    for (account, commodity), quantity in shares.items():
        if abs(quantity) < Decimal("0.0000001"):
            continue
        latest = journal.prices.latest(commodity)
        price = journal.prices.price_at(commodity, on)
        market = quantity * price if price is not None else None
        basis = cost[(account, commodity)] if cost_known[(account, commodity)] else None
        gain = market - basis if market is not None and basis is not None else None
        draft.append(
            Position(
                account=account,
                commodity=commodity,
                shares=quantity,
                cost=basis,
                market=market,
                price=price,
                price_date=latest[0] if latest else None,
                stale=latest is None or latest[0] < cutoff,
                gain=gain,
                allocation=None,
            )
        )
    market_total = sum((row.market for row in draft if row.market is not None), Decimal(0))
    cost_total = sum((row.cost for row in draft if row.cost is not None), Decimal(0))
    positions = [
        Position(
            account=row.account,
            commodity=row.commodity,
            shares=row.shares,
            cost=row.cost,
            market=row.market,
            price=row.price,
            price_date=row.price_date,
            stale=row.stale,
            gain=row.gain,
            allocation=(row.market / market_total) if row.market is not None and market_total else None,
        )
        for row in draft
    ]
    positions.sort(key=lambda row: (-(row.market or Decimal(0)), row.account, row.commodity))
    return PerformanceReport(positions, _commodity_rollups(positions), market_total, cost_total)


def _commodity_rollups(positions: list[Position]) -> list[Position]:
    grouped: dict[str, list[Position]] = defaultdict(list)
    for position in positions:
        grouped[position.commodity].append(position)
    market_total = sum((row.market for row in positions if row.market is not None), Decimal(0))
    rollups = []
    for commodity, rows in grouped.items():
        shares = sum((row.shares for row in rows), Decimal(0))
        known_cost = all(row.cost is not None for row in rows)
        basis = sum((row.cost for row in rows if row.cost is not None), Decimal(0)) if known_cost else None
        known_market = all(row.market is not None for row in rows)
        market_value = sum((row.market for row in rows if row.market is not None), Decimal(0)) if known_market else None
        gain = market_value - basis if market_value is not None and basis is not None else None
        rollups.append(
            Position(
                account="(all accounts)",
                commodity=commodity,
                shares=shares,
                cost=basis,
                market=market_value,
                price=rows[0].price,
                price_date=rows[0].price_date,
                stale=any(row.stale for row in rows),
                gain=gain,
                allocation=(market_value / market_total) if market_value is not None and market_total else None,
            )
        )
    rollups.sort(key=lambda row: (-(row.market or Decimal(0)), row.commodity))
    return rollups


def _net_worth_series(journal: Journal, period: Period) -> list[NetWorthPoint]:
    if not journal.postings:
        return []
    first = min(posting.date for posting in journal.postings)
    points = []
    for month in month_ends_through(first, period.now):
        assets = _sum_accounts(journal, None, month.end, month.now, is_asset, True)
        liabilities = _sum_accounts(journal, None, month.end, month.now, is_liability, True)
        points.append(NetWorthPoint(month.now, assets, liabilities, assets + liabilities))
    return points


def _trend(journal: Journal, period: Period) -> list[TrendPoint]:
    points = []
    for month in trailing_months(period.year, period.month, 12):
        income = -_sum_accounts(journal, month.begin, month.end, month.now, is_revenue, True)
        taxes = _sum_accounts(journal, month.begin, month.end, month.now, is_tax_or_deduction, True)
        living = _sum_accounts(journal, month.begin, month.end, month.now, is_living_expense, True)
        saved = income - taxes - living
        points.append(
            TrendPoint(
                end=month.now,
                label=month.label,
                income=income,
                taxes=taxes,
                living=living,
                saved=saved,
                savings_rate=_rate(saved, income),
            )
        )
    return points


def _months_after(start: date, until: date) -> int:
    """Calendar months strictly after ``start`` through ``until``'s month."""
    year, month = start.year, start.month + 1
    if month == 13:
        month = 1
        year += 1
    count = 0
    while (year, month) <= (until.year, until.month):
        count += 1
        month += 1
        if month == 13:
            month = 1
            year += 1
    return count


def _shift_month(start: date, count: int) -> date:
    index = start.month - 1 + count
    return date(start.year + index // 12, index % 12 + 1, 1)


def _account_balance(journal: Journal, end: date, prefix: str) -> Decimal:
    total = Decimal(0)
    for posting in _real(journal, None, end):
        if posting.account == prefix or posting.account.startswith(prefix + ":"):
            amount = book_dollars(posting)
            if amount is not None:
                total += amount
    return total



def _last_loan_activity(journal: Journal, spec: LoanSpec, end: date) -> date | None:
    latest: date | None = None
    prefixes = (spec.liability_account, spec.interest_account)
    for posting in journal.postings:
        if posting.virtual or posting.date >= end:
            continue
        if any(posting.account == prefix or posting.account.startswith(prefix + ":") for prefix in prefixes):
            if latest is None or posting.date > latest:
                latest = posting.date
    return latest


def _loans(journal: Journal, config: Config, period: Period) -> list[LoanReport]:
    return [_one_loan(journal, spec, period) for spec in config.loans]


def _one_loan(journal: Journal, spec: LoanSpec, period: Period) -> LoanReport:
    owed = -_account_balance(journal, period.end, spec.liability_account)
    year_begin = date(period.year, 1, 1)
    interest_all = _account_balance(journal, period.end, spec.interest_account)
    interest_ytd = Decimal(0)
    for posting in _real(journal, year_begin, period.end):
        if posting.account == spec.interest_account or posting.account.startswith(spec.interest_account + ":"):
            amount = book_dollars(posting)
            if amount is not None:
                interest_ytd += amount
    recent = Decimal(0)
    saw_payment = False
    for posting in _real(journal, period.begin, period.end):
        principal = posting.account == spec.liability_account or posting.account.startswith(spec.liability_account + ":")
        interest = posting.account == spec.interest_account or posting.account.startswith(spec.interest_account + ":")
        if principal or interest:
            amount = book_dollars(posting)
            if amount is not None:
                recent += amount
                saw_payment = True
    # Count remaining payments from the last actual loan activity, not the
    # calendar month-end. A mid-December report has no December payment yet,
    # so using period.now would drop a month and inflate the payment.
    anchor = _last_loan_activity(journal, spec, period.end) or period.now
    payments_left = _months_after(anchor, spec.maturity) if owed > 0 else 0
    # Date the payment schedule from the last actual activity so a mid-month
    # report does not skip the current month's still-upcoming payment and
    # push the payoff out by a month. Start the series at the current
    # balance, and never plot two balances on the same day (re-dating an
    # upcoming payment onto period.now caused a vertical hook).
    payment, remaining_interest, raw = _amortize(owed, spec.annual_rate, payments_left, anchor)
    projection: list[tuple[date, Decimal]] = []
    history = _collapse_dates(_loan_history(journal, spec, period, through=anchor))
    # Meet the projection at the last actual month-end, not at period.now
    # when that would add a same-balance point a month later and a hook.
    if history:
        join_date, _ = history[-1]
        join_balance = money(owed)
        history = history[:-1] + [(join_date, join_balance)]
    else:
        join_date, join_balance = period.now, money(owed)
    if owed > 0:
        # Space future payments one month apart so a 1-day step (Nov 30 to
        # Dec 1) cannot appear as a vertical drop on a multi-year axis.
        projection.append((join_date, join_balance))
        for index, (_, remaining) in enumerate(raw, start=1):
            projection.append((_month_end_after(join_date, index), remaining))
    projection = _collapse_dates(projection)
    payoff = projection[-1][0] if projection else None
    if payoff is not None and (payoff.year, payoff.month) == (spec.maturity.year, spec.maturity.month):
        payoff = spec.maturity
    recent_payoff = _payoff_at_payment(owed, spec.annual_rate, recent, period.now) if saw_payment and recent > 0 else None
    return LoanReport(
        name=spec.name,
        balance=owed,
        interest_ytd=interest_ytd,
        interest_all=interest_all,
        annual_rate=spec.annual_rate,
        maturity=spec.maturity,
        scheduled_payment=payment,
        remaining_interest=remaining_interest,
        payments_left=payments_left,
        payoff_date=payoff,
        recent_payment=recent if saw_payment else None,
        recent_payoff_date=recent_payoff,
        projection=projection,
        history=history,
    )




def _month_end_after(start: date, count: int) -> date:
    """The last day of the month ``count`` months after ``start``'s month."""
    index = start.month - 1 + count
    year = start.year + index // 12
    month = index % 12 + 1
    return date(year, month, calendar.monthrange(year, month)[1])


def _collapse_dates(points: list[tuple[date, Decimal]]) -> list[tuple[date, Decimal]]:
    """Keep one balance per date, the last (end-of-day) value, in date order."""
    by_date: dict[date, Decimal] = {}
    for when, amount in points:
        by_date[when] = amount
    return sorted(by_date.items())


def _loan_history(journal: Journal, spec: LoanSpec, period: Period, through: date) -> list[tuple[date, Decimal]]:
    """Month-end ledger balances from the first posting through ``through``.

    ``through`` is the last loan activity (or the report date). Ending at the
    report month-end when no payment has posted yet would add a flat segment
    and a hook at the join with the projection.
    """
    prefix = spec.liability_account
    started: date | None = None
    for posting in journal.postings:
        if posting.virtual or posting.date >= period.end:
            continue
        if posting.account == prefix or posting.account.startswith(prefix + ":"):
            if started is None or posting.date < started:
                started = posting.date
    if started is None:
        return []
    points: list[tuple[date, Decimal]] = []
    for month in month_ends_through(started, through):
        points.append((month.now, money(-_account_balance(journal, month.end, prefix))))
    return points


def _amortize(balance: Decimal, annual_rate: Decimal, payments: int, as_of: date):
    if balance <= 0 or payments <= 0:
        return Decimal(0), Decimal(0), []
    monthly = annual_rate / Decimal(12)
    if monthly == 0:
        payment = money(balance / Decimal(payments))
    else:
        factor = (1 + monthly) ** payments
        payment = money(balance * monthly * factor / (factor - 1))
    remaining = balance
    interest_total = Decimal(0)
    projection: list[tuple[date, Decimal]] = []
    for index in range(1, payments + 1):
        month_interest = money(remaining * monthly)
        principal = payment - month_interest
        if index == payments or principal > remaining:
            principal = remaining
            month_interest = money(remaining * monthly)
        remaining = money(remaining - principal)
        interest_total += month_interest
        projection.append((_shift_month(as_of, index), remaining))
        if remaining <= 0:
            break
    return payment, interest_total, projection


def _payoff_at_payment(balance: Decimal, annual_rate: Decimal, payment: Decimal, as_of: date) -> date | None:
    monthly = annual_rate / Decimal(12)
    remaining = balance
    for index in range(1, 601):
        month_interest = money(remaining * monthly)
        if payment <= month_interest:
            return None
        remaining = money(remaining - (payment - month_interest))
        if remaining <= 0:
            return _shift_month(as_of, index)
    return None


def _spending_category(account: str) -> str:
    parts = account.split(":")
    if len(parts) >= 3 and parts[1] == "Tax" and parts[2] == "Sales":
        return "Sales tax"
    if len(parts) > 1:
        return parts[1]
    return account


def _spending(journal: Journal, period: Period) -> list[SpendingRow]:
    window = trailing_months(period.year, period.month, 12)
    begin = window[0].begin
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for posting in _real(journal, begin, period.end):
        if not is_living_expense(posting.account):
            continue
        amount = book_dollars(posting)
        if amount is None:
            continue
        totals[_spending_category(posting.account)] += amount
    rows = [SpendingRow(category, amount) for category, amount in totals.items() if abs(amount) >= Decimal("0.005")]
    rows.sort(key=lambda row: -row.amount)
    return rows


def _subscriptions(journal: Journal, on: date) -> list[RecurringCharge]:
    by_payee: dict[str, dict[date, Decimal]] = defaultdict(lambda: defaultdict(lambda: Decimal(0)))
    labels: dict[str, str] = {}
    for posting in _real(journal, None, on + timedelta(days=1)):
        if not is_living_expense(posting.account) or not posting.payee:
            continue
        amount = book_dollars(posting)
        if amount is None:
            continue
        key = posting.payee.casefold()
        labels.setdefault(key, posting.payee)
        by_payee[key][posting.date] += amount
    found: list[RecurringCharge] = []
    for key, dated in by_payee.items():
        charges = sorted(dated.items())
        for cluster in _cluster_charges(charges):
            cadence = _cadence([item[0] for item in cluster])
            if cadence is None:
                continue
            name, per_year = cadence
            amounts = [item[1] for item in cluster]
            typical = _median(amounts)
            last_date, last_amount = max(cluster, key=lambda item: item[0])
            found.append(
                RecurringCharge(
                    payee=labels[key],
                    cadence=name,
                    count=len(cluster),
                    typical=typical,
                    annualized=typical * per_year,
                    last_date=last_date,
                    last_amount=last_amount,
                )
            )
    found.sort(key=lambda row: (-row.annualized, row.payee))
    return found


def _median(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def _cluster_charges(charges: list[tuple[date, Decimal]]) -> list[list[tuple[date, Decimal]]]:
    groups: list[list[tuple[date, Decimal]]] = []
    for charge in sorted(charges, key=lambda item: item[1]):
        placed = False
        for group in groups:
            typical = _median([item[1] for item in group])
            tolerance = max(Decimal("0.50"), abs(typical) * Decimal("0.05"))
            if abs(charge[1] - typical) <= tolerance:
                group.append(charge)
                placed = True
                break
        if not placed:
            groups.append([charge])
    return groups


def _cadence(dates: list[date]) -> tuple[str, Decimal] | None:
    if len(dates) < 3:
        return None
    ordered = sorted(dates)
    gaps = sorted((later - earlier).days for earlier, later in zip(ordered, ordered[1:]))
    median_gap = gaps[len(gaps) // 2]
    if 6 <= median_gap <= 8:
        return "weekly", Decimal(52)
    if 25 <= median_gap <= 35:
        return "monthly", Decimal(12)
    if 80 <= median_gap <= 100:
        return "quarterly", Decimal(4)
    if 350 <= median_gap <= 380:
        return "yearly", Decimal(1)
    return None


def account_has_segment(account: str, names: tuple[str, ...]) -> bool:
    """True when any colon-separated account segment equals one of ``names``."""
    segments = {part.strip().casefold() for part in account.split(":") if part.strip()}
    return any(name.strip().casefold() in segments for name in names)


def _reconciliation(journal: Journal, end: date, config: Config) -> ReconciliationReport:
    uncleared = []
    pending = []
    for posting in _real(journal, None, end):
        amount = book_dollars(posting)
        if amount is None:
            amount = posting.quantity
        item = ReconItem(posting.date, posting.payee, posting.account, amount, "pending" if posting.pending else "uncleared")
        if posting.pending:
            pending.append(item)
        elif posting.uncleared:
            uncleared.append(item)
    return ReconciliationReport(
        uncleared=uncleared,
        pending=pending,
        adjustment=_nonzero_balances(journal, end, lambda account: account == "Equity:Adjustment" or account.startswith("Equity:Adjustment:")),
        unknown=_nonzero_balances(
            journal,
            end,
            lambda account: "unknown" in account.casefold() or "uncategorized" in account.casefold(),
        ),
        payables=_nonzero_balances(
            journal, end, lambda account: account_has_segment(account, config.payable_accounts)
        ),
        receivables=_nonzero_balances(
            journal, end, lambda account: account_has_segment(account, config.receivable_accounts)
        ),
    )


def _nonzero_balances(journal: Journal, end: date, predicate) -> list[BalanceFlag]:
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for posting in _real(journal, None, end):
        if not predicate(posting.account):
            continue
        amount = book_dollars(posting)
        if amount is None:
            continue
        totals[posting.account] += amount
    flags = [BalanceFlag(account, amount) for account, amount in sorted(totals.items()) if abs(amount) >= Decimal("0.005")]
    return flags


def _income_bucket(account: str) -> str:
    folded = account.casefold()
    if "salary" in folded or "wage" in folded:
        return "wages"
    if "dividend" in folded:
        return "dividends"
    if "capital gain" in folded:
        return "capital_gains"
    if "employer match" in folded:
        return "employer_match"
    if "employer hsa" in folded:
        return "employer_hsa"
    return "other_income"


def _tax_summary(journal: Journal, begin: date, end: date) -> TaxSummary:
    buckets = defaultdict(lambda: Decimal(0))
    federal = state = city = Decimal(0)
    for posting in _real(journal, begin, end):
        if is_revenue(posting.account):
            amount = book_dollars(posting)
            if amount is not None:
                buckets[_income_bucket(posting.account)] += -amount
        elif posting.account == "Expenses:Tax:Federal" or posting.account.startswith("Expenses:Tax:Federal:"):
            federal += book_dollars(posting) or Decimal(0)
        elif posting.account == "Expenses:Tax:State" or posting.account.startswith("Expenses:Tax:State:"):
            state += book_dollars(posting) or Decimal(0)
        elif posting.account == "Expenses:Tax:City" or posting.account.startswith("Expenses:Tax:City:"):
            city += book_dollars(posting) or Decimal(0)
    return TaxSummary(
        wages=buckets["wages"],
        employer_match=buckets["employer_match"],
        employer_hsa=buckets["employer_hsa"],
        dividends=buckets["dividends"],
        capital_gains=buckets["capital_gains"],
        other_income=buckets["other_income"],
        federal=federal,
        state=state,
        city=city,
    )
