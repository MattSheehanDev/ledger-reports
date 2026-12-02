"""Read a journal by shelling out to ledger 3.

The ledger Python bindings are not used. ``~/.ledgerrc`` is not read: the
journal and price database come from the config and are passed with ``--file``
and ``--price-db``. Market reports pass ``-X $``.
"""

from __future__ import annotations

import csv
import io
import re
import subprocess
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from ledger_reports.money import D

# ledger's format parser treats the two-character sequence \n as a newline.
_CSV_FORMAT = (
    r'%(quoted(format_date(date, "%Y-%m-%d")))'
    r',%(quoted(payee))'
    r',%(quoted(account))'
    r',%(quoted(quantity(amount)))'
    r',%(quoted(commodity(amount)))'
    r',%(quoted(quantity(cost)))'
    r',%(quoted(commodity(cost)))'
    r',%(quoted(quantity(lot_price(amount))))'
    r',%(quoted(cleared))'
    r',%(quoted(pending))'
    r',%(quoted(virtual))'
    r',%(quoted(tag("TYPE")))'
    r',%(quoted(tag("VEHICLE")))'
    r'\n'
)

_PRICE_LINE = re.compile(
    r"^(?P<date>\d{4}[-/]\d{2}[-/]\d{2})\s+(?P<commodity>\S+)\s+\$?(?P<amount>-?[\d,]+(?:\.\d+)?)"
)


class LedgerError(RuntimeError):
    pass


@dataclass(frozen=True)
class Posting:
    date: date
    payee: str
    account: str
    quantity: Decimal
    commodity: str
    cost_quantity: Decimal | None
    cost_commodity: str | None
    lot_price: Decimal | None
    cleared: bool
    pending: bool
    virtual: bool
    type_tag: str
    vehicle: str

    @property
    def uncleared(self) -> bool:
        return not self.cleared and not self.pending


@dataclass
class PriceBook:
    series: dict[str, list[tuple[date, Decimal]]] = field(default_factory=dict)

    def price_at(self, commodity: str, on: date) -> Decimal | None:
        found: Decimal | None = None
        for stamp, price in self.series.get(commodity, ()):
            if stamp <= on:
                found = price
            else:
                break
        return found

    def latest(self, commodity: str) -> tuple[date, Decimal] | None:
        rows = self.series.get(commodity)
        if not rows:
            return None
        return rows[-1]


@dataclass
class Journal:
    postings: list[Posting]
    prices: PriceBook
    journal_path: Path
    price_db_path: Path


def book_dollars(posting: Posting) -> Decimal | None:
    """Dollar amount at cost. Dollar postings use their face amount."""
    if posting.commodity == "$":
        return posting.quantity
    if posting.cost_commodity == "$" and posting.cost_quantity is not None:
        return posting.cost_quantity
    if posting.lot_price is not None and posting.commodity != "$":
        return posting.quantity * posting.lot_price
    return None


def market_dollars(posting: Posting, prices: PriceBook, on: date) -> tuple[Decimal | None, bool]:
    """Dollar amount marked to the latest price on or before ``on``.

    This is the same price selection ``ledger bal -X $ --now <date>`` uses.
    Returns ``(amount, priced)``. Unpriced commodities return ``(None, False)``.
    """
    if posting.commodity == "$":
        return posting.quantity, True
    price = prices.price_at(posting.commodity, on)
    if price is None:
        return None, False
    return posting.quantity * price, True


def run_ledger(journal: Path, price_db: Path, args: list[str], *, market: bool = False, now: date | None = None) -> str:
    command = [
        "ledger",
        "--init-file",
        "/dev/null",
        "--file",
        str(journal),
        "--price-db",
        str(price_db),
    ]
    if market:
        command.extend(["-X", "$"])
    if now is not None:
        command.extend(["--now", now.strftime("%Y-%m-%d")])
    command.extend(args)
    try:
        completed = subprocess.run(command, check=False, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise LedgerError(
            "ledger is not on PATH. On macOS, install it with `brew install ledger` (ledger 3.x)."
        ) from exc
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise LedgerError(detail or f"ledger exited {completed.returncode}")
    return completed.stdout


def load_journal(journal: Path, price_db: Path) -> Journal:
    raw = run_ledger(journal, price_db, ["csv", "--csv-format", _CSV_FORMAT])
    postings = [_parse_row(row) for row in csv.reader(io.StringIO(raw)) if row and any(cell.strip() for cell in row)]
    prices = _load_prices(journal, price_db)
    return Journal(postings=postings, prices=prices, journal_path=journal, price_db_path=price_db)


def _parse_row(row: list[str]) -> Posting:
    if len(row) < 12:
        raise LedgerError(f"Unexpected ledger csv row: {row!r}")
    commodity = row[4].strip()
    cost_commodity = row[6].strip()
    lot_raw = row[7].strip()
    lot_price = D(lot_raw) if lot_raw else None
    if lot_price == 0:
        lot_price = None
    cost_quantity = D(row[5]) if row[5].strip() else None
    if cost_commodity == commodity and commodity != "$":
        # No separate dollar cost was recorded (for example an unpriced gift).
        cost_quantity = None
        cost_commodity = ""
    return Posting(
        date=date.fromisoformat(row[0].strip()),
        payee=row[1].strip(),
        account=row[2].strip(),
        quantity=D(row[3]),
        commodity=commodity,
        cost_quantity=cost_quantity,
        cost_commodity=cost_commodity or None,
        lot_price=lot_price,
        cleared=_truthy(row[8]),
        pending=_truthy(row[9]),
        virtual=_truthy(row[10]),
        type_tag=row[11].strip(),
        vehicle=row[12].strip() if len(row) > 12 else "",
    )


def _truthy(value: str) -> bool:
    return value.strip().lower() == "true"


def _load_prices(journal: Path, price_db: Path) -> PriceBook:
    # ``ledger prices`` merges the price database with prices implied by lots.
    raw = run_ledger(journal, price_db, ["prices"])
    series: dict[str, list[tuple[date, Decimal]]] = {}
    for line in raw.splitlines():
        match = _PRICE_LINE.match(line.strip())
        if not match or match.group("commodity") in {"$", "USD"}:
            continue
        year, month, day = (int(part) for part in re.split(r"[-/]", match.group("date")))
        series.setdefault(match.group("commodity"), []).append((date(year, month, day), D(match.group("amount"))))
    for rows in series.values():
        rows.sort(key=lambda item: item[0])
    return PriceBook(series=series)
