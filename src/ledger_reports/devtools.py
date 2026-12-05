"""Dev tooling and platform costs.

Actual charges come from the ``Expenses:Dev Tools`` and ``Expenses:Platform``
account trees. An optional private inventory (``dev_tools_inventory`` in
config.toml) adds what the ledger cannot know: plan, billing cadence, prepaid
terms, the paying account, free services that never show up as a charge, and
whether a service is cancelled. The inventory is a TOML file with one
``[[service]]`` table per service. It is meant to live outside this repository.
"""

from __future__ import annotations

import calendar
import csv
import io
import re
import tomllib
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from ledger_reports.ledger import Journal, Posting, book_dollars, run_ledger
from ledger_reports.money import D, fmt_money

if TYPE_CHECKING:
    from ledger_reports.dates import Period

DEV_TOOLS_ROOT = "Expenses:Dev Tools"
PLATFORM_ROOT = "Expenses:Platform"

DEV = "Dev tooling"
PLATFORM = "Platform"
NOT_ITEMIZED = "Not itemized"
CATEGORIES = (DEV, PLATFORM, NOT_ITEMIZED)

_CATEGORY_NAMES = {
    "dev tooling": DEV,
    "dev": DEV,
    "platform": PLATFORM,
    "not itemized": NOT_ITEMIZED,
    "unallocated": NOT_ITEMIZED,
}
_CADENCES = ("monthly", "quarterly", "yearly", "prepaid", "free", "unknown")
_STATUSES = ("active", "cancelled", "inactive", "unconfirmed", "unknown")
_MONTHS_PER_CYCLE = {"monthly": 1, "quarterly": 3, "yearly": 12}
# A charge older than one cycle plus a month of slack counts as missing.
_STALE_DAYS = {"monthly": 62, "quarterly": 124, "yearly": 397}
_LONG_DIGITS = re.compile(r"\d{5,}")


class InventoryError(ValueError):
    pass


@dataclass(frozen=True)
class Service:
    name: str
    category: str
    plan: str = ""
    cadence: str = "unknown"
    price: Decimal | None = None
    term_months: int | None = None
    status: str = "active"
    paying_account: str = ""
    match: tuple[re.Pattern[str], ...] = ()
    memo: tuple[re.Pattern[str], ...] = ()
    accounts: tuple[str, ...] = ()
    started: date | None = None
    ended: date | None = None
    paid_through: date | None = None
    notes: str = ""


@dataclass(frozen=True)
class DevToolLine:
    name: str
    category: str
    plan: str
    cadence: str
    status: str
    paying_account: str
    monthly: Decimal | None
    estimated: bool
    month_actual: Decimal
    ytd_actual: Decimal
    last_date: date | None
    last_amount: Decimal | None
    notes: str


@dataclass(frozen=True)
class CategoryTotal:
    category: str
    monthly: Decimal
    month_actual: Decimal
    ytd_actual: Decimal
    services: int
    unknown: int


@dataclass(frozen=True)
class DevToolsReport:
    lines: list[DevToolLine]
    totals: list[CategoryTotal]
    itemized: CategoryTotal
    ledger_month: Decimal
    ledger_ytd: Decimal
    estimated: int = 0
    unknown: int = 0
    unmatched: list[str] = field(default_factory=list)

    def lines_for(self, category: str) -> list[DevToolLine]:
        return [line for line in self.lines if line.category == category]


# ---------------------------------------------------------------- inventory


def load_inventory(path: Path) -> tuple[Service, ...]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise InventoryError(f"{path}: {exc}") from exc
    rows = data.get("service") or []
    if not isinstance(rows, list):
        raise InventoryError(f"{path}: service must be an array of tables ([[service]]).")
    services: list[Service] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        service = _parse_service(path, index, row)
        if service.name.casefold() in seen:
            raise InventoryError(f"{path}: service {service.name!r} is listed twice.")
        seen.add(service.name.casefold())
        services.append(service)
    return tuple(services)


