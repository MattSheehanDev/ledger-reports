"""Monthly reports.

Account filters follow the original shell scripts:

- living expenses are ``Expenses`` except ``Expenses:Tax`` and ``Expenses:Deductions``,
  but ``Expenses:Tax:Sales`` is spending
- taxes and deductions are ``Expenses:Tax`` (except sales tax) and ``Expenses:Deductions``
- net worth is ``Assets`` plus ``Liabilities``
- cash flow is ``Revenues`` and ``Expenses``
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ledger_reports.config import Config
from ledger_reports.dates import Period, period_for
from ledger_reports.ledger import Journal, Posting, book_dollars, market_dollars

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
    warnings: list[str] = field(default_factory=list)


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
        warnings=warnings,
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
