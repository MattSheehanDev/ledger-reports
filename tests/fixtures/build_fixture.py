#!/usr/bin/env python3
"""Write the fictional fixture journal and price database.

The people, payees, account balances, and amounts in the output are invented.
Regenerate with ``python tests/fixtures/build_fixture.py``. Do not point this
script at a real journal.
"""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
CENT = Decimal("0.01")
PENNY = Decimal("0.01")

LOAN_START = Decimal("12000.00")
LOAN_PAYMENT = Decimal("210.00")
LOAN_RATE = Decimal("0.0654")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _qty(quantity: Decimal) -> str:
    text = format(quantity, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def loan_schedule(until: tuple[int, int]) -> list[tuple[int, int, Decimal, Decimal, Decimal]]:
    """Principal and interest for each month from 2025-01 through ``until``."""
    balance = LOAN_START
    monthly = LOAN_RATE / Decimal(12)
    rows = []
    year, month = 2025, 1
    while (year, month) <= until:
        interest = money(balance * monthly)
        principal = money(LOAN_PAYMENT - interest)
        balance = money(balance - principal)
        rows.append((year, month, interest, principal, balance))
        month += 1
        if month == 13:
            month = 1
            year += 1
    return rows


def lerp(start: Decimal, end: Decimal, index: int, steps: int) -> Decimal:
    if steps <= 1:
        return money(end)
    value = start + (end - start) * Decimal(index) / Decimal(steps - 1)
    return money(value)


class Txn:
    def __init__(self, when: date, payee: str, state: str = "*"):
        self.when = when
        self.payee = payee
        self.state = state
        self.lines: list[str] = []
        self.dollars = Decimal("0.00")

    def posting(
        self,
        account: str,
        amount: str,
        *,
        dollars: Decimal = Decimal("0.00"),
        tag: str | None = None,
        virtual: bool = False,
        count_dollars: bool = True,
    ) -> None:
        name = f"({account})" if virtual else account
        # Two spaces are required so account names that contain spaces still parse.
        self.lines.append(f"    {name}  {amount}")
        if tag:
            self.lines.append(f"        ; {tag}")
        if count_dollars and not virtual:
            self.dollars = money(self.dollars + dollars)

    def dollars_posting(self, account: str, amount: Decimal, *, tag: str | None = None, virtual: bool = False) -> None:
        rendered = f"${amount:,.2f}".replace("$-", "-$")
        # Ledger accepts $-1,234.56. Keep the sign against the symbol.
        if amount < 0:
            rendered = f"$-{abs(amount):.2f}"
        else:
            rendered = f"${amount:.2f}"
        self.posting(account, rendered, dollars=amount, tag=tag, virtual=virtual, count_dollars=not virtual)

    def lot(self, account: str, quantity: Decimal, commodity: str, price: Decimal, *, tag: str | None = None) -> None:
        cost = money(quantity * price)
        unit = f"{price:,.2f}"
        self.posting(account, f"{_qty(quantity)} {commodity} {{${unit}}}", dollars=cost, tag=tag)

    def residual(self, account: str = "Assets:Bank:Checking") -> None:
        gap = money(-self.dollars)
        if gap == 0:
            return
        self.dollars_posting(account, gap)

    def render(self) -> str:
        if self.dollars != 0:
            raise SystemExit(f"Unbalanced {self.when} {self.payee}: {self.dollars}")
        flag = f"{self.state} " if self.state else ""
        head = f"{self.when:%Y/%m/%d} {flag}{self.payee}".rstrip()
        return head + "\n" + "\n".join(self.lines)


def month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def iter_months(start: tuple[int, int], end: tuple[int, int]):
    year, month = start
    while (year, month) <= end:
        yield year, month
        month += 1
        if month == 13:
            month = 1
            year += 1


def k401_destination(year: int, month: int) -> tuple[str, str, Decimal]:
    """Return account, commodity, per-unit lot price.

    ANCFX purchases stop after June 2026 so that commodity's price goes stale.
    """
    if (year, month) > (2026, 6) or month % 2 == 1:
        return "Assets:Portfolio:American Funds:401k", "AWSHX", Decimal("50.00")
    return "Assets:Portfolio:John Hancock:401k", "ANCFX", Decimal("40.00")


def build() -> tuple[str, str]:
    transactions: list[Txn] = []
    loan = {(y, m): (interest, principal) for y, m, interest, principal, _ in loan_schedule((2026, 11))}

    # Ledger balances one {$unit} lot per transaction. Each opening lot is its own
    # transaction so the per-unit cost is what offsets the equity posting.
    opening = Txn(date(2024, 1, 1), "Opening balances")
    opening.dollars_posting("Assets:Bank:Checking", Decimal("12000.00"))
    opening.dollars_posting("Assets:Bank:Discover:Cashback", Decimal("25.00"))
    opening.dollars_posting("Assets:Bank:Huntington:Voice Points", Decimal("40.00"))
    opening.dollars_posting("Assets:Bank:Citi:Cashback", Decimal("15.00"))
    opening.dollars_posting("Liabilities:Car Loan:Honda", Decimal("-12000.00"))
    opening.residual("Equity:Opening Balances")
    transactions.append(opening)
    for account, qty, symbol, unit in (
        ("Assets:Portfolio:Vanguard:Brokerage", Decimal(40), "VTSAX", Decimal("80.00")),
        ("Assets:Portfolio:Vanguard:Brokerage", Decimal(10), "AAPL", Decimal("100.00")),
        ("Assets:Portfolio:American Funds:401k", Decimal(20), "AWSHX", Decimal("50.00")),
        ("Assets:Portfolio:John Hancock:401k", Decimal(10), "ANCFX", Decimal("40.00")),
        ("Assets:Portfolio:Vanguard:Roth IRA", Decimal(15), "FXAIX", Decimal("70.00")),
        ("Assets:HSA:Fidelity", Decimal(10), "CAIBX", Decimal("25.00")),
    ):
        lot = Txn(date(2024, 1, 1), f"Opening {symbol}")
        lot.lot(account, qty, symbol, unit)
        lot.residual("Equity:Opening Balances")
        transactions.append(lot)

    coffee = Txn(date(2024, 2, 29), "Leap day coffee")
    coffee.dollars_posting("Expenses:Food:Coffee", Decimal("3.00"))
    coffee.residual()
    transactions.append(coffee)

    for year, month in iter_months((2025, 1), (2026, 11)):
        account, symbol, unit = k401_destination(year, month)
        employee_shares = Decimal("400.00") / unit
        match_shares = Decimal("200.00") / unit

        pay = Txn(date(year, month, 15), "Example Payroll")
        pay.dollars_posting("Revenues:Salary", Decimal("-5200.00"))
        pay.dollars_posting("Expenses:Tax:Federal", Decimal("650.00"))
        pay.dollars_posting("Expenses:Tax:State", Decimal("190.00"))
        pay.dollars_posting("Expenses:Tax:City", Decimal("45.00"))
        pay.dollars_posting("Expenses:Deductions:Health Insurance", Decimal("150.00"))
        pay.lot(account, employee_shares, symbol, unit, tag="TYPE: TRADITIONAL")
        pay.dollars_posting(
            f"Contributions:{year}:{account.split(':')[2]}:401k:Traditional",
            Decimal("400.00"),
            virtual=True,
        )
        pay.residual()
        transactions.append(pay)

        hsa_employee = Txn(date(year, month, 16), "Example Payroll HSA employee")
        hsa_employee.lot("Assets:HSA:Fidelity", Decimal(4), "CAIBX", Decimal("25.00"), tag="TYPE: INDIVIDUAL")
        hsa_employee.dollars_posting(
            f"Contributions:{year}:Fidelity:HSA:Individual",
            Decimal("100.00"),
            virtual=True,
        )
        hsa_employee.residual()
        transactions.append(hsa_employee)

        match = Txn(date(year, month, 15), "Example Payroll match")
        match.dollars_posting("Revenues:Employer Match", Decimal("-200.00"))
        match.lot(account, match_shares, symbol, unit, tag="TYPE: MATCH")
        match.dollars_posting(
            f"Contributions:{year}:{account.split(':')[2]}:401k:Match",
            Decimal("200.00"),
            virtual=True,
        )
        match.residual()
        transactions.append(match)

        hsa = Txn(date(year, month, 16), "Example Payroll HSA")
        hsa.dollars_posting("Revenues:Employer HSA", Decimal("-50.00"))
        hsa.lot("Assets:HSA:Fidelity", Decimal(2), "CAIBX", Decimal("25.00"), tag="TYPE: COMPANY")
        hsa.dollars_posting(f"Contributions:{year}:Fidelity:HSA:Company", Decimal("50.00"), virtual=True)
        hsa.residual()
        transactions.append(hsa)

        rent = Txn(date(year, month, 1), "Northwind Apartments")
        rent.dollars_posting("Expenses:Housing:Rent", Decimal("1500.00"))
        rent.residual()
        transactions.append(rent)

        grocery_state = "" if (year, month) == (2026, 11) else "*"
        groceries = Txn(date(year, month, 18), "Example Grocery", grocery_state)
        groceries.dollars_posting("Expenses:Food:Groceries", Decimal("400.00"))
        groceries.residual()
        transactions.append(groceries)

        utility_state = "!" if (year, month) == (2026, 11) else "*"
        utilities = Txn(date(year, month, 3), "Northwind Power", utility_state)
        utilities.dollars_posting("Expenses:Housing:Utilities", Decimal("90.00"))
        utilities.residual()
        transactions.append(utilities)

        gas = Txn(date(year, month, 8), "Example Fuel")
        gas.lot("Expenses:Auto:Gas", Decimal(12), "GAL", Decimal("3.40"), tag="VEHICLE: ExampleCar")
        gas.residual()
        transactions.append(gas)
        if month % 3 == 0:
            truck = Txn(date(year, month, 9), "Example Fuel")
            truck.lot("Expenses:Auto:Gas", Decimal(8), "GAL", Decimal("3.40"), tag="VEHICLE: ExampleTruck")
            truck.residual()
            transactions.append(truck)

        for day, payee, account, amount in (
            (5, "StreamCo", "Expenses:Subscriptions:StreamCo", Decimal("15.99")),
            (7, "TuneBox", "Expenses:Subscriptions:TuneBox", Decimal("10.99")),
            (9, "CloudBox", "Expenses:Subscriptions:CloudBox", Decimal("6.99")),
        ):
            sub = Txn(date(year, month, day), payee)
            sub.dollars_posting(account, amount)
            sub.residual()
            transactions.append(sub)

        hardware = Txn(date(year, month, 12), "Example Hardware")
        hardware.dollars_posting("Expenses:Household:Supplies", Decimal("20.00"))
        hardware.dollars_posting("Expenses:Tax:Sales", Decimal("1.60"))
        hardware.residual()
        transactions.append(hardware)

        interest, principal = loan[(year, month)]
        car = Txn(date(year, month, 15), "Fictional Motors")
        car.dollars_posting("Liabilities:Car Loan:Honda", principal)
        car.dollars_posting("Expenses:Auto:Interest", interest)
        car.dollars_posting("Assets:Bank:Checking", money(-(principal + interest)))
        transactions.append(car)

        rewards = Txn(date(year, month, 20), "Example Card Rewards")
        rewards.dollars_posting("Assets:Bank:Discover:Cashback", Decimal("5.00"))
        rewards.dollars_posting("Assets:Bank:Huntington:Voice Points", Decimal("2.00"))
        rewards.dollars_posting("Assets:Bank:Citi:Cashback", Decimal("1.00"))
        rewards.residual("Revenues:Credit Card Rewards")
        transactions.append(rewards)

        if month in (3, 6, 9, 12):
            buy = Txn(date(year, month, 21), "Example Broker")
            buy.lot("Assets:Portfolio:Vanguard:Brokerage", Decimal(2), "VTSAX", Decimal("90.00"), tag="TYPE: BUY")
            buy.residual()
            transactions.append(buy)
            dividend = Txn(date(year, month, 22), "Example Broker dividend")
            dividend.dollars_posting("Revenues:Dividends:Taxable", Decimal("-36.00"))
            dividend.residual()
            transactions.append(dividend)

        if (year, month) == (2025, 4):
            ira = Txn(date(2025, 4, 10), "Example Broker IRA")
            ira.lot("Assets:Portfolio:Vanguard:Roth IRA", Decimal(10), "FXAIX", Decimal("70.00"), tag="TYPE: BUY")
            ira.dollars_posting("Contributions:2025:Vanguard:Roth IRA", Decimal("700.00"), virtual=True)
            ira.residual()
            transactions.append(ira)

        if (year, month) == (2026, 4):
            roth = Txn(date(2026, 4, 10), "Example Broker IRA")
            roth.lot("Assets:Portfolio:Vanguard:Roth IRA", Decimal(10), "FXAIX", Decimal("70.00"), tag="TYPE: BUY")
            roth.dollars_posting("Contributions:2026:Vanguard:Roth IRA", Decimal("700.00"), virtual=True)
            roth.residual()
            transactions.append(roth)
            trad = Txn(date(2026, 4, 11), "Example Broker IRA")
            trad.lot(
                "Assets:Portfolio:Vanguard:Traditional IRA",
                Decimal(5),
                "FXAIX",
                Decimal("70.00"),
                tag="TYPE: BUY",
            )
            trad.dollars_posting("Contributions:2026:Vanguard:Traditional IRA", Decimal("350.00"), virtual=True)
            trad.residual()
            transactions.append(trad)

    sale = Txn(date(2026, 9, 15), "Example Broker")
    sale.lot("Assets:Portfolio:Vanguard:Brokerage", Decimal(-4), "AAPL", Decimal("100.00"), tag="TYPE: SELL")
    sale.dollars_posting("Revenues:Capital Gains", Decimal("-320.00"))
    sale.dollars_posting("Assets:Bank:Checking", Decimal("720.00"))
    transactions.append(sale)

    gift = Txn(date(2026, 5, 2), "Unpriced example shares")
    gift.posting("Assets:Portfolio:Vanguard:Brokerage", "2 ZZZZ")
    gift.posting("Equity:Gifts", "-2 ZZZZ")
    transactions.append(gift)

    mystery = Txn(date(2026, 7, 4), "Mystery charge")
    mystery.dollars_posting("Expenses:Unknown:Misc", Decimal("12.00"))
    mystery.residual()
    transactions.append(mystery)

    adjust = Txn(date(2026, 6, 15), "Penny adjustment")
    adjust.dollars_posting("Assets:Bank:Checking", Decimal("1.23"))
    adjust.residual("Equity:Adjustment")
    transactions.append(adjust)

    spot = Txn(date(2026, 8, 1), "Spot the roommate")
    spot.dollars_posting("Assets:Receivables:Roommate", Decimal("40.00"))
    spot.residual()
    transactions.append(spot)

    payable = Txn(date(2026, 10, 2), "City of Example")
    payable.dollars_posting("Expenses:Housing:City Services", Decimal("60.00"))
    payable.dollars_posting("Liabilities:Payables:City Services", Decimal("-60.00"))
    transactions.append(payable)

    # Dated in 2024 so they stay out of the 2026 tax, savings, and trailing-spend
    # figures, while still open on the November 2026 reconciliation.
    power = Txn(date(2024, 3, 1), "Example Power")
    power.dollars_posting("Expenses:Bills:Example Power", Decimal("75.00"))
    power.dollars_posting("Liabilities:Accounts Payable:Example Power", Decimal("-75.00"))
    transactions.append(power)

    client = Txn(date(2024, 3, 2), "Example Client")
    client.dollars_posting("Assets:Accounts Receivable:Example Client", Decimal("80.00"))
    client.dollars_posting("Revenues:Example Work", Decimal("-80.00"))
    transactions.append(client)

    bike = Txn(date(2026, 5, 20), "Bike Shop")
    bike.dollars_posting("Expenses:Leisure:Bike", Decimal("250.00"))
    bike.residual()
    transactions.append(bike)

    transactions.sort(key=lambda txn: (txn.when, txn.payee))

    journal = """\
; FICTIONAL FIXTURE
; Invented journal for tests and the sample dashboard.
; Names, payees, and amounts are not real financial data.
; Do not replace this file with a personal journal.
; prices.ledger is intentionally not included; pass it with --price-db.
;
; Generated by tests/fixtures/build_fixture.py

commodity $
    note Fictional dollar
    format $1,000.00
    nomarket

commodity VTSAX
commodity AAPL
commodity AWSHX
commodity ANCFX
commodity CAIBX
commodity FXAIX
commodity ZZZZ
commodity GAL
commodity SUB

; Automated posting so a subscription expense also increments a virtual counter.
= /^Expenses:Subscriptions/
    (Virtual:Subscriptions:Count)                    1 SUB
    (Virtual:Subscriptions:Offset)                  -1 SUB

"""
    journal += "\n\n".join(txn.render() for txn in transactions) + "\n"

    series = {
        "VTSAX": (Decimal("80.00"), Decimal("110.00")),
        "AAPL": (Decimal("100.00"), Decimal("180.00")),
        "AWSHX": (Decimal("50.00"), Decimal("62.00")),
        "FXAIX": (Decimal("70.00"), Decimal("88.00")),
        "CAIBX": (Decimal("25.00"), Decimal("29.00")),
        "GAL": (Decimal("3.20"), Decimal("3.70")),
    }
    months = list(iter_months((2025, 1), (2026, 11)))
    ancfx_months = list(iter_months((2025, 1), (2026, 6)))
    lines = [
        "; FICTIONAL FIXTURE prices. Not a real price database.",
        "; This file is not included from journal.ledger.",
        "; Generated by tests/fixtures/build_fixture.py",
        "",
    ]
    for symbol, (start, _end) in series.items():
        lines.append(f"P 2024/01/01 {symbol} ${start:,.2f}")
    lines.append("P 2024/01/01 ANCFX $40.00")
    for index, (year, month) in enumerate(months):
        stamp = month_end(year, month)
        for symbol, (start, end) in series.items():
            price = lerp(start, end, index, len(months))
            lines.append(f"P {stamp:%Y/%m/%d} {symbol} ${price:,.2f}")
    for index, (year, month) in enumerate(ancfx_months):
        stamp = month_end(year, month)
        price = lerp(Decimal("40.00"), Decimal("48.00"), index, len(ancfx_months))
        lines.append(f"P {stamp:%Y/%m/%d} ANCFX ${price:,.2f}")
    lines.append("")
    return journal, "\n".join(lines)


def main() -> None:
    journal, prices = build()
    (HERE / "journal.ledger").write_text(journal, encoding="utf-8")
    (HERE / "prices.ledger").write_text(prices, encoding="utf-8")
    print(f"Wrote {HERE / 'journal.ledger'}")
    print(f"Wrote {HERE / 'prices.ledger'}")


if __name__ == "__main__":
    main()