def _parse_service(path: Path, index: int, row: dict) -> Service:
    where = f"{path}: service[{index}]"
    name = str(row.get("name", "")).strip()
    if not name:
        raise InventoryError(f"{where} needs a name.")
    where = f"{path}: service {name!r}"
    category = _CATEGORY_NAMES.get(str(row.get("category", "")).strip().casefold())
    if category is None:
        raise InventoryError(f"{where}: category must be 'dev tooling', 'platform' or 'not itemized'.")
    cadence = str(row.get("cadence", "unknown")).strip().casefold()
    if cadence not in _CADENCES:
        raise InventoryError(f"{where}: cadence must be one of {', '.join(_CADENCES)}.")
    status = str(row.get("status", "active")).strip().casefold()
    if status not in _STATUSES:
        raise InventoryError(f"{where}: status must be one of {', '.join(_STATUSES)}.")
    price = D(row["price"]) if row.get("price") is not None else None
    term = row.get("term_months")
    if cadence == "prepaid" and not term:
        raise InventoryError(f"{where}: a prepaid service needs term_months.")
    paying = str(row.get("paying_account", "")).strip()
    if _LONG_DIGITS.search(paying):
        raise InventoryError(f"{where}: paying_account may carry the last 4 digits only.")
    compiled = _patterns(where, row, "match")
    memo = _patterns(where, row, "memo")
    accounts = row.get("accounts") or []
    if isinstance(accounts, str):
        accounts = [accounts]
    return Service(
        name=name,
        category=category,
        plan=str(row.get("plan", "")).strip(),
        cadence=cadence,
        price=price,
        term_months=int(term) if term else None,
        status=status,
        paying_account=paying,
        match=compiled,
        memo=memo,
        accounts=tuple(str(a).strip() for a in accounts),
        started=_when(where, row, "started"),
        ended=_when(where, row, "ended"),
        paid_through=_when(where, row, "paid_through"),
        notes=str(row.get("notes", "")).strip(),
    )


def _patterns(where: str, row: dict, key: str) -> tuple[re.Pattern[str], ...]:
    patterns = row.get(key) or []
    if isinstance(patterns, str):
        patterns = [patterns]
    try:
        return tuple(re.compile(str(p), re.IGNORECASE) for p in patterns)
    except re.error as exc:
        raise InventoryError(f"{where}: bad {key} pattern: {exc}") from exc


def _when(where: str, row: dict, key: str) -> date | None:
    value = row.get(key)
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise InventoryError(f"{where}: {key} must be a date like 2026-12-01.") from exc


# ------------------------------------------------------------------ report


def _in_tree(account: str, root: str) -> bool:
    return account == root or account.startswith(root + ":")


def _tree_category(account: str) -> str | None:
    if _in_tree(account, DEV_TOOLS_ROOT):
        return DEV
    if _in_tree(account, PLATFORM_ROOT):
        return PLATFORM
    return None


def _add_months(start: date, count: int) -> date:
    year, month0 = divmod(start.month - 1 + count, 12)
    year += start.year
    month = month0 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


@dataclass
class _Charge:
    when: date
    amount: Decimal


def build_dev_tools(journal: Journal, services: tuple[Service, ...], period: Period) -> DevToolsReport | None:
    """Build the report, or ``None`` when there is nothing to report."""
    year_begin = date(period.year, 1, 1)
    charges: dict[str, list[_Charge]] = {service.name: [] for service in services}
    stray: dict[tuple[str, str], list[_Charge]] = {}
    notes = _load_notes(journal, services) if any(s.memo for s in services) else {}
    for posting in journal.postings:
        if posting.virtual or posting.date >= period.end:
            continue
        amount = book_dollars(posting)
        if amount is None:
            continue
        tree = _tree_category(posting.account)
        note = notes.get((posting.date, posting.payee, posting.account, posting.quantity), "")
        owner = _owner(services, posting, note)
        if owner is not None:
            charges[owner.name].append(_Charge(posting.date, amount))
        elif tree is not None:
            stray.setdefault((tree, posting.payee or "(no payee)"), []).append(_Charge(posting.date, amount))
    if not services and not stray:
        return None

    lines = [_service_line(service, charges[service.name], period, year_begin) for service in services]
    unmatched: list[str] = []
    for (tree, payee), items in sorted(stray.items()):
        lines.append(_stray_line(tree, payee, items, period, year_begin))
        unmatched.append(payee)
    order = {category: i for i, category in enumerate(CATEGORIES)}
    lines.sort(key=lambda line: order[line.category])  # stable: keeps inventory order

    totals = [_category_total(category, [l for l in lines if l.category == category]) for category in CATEGORIES]
    itemized = _category_total("Total", [l for l in lines if l.category != NOT_ITEMIZED])
    return DevToolsReport(
        lines=lines,
        totals=totals,
        itemized=itemized,
        ledger_month=sum((l.month_actual for l in lines), Decimal(0)),
        ledger_ytd=sum((l.ytd_actual for l in lines), Decimal(0)),
        estimated=sum(1 for l in lines if l.estimated and l.category != NOT_ITEMIZED),
        unknown=itemized.unknown,
        unmatched=unmatched,
    )


_NOTE_FORMAT = (
    r'%(quoted(format_date(date, "%Y-%m-%d")))'
    r',%(quoted(payee))'
    r',%(quoted(account))'
    r',%(quoted(quantity(amount)))'
    r',%(quoted(note))'
    r'\n'
)


def _load_notes(journal: Journal, services: tuple[Service, ...]) -> dict[tuple, str]:
    """Posting notes for the accounts a service can draw from.

    The notes are fetched on their own, and only when the inventory uses
    ``memo``, because a note can run over several lines. Rows that do not parse
    are skipped.
    """
    roots = [DEV_TOOLS_ROOT, PLATFORM_ROOT, *(a for s in services for a in s.accounts)]
    args = ["csv", "--csv-format", _NOTE_FORMAT, *sorted({f"^{re.escape(root)}" for root in roots})]
    raw = run_ledger(journal.journal_path, journal.price_db_path, args)
    notes: dict[tuple, str] = {}
    for row in csv.reader(io.StringIO(raw)):
        if len(row) != 5:
            continue
        try:
            key = (date.fromisoformat(row[0].strip()), row[1].strip(), row[2].strip(), D(row[3]))
        except (ValueError, ArithmeticError):
            continue
        notes[key] = (notes.get(key, "") + " " + row[4].strip()).strip()
    return notes


def _owner(services: tuple[Service, ...], posting: Posting, note: str) -> Service | None:
    in_tree = _tree_category(posting.account) is not None
    for service in services:
        if not service.match and not service.memo:
            continue
        in_scope = in_tree or any(_in_tree(posting.account, root) for root in service.accounts)
        payee_ok = not service.match or any(p.search(posting.payee) for p in service.match)
        memo_ok = not service.memo or any(p.search(note) for p in service.memo)
        if in_scope and payee_ok and memo_ok:
            return service
    return None


def _sums(items: list[_Charge], period: Period, year_begin: date) -> tuple[Decimal, Decimal]:
    month = sum((c.amount for c in items if period.begin <= c.when < period.end), Decimal(0))
    ytd = sum((c.amount for c in items if year_begin <= c.when < period.end), Decimal(0))
    return month, ytd


def _last(items: list[_Charge]) -> _Charge | None:
    paid = [c for c in items if c.amount > 0]
    return max(paid, key=lambda c: c.when) if paid else None


def _stray_line(tree: str, payee: str, items: list[_Charge], period: Period, year_begin: date) -> DevToolLine:
    month, ytd = _sums(items, period, year_begin)
    last = _last(items)
    return DevToolLine(
        name=payee,
        category=tree,
        plan="",
        cadence="unknown",
        status="Not in inventory",
        paying_account="unknown",
        monthly=None,
        estimated=False,
        month_actual=month,
        ytd_actual=ytd,
        last_date=last.when if last else None,
        last_amount=last.amount if last else None,
        notes="Charged to the Dev Tools or Platform accounts but not listed in the inventory.",
    )


def _service_line(service: Service, items: list[_Charge], period: Period, year_begin: date) -> DevToolLine:
    month, ytd = _sums(items, period, year_begin)
    last = _last(items)
    monthly, estimated, status = _cost_and_status(service, last, period)
    return DevToolLine(
        name=service.name,
        category=service.category,
        plan=service.plan,
        cadence=service.cadence,
        status=status,
        paying_account=service.paying_account or ("n/a" if service.cadence == "free" else "unknown"),
        monthly=monthly,
        estimated=estimated,
        month_actual=month,
        ytd_actual=ytd,
        last_date=last.when if last else None,
        last_amount=last.amount if last else None,
        notes=service.notes,
    )


def _cost_and_status(service: Service, last: _Charge | None, period: Period) -> tuple[Decimal | None, bool, str]:
    zero = Decimal(0)
    if service.category == NOT_ITEMIZED:
        return zero, False, "Not itemized"
    if service.started is not None and period.end <= service.started:
        return zero, False, f"Not started until {service.started.isoformat()}"
    gone = service.ended is not None and period.begin >= service.ended
    if gone or (service.status in ("cancelled", "inactive") and service.ended is None):
        label = "Cancelled" if service.status == "cancelled" else "Inactive"
        since = f" (ended {service.ended.isoformat()})" if service.ended else ""
        return zero, False, label + since
    ending = ""
    if service.ended is not None and period.begin <= service.ended < period.end:
        ending = f", ends {service.ended.isoformat()}"

    if service.cadence == "free":
        text = "Unconfirmed ($0 in ledger)" if service.status == "unconfirmed" else "Free"
        return zero, False, text + ending

    unit = last.amount if last else service.price
    if service.cadence == "unknown":
        if unit is None:
            return None, False, "Unknown price" + ending
        return unit, True, "Cadence unknown" + ending

    divisor = service.term_months if service.cadence == "prepaid" else _MONTHS_PER_CYCLE[service.cadence]
    monthly = unit / Decimal(divisor) if unit is not None else None

    if service.cadence == "prepaid":
        covered_to = service.paid_through or (_add_months(last.when, service.term_months) if last else None)
        if covered_to is not None and period.now <= covered_to:
            return monthly, False, f"Prepaid through {covered_to.isoformat()}" + ending
        return monthly, monthly is not None, "Missing charge" + ending

    stale = last is None or (period.now - last.when).days > _STALE_DAYS[service.cadence]
    if stale and last is None:
        if monthly is not None:
            return monthly, False, "Known price, no charge in the books" + ending
        return monthly, False, "Unknown price" + ending
    if stale:
        return monthly, monthly is not None, "Missing charge" + ending
    if service.status == "unconfirmed":
        return monthly, False, "Unconfirmed" + ending
    return monthly, False, "Active" + ending


def _category_total(category: str, lines: list[DevToolLine]) -> CategoryTotal:
    return CategoryTotal(
        category=category,
        monthly=sum((l.monthly or Decimal(0) for l in lines), Decimal(0)),
        month_actual=sum((l.month_actual for l in lines), Decimal(0)),
        ytd_actual=sum((l.ytd_actual for l in lines), Decimal(0)),
        services=len(lines),
        unknown=sum(1 for l in lines if l.monthly is None and l.category != NOT_ITEMIZED),
    )


# ---------------------------------------------------------------- display


def monthly_text(line: DevToolLine) -> str:
    if line.category == NOT_ITEMIZED:
        return "-"
    if line.monthly is None:
        return "unknown"
    return ("~" if line.estimated else "") + fmt_money(line.monthly)


def last_charge_text(line: DevToolLine) -> str:
    if line.last_date is None or line.last_amount is None:
        return "none"
    return f"{line.last_date.isoformat()} {fmt_money(line.last_amount)}"
