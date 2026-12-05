"""Subscription changes, month over month.

Recurring charges are found from the journal alone: the same payee billing on a
steady cadence (monthly, quarterly or yearly) at a steady amount. For the report
month the module flags

* NEW           a recurring charge seen for the first time (or the first charge of
                a payee in an account the config marks as subscription-like),
* PRICE CHANGE  an amount that moved by more than the dollar or percent threshold
                from the previous charge in the same series,
* STOPPED       a series whose next charge is overdue by its grace period,
* DUPLICATE     the same amount charged twice by one payee within a few days.

It also lists every current subscription with its cadence, last charge, next
expected date and monthly-equivalent cost, and keeps a month-by-month changes
log. The log is recomputed from the journal each run, so nothing is stored.

An optional private TOML file (``subscriptions_config`` in config.toml) adds what
a journal cannot know: payee aliases, an ignore list, manual notes such as a
cancellation date, and subscriptions that have not repeated yet. It is meant to
live outside this repository.
"""

from __future__ import annotations

import calendar
import re
import tomllib
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from ledger_reports.ledger import Posting, book_dollars
from ledger_reports.money import D

if TYPE_CHECKING:
    from ledger_reports.dates import Period

NEW = "NEW"
PRICE_CHANGE = "PRICE CHANGE"
STOPPED = "STOPPED"
DUPLICATE = "DUPLICATE"
NOTE = "NOTE"
KINDS = (NEW, PRICE_CHANGE, STOPPED, DUPLICATE, NOTE)

ACTIVE = "Active"
DUE = "Due"
FREE = "Free period"
UNCONFIRMED = "Unconfirmed"
PAUSED = "Paused"
CANCELLED = "Cancelled"
STOPPED_STATUS = "Stopped"
COUNTED = (ACTIVE, DUE, FREE)

DEFAULT_HINT_SEGMENTS: tuple[str, ...] = ("Subscription", "Subscriptions", "Software", "Streaming", "Memberships")
DEFAULT_IGNORE_SEGMENTS: tuple[str, ...] = ("Groceries", "Restaurants", "Dining", "Gas", "Fuel")
# A payee with this many charges or fewer in the history window counts as sparse.
SPARSE_PAYEE_CHARGES = 6
# A payee with more charges than this in the window (a store, not a biller) only counts
# when its charges repeat at a steady amount: no bridging, merging or yearly series.
BUSY_PAYEE_CHARGES = 40
# A series needs most consecutive charges at a steady amount to count as a subscription.
MIN_STEADY_SHARE = Decimal("0.6")
_NOTE_STATUSES = ("", "cancelled", "paused", "free")
_ZERO = Decimal(0)
_CENT = Decimal("0.01")


class SubscriptionsError(ValueError):
    pass


@dataclass(frozen=True)
class Cadence:
    name: str
    low: int
    high: int
    months: int
    grace: int
    confirm: int  # charges needed before a series counts as a subscription


CADENCES: dict[str, Cadence] = {
    "monthly": Cadence("monthly", 25, 37, 1, 7, 3),
    "quarterly": Cadence("quarterly", 84, 98, 3, 14, 4),
    "yearly": Cadence("yearly", 350, 380, 12, 30, 2),
}


@dataclass(frozen=True)
class Alias:
    pattern: re.Pattern[str]
    name: str


@dataclass(frozen=True)
class Note:
    payee: str
    when: date | None = None
    text: str = ""
    status: str = ""
    ends: date | None = None
    resumes: date | None = None
    expected_next: date | None = None
    expected_amount: Decimal | None = None
    amount: Decimal | None = None


@dataclass(frozen=True)
class Manual:
    name: str
    payee: str
    account: str
    cadence: str
    amount: Decimal
    next_date: date | None
    note: str = ""


@dataclass(frozen=True)
class SubscriptionSettings:
    history_months: int = 36
    log_months: int = 12
    stopped_show_months: int = 6
    since_days: int = 45
    price_change_abs: Decimal = Decimal("0.50")
    price_change_pct: Decimal = Decimal("0.02")
    min_amount: Decimal = Decimal("2.00")
    grace_monthly: int = 7
    grace_quarterly: int = 14
    grace_yearly: int = 30
    hint_segments: tuple[str, ...] = DEFAULT_HINT_SEGMENTS
    ignore_segments: tuple[str, ...] = DEFAULT_IGNORE_SEGMENTS
    ignore_payees: tuple[re.Pattern[str], ...] = ()
    aliases: tuple[Alias, ...] = ()
    notes: tuple[Note, ...] = ()
    manual: tuple[Manual, ...] = ()

    def grace(self, cadence: str) -> int:
        return {"monthly": self.grace_monthly, "quarterly": self.grace_quarterly, "yearly": self.grace_yearly}[cadence]


# ---------------------------------------------------------------- settings


def load_settings(path: Path) -> SubscriptionSettings:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise SubscriptionsError(f"{path}: {exc}") from exc
    defaults = SubscriptionSettings()

    def number(key: str, fallback: Decimal) -> Decimal:
        return D(data[key]) if key in data else fallback

    def whole(key: str, fallback: int) -> int:
        return int(data[key]) if key in data else fallback

    def names(key: str, fallback: tuple[str, ...]) -> tuple[str, ...]:
        if key not in data:
            return fallback
        raw = data[key]
        if not isinstance(raw, list) or not all(isinstance(item, str) and item.strip() for item in raw):
            raise SubscriptionsError(f"{path}: {key} must be a list of strings.")
        return tuple(item.strip() for item in raw)

    def pattern(text: str, where: str) -> re.Pattern[str]:
        try:
            return re.compile(text, re.IGNORECASE)
        except re.error as exc:
            raise SubscriptionsError(f"{path}: {where} is not a valid pattern: {exc}") from exc

    aliases = []
    for index, row in enumerate(data.get("alias") or []):
        try:
            aliases.append(Alias(pattern(str(row["match"]), f"alias[{index}].match"), str(row["name"])))
        except KeyError as exc:
            raise SubscriptionsError(f"{path}: alias[{index}] is missing {exc.args[0]}.") from exc

    notes = []
    for index, row in enumerate(data.get("note") or []):
        status = str(row.get("status", "")).strip().lower()
        if status not in _NOTE_STATUSES:
            raise SubscriptionsError(f"{path}: note[{index}].status must be one of {', '.join(repr(s) for s in _NOTE_STATUSES)}.")
        try:
            notes.append(
                Note(
                    payee=str(row["payee"]),
                    when=_optional_date(row.get("date")),
                    text=str(row.get("text", "")),
                    status=status,
                    ends=_optional_date(row.get("ends")),
                    resumes=_optional_date(row.get("resumes")),
                    expected_next=_optional_date(row.get("expected_next")),
                    expected_amount=D(row["expected_amount"]) if "expected_amount" in row else None,
                    amount=D(row["amount"]) if "amount" in row else None,
                )
            )
        except KeyError as exc:
            raise SubscriptionsError(f"{path}: note[{index}] is missing {exc.args[0]}.") from exc

    manual = []
    for index, row in enumerate(data.get("manual") or []):
        cadence = str(row.get("cadence", "monthly"))
        if cadence not in CADENCES:
            raise SubscriptionsError(f"{path}: manual[{index}].cadence must be monthly, quarterly or yearly.")
        try:
            manual.append(
                Manual(
                    name=str(row["name"]),
                    payee=str(row.get("payee", row["name"])),
                    account=str(row.get("account", "")),
                    cadence=cadence,
                    amount=D(row["amount"]),
                    next_date=_optional_date(row.get("next")),
                    note=str(row.get("note", "")),
                )
            )
        except KeyError as exc:
            raise SubscriptionsError(f"{path}: manual[{index}] is missing {exc.args[0]}.") from exc

    grace = data.get("grace_days") or {}
    return SubscriptionSettings(
        history_months=whole("history_months", defaults.history_months),
        log_months=whole("log_months", defaults.log_months),
        stopped_show_months=whole("stopped_show_months", defaults.stopped_show_months),
        since_days=whole("since_days", defaults.since_days),
        price_change_abs=number("price_change_abs", defaults.price_change_abs),
        price_change_pct=number("price_change_pct", defaults.price_change_pct),
        min_amount=number("min_amount", defaults.min_amount),
        grace_monthly=int(grace.get("monthly", defaults.grace_monthly)),
        grace_quarterly=int(grace.get("quarterly", defaults.grace_quarterly)),
        grace_yearly=int(grace.get("yearly", defaults.grace_yearly)),
        hint_segments=names("hint_segments", defaults.hint_segments),
        ignore_segments=names("ignore_segments", defaults.ignore_segments),
        ignore_payees=tuple(pattern(item, "ignore_payees") for item in names("ignore_payees", ())),
        aliases=tuple(aliases),
        notes=tuple(notes),
        manual=tuple(manual),
    )


def _optional_date(value: object) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise SubscriptionsError(f"Not an ISO date: {value!r}") from exc


# ---------------------------------------------------------------- model


@dataclass(frozen=True)
class Charge:
    date: date
    amount: Decimal
    account: str


@dataclass
class Stream:
    payee: str
    cadence: str
    charges: list[Charge]
    confirmed: bool

    @property
    def first(self) -> Charge:
        return self.charges[0]

    @property
    def last(self) -> Charge:
        return self.charges[-1]

    @property
    def spec(self) -> Cadence:
        return CADENCES[self.cadence]


@dataclass(frozen=True)
class SubEvent:
    date: date
    kind: str
    payee: str
    detail: str
    amount: Decimal | None = None
    previous: Decimal | None = None
    account: str = ""

    @property
    def key(self) -> tuple[str, str, date]:
        return (self.kind, self.payee, self.date)


@dataclass(frozen=True)
class SubscriptionRow:
    payee: str
    account: str
    cadence: str
    last_amount: Decimal | None
    last_date: date | None
    next_date: date | None
    next_amount: Decimal | None
    monthly: Decimal
    status: str
    note: str
    count: int
    manual: bool = False


@dataclass(frozen=True)
class SubscriptionsReport:
    period_label: str
    begin: date
    end: date
    active: list[SubscriptionRow]
    unconfirmed: list[SubscriptionRow]
    inactive: list[SubscriptionRow]
    this_month: list[SubEvent]
    since: list[SubEvent]
    log: list[tuple[tuple[int, int], list[SubEvent]]]
    monthly_total: Decimal
    unconfirmed_monthly: Decimal
    data_through: date | None
    notes_used: int = 0
    warnings: list[str] = field(default_factory=list)

    def count(self, kind: str) -> int:
        return sum(1 for event in self.this_month if event.kind == kind)


# ---------------------------------------------------------------- charges


def add_months(when: date, months: int) -> date:
    index = when.year * 12 + (when.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(when.day, calendar.monthrange(year, month)[1]))


def _segments(account: str) -> set[str]:
    return {part.strip().casefold() for part in account.split(":") if part.strip()}


def _has_segment(account: str, names: tuple[str, ...]) -> bool:
    wanted = {name.strip().casefold() for name in names}
    return bool(_segments(account) & wanted)


def display_name(payee: str, settings: SubscriptionSettings) -> str:
    for alias in settings.aliases:
        if alias.pattern.search(payee):
            return alias.name
    return payee.strip()


def collect_charges(postings: list[Posting], settings: SubscriptionSettings, until: date) -> dict[str, list[Charge]]:
    """Positive dollar charges per payee through ``until``, with same-day sales tax folded in."""
    from ledger_reports.reports import is_living_expense, is_sales_tax

    charges: dict[str, list[Charge]] = defaultdict(list)
    tax: dict[tuple[str, date], Decimal] = defaultdict(lambda: _ZERO)
    for posting in postings:
        if posting.virtual or posting.date > until or not posting.payee:
            continue
        if not is_living_expense(posting.account):
            continue
        name = display_name(posting.payee, settings)
        if any(rule.search(name) or rule.search(posting.payee) for rule in settings.ignore_payees):
            continue
        amount = book_dollars(posting)
        if amount is None or amount <= 0:
            continue
        if is_sales_tax(posting.account):
            tax[(name, posting.date)] += amount
            continue
        if _has_segment(posting.account, settings.ignore_segments):
            continue
        charges[name].append(Charge(posting.date, amount, posting.account))
    for name, rows in charges.items():
        by_day: dict[date, list[int]] = defaultdict(list)
        for index, row in enumerate(rows):
            by_day[row.date].append(index)
        for day, indexes in by_day.items():
            extra = tax.get((name, day))
            if extra and len(indexes) == 1:
                row = rows[indexes[0]]
                rows[indexes[0]] = Charge(row.date, row.amount + extra, row.account)
        rows.sort(key=lambda row: (row.date, row.amount))
    return charges


# ---------------------------------------------------------------- series


def _near(left: Decimal, right: Decimal) -> bool:
    return abs(left - right) <= max(Decimal("0.50"), abs(right) * Decimal("0.05"))


def _chains(charges, taken, spec, min_len, compare=_near):
    """Greedy series: each next charge lands one cadence after the last at a similar amount."""
    taken = set(taken)
    found = []
    for start in range(len(charges)):
        if start in taken:
            continue
        chain = [start]
        local = {start}
        while True:
            current = charges[chain[-1]]
            best = None
            for j in range(chain[-1] + 1, len(charges)):
                if j in taken or j in local:
                    continue
                candidate = charges[j]
                gap = (candidate.date - current.date).days
                if gap > spec.high:
                    break
                if gap < spec.low or not compare(candidate.amount, current.amount):
                    continue
                expected = add_months(current.date, spec.months)
                key = (abs(candidate.amount - current.amount), abs((candidate.date - expected).days))
                if best is None or key < best[0]:
                    best = (key, j)
            if best is None:
                break
            chain.append(best[1])
            local.add(best[1])
        if len(chain) >= min_len:
            found.append(chain)
            taken |= local
    return found


def _steady(rows: list[Charge]) -> bool:
    """Most consecutive charges sit at a similar amount, so it is a plan, not a variable bill."""
    if len(rows) < 4:
        return True
    pairs = list(zip(rows, rows[1:]))
    close = sum(1 for before, after in pairs if _near(after.amount, before.amount))
    return Decimal(close) / Decimal(len(pairs)) >= MIN_STEADY_SHARE


def _unique_orphan(charges, taken, last: date, spec: Cadence, forward: bool = True) -> int | None:
    """The single unclaimed charge one cadence after (or before) ``last``, close to the due date."""
    found = []
    for index, charge in enumerate(charges):
        if index in taken:
            continue
        gap = (charge.date - last).days if forward else (last - charge.date).days
        if spec.low <= gap <= spec.high:
            found.append(index)
    if len(found) != 1:
        return None
    index = found[0]
    expected = add_months(last, spec.months if forward else -spec.months)
    slack = 10 if spec.months >= 12 else 5
    if abs((charges[index].date - expected).days) > slack:
        return None
    return index


def build_streams(charges: list[Charge], payee: str, settings: SubscriptionSettings, asof: date):
    """Return ``(streams, orphan indexes)`` for one payee's charges (sorted by date)."""
    taken: set[int] = set()
    runs: list[tuple[str, list[int]]] = []
    busy = len(charges) > BUSY_PAYEE_CHARGES
    for name in ("monthly", "quarterly", "yearly"):
        if busy and name == "yearly":
            continue
        spec = CADENCES[name]
        need = max(spec.confirm, 4) if busy else spec.confirm
        for chain in _chains(charges, taken, spec, need):
            # Two yearly charges prove little for a payee that bills all the time.
            if name == "yearly" and len(chain) == 2 and len(charges) > SPARSE_PAYEE_CHARGES:
                continue
            runs.append((name, chain))
            taken.update(chain)
    runs.sort(key=lambda item: charges[item[1][0]].date)

    streams: list[tuple[str, list[int]]] = []
    for name, chain in runs:
        spec = CADENCES[name]
        first_date = charges[chain[0]].date
        attached = False
        for stream_name, members in ([] if busy else sorted(streams, key=lambda item: charges[item[1][-1]].date, reverse=True)):
            if stream_name != name:
                continue
            last = charges[members[-1]].date
            bridge: list[int] = []
            ok = False
            while True:
                gap = (first_date - last).days
                if spec.low <= gap <= spec.high:
                    ok = True
                    break
                if gap < spec.low:
                    break
                orphan = _unique_orphan(charges, taken | set(bridge), last, spec)
                if orphan is None:
                    break
                bridge.append(orphan)
                last = charges[orphan].date
            if ok:
                members.extend(bridge)
                members.extend(chain)
                taken.update(bridge)
                attached = True
                break
        if not attached:
            streams.append((name, list(chain)))

    for name, members in ([] if busy else streams):
        spec = CADENCES[name]
        while True:
            orphan = _unique_orphan(charges, taken, charges[members[-1]].date, spec)
            if orphan is None:
                break
            members.append(orphan)
            taken.add(orphan)
        while True:
            orphan = _unique_orphan(charges, taken, charges[members[0]].date, spec, forward=False)
            if orphan is None:
                break
            members.insert(0, orphan)
            taken.add(orphan)

    result = []
    for name, members in streams:
        rows = [charges[i] for i in sorted(members, key=lambda i: (charges[i].date, i))]
        if not _steady(rows):
            taken.difference_update(members)
            continue
        result.append(Stream(payee, name, rows, True))
    # Two similar monthly charges that have not repeated a third time yet. A payee that
    # bills all the time needs the two amounts to match to the cent.
    spec = CADENCES["monthly"]
    close = (lambda a, b: abs(a - b) <= _CENT) if busy else _near
    for chain in _chains(charges, taken, spec, 2, compare=close):
        rows = [charges[i] for i in chain]
        if len(rows) == 2 and rows[-1].date >= asof - timedelta(days=75) and min(r.amount for r in rows) >= settings.min_amount:
            result.append(Stream(payee, "monthly", rows, False))
            taken.update(chain)
    orphans = [i for i in range(len(charges)) if i not in taken]
    return result, orphans


# ---------------------------------------------------------------- events


def _changed(old: Decimal, new: Decimal, settings: SubscriptionSettings) -> bool:
    """A move of more than the dollar threshold and more than the percent threshold."""
    diff = abs(new - old)
    return diff > settings.price_change_abs and old > 0 and diff / old > settings.price_change_pct


def _money(value: Decimal) -> str:
    return f"${abs(value):,.2f}" if value >= 0 else f"-${abs(value):,.2f}"


def _signed(value: Decimal) -> str:
    return ("+" if value >= 0 else "-") + f"${abs(value):,.2f}"


def _expected_next(stream: Stream) -> date:
    return add_months(stream.last.date, stream.spec.months)


def _matches(note: Note, payee: str, amount: Decimal | None) -> bool:
    if note.payee.strip().casefold() != payee.strip().casefold():
        return False
    if note.amount is not None and amount is not None and not _near(amount, note.amount):
        return False
    return True


def _latest_note(settings: SubscriptionSettings, payee: str, amount: Decimal | None, on: date, wanted) -> Note | None:
    """The latest note for this payee, dated no later than ``on``, that ``wanted`` accepts."""
    chosen = None
    for note in settings.notes:
        if not wanted(note) or not _matches(note, payee, amount):
            continue
        if note.when is not None and note.when > on:
            continue
        if chosen is None or (note.when or date.min) >= (chosen.when or date.min):
            chosen = note
    return chosen


def _status_note(settings: SubscriptionSettings, payee: str, amount: Decimal | None, on: date) -> Note | None:
    """The latest note that sets a status (cancelled, paused or free)."""
    return _latest_note(settings, payee, amount, on, lambda n: bool(n.status))


def _forecast_note(settings: SubscriptionSettings, payee: str, amount: Decimal | None, on: date) -> Note | None:
    """The latest note that gives an expected next date or amount."""
    return _latest_note(settings, payee, amount, on, lambda n: n.expected_next is not None or n.expected_amount is not None)


@dataclass
class Analysis:
    streams: list[Stream]
    events: list[SubEvent]
    asof: date


def analyse(
    postings: list[Posting],
    settings: SubscriptionSettings,
    asof: date,
    hint_from: date,
    data_start: date,
) -> Analysis:
    full = collect_charges(postings, settings, asof)
    window_start = add_months(asof, -settings.history_months)
    streams: list[Stream] = []
    events: list[SubEvent] = []
    quiet_until = data_start + timedelta(days=90)
    for payee, rows in full.items():
        recent = [row for row in rows if row.date >= window_start]
        first_ever = rows[0].date
        found, orphans = build_streams(recent, payee, settings, asof) if recent else ([], [])
        streams.extend(found)
        for stream in found:
            events.extend(_stream_events(stream, first_ever, quiet_until, settings, asof))
        events.extend(_duplicate_events(recent, orphans, bool(found), payee))
        events.extend(_hint_events(payee, rows, found, settings, hint_from, quiet_until))
    seen: set[tuple[str, str, date]] = set()
    unique = []
    for event in sorted(events, key=lambda e: (e.date, KINDS.index(e.kind), e.payee)):
        if event.key in seen or event.date > asof:
            continue
        seen.add(event.key)
        unique.append(event)
    return Analysis(streams, unique, asof)


def _stream_events(stream: Stream, first_ever: date, quiet_until: date, settings, asof: date) -> list[SubEvent]:
    events = []
    rows = stream.charges
    for before, after in zip(rows, rows[1:]):
        if _changed(before.amount, after.amount, settings):
            delta = after.amount - before.amount
            pct = (delta / before.amount * 100).quantize(Decimal("0.1"))
            events.append(
                SubEvent(
                    after.date,
                    PRICE_CHANGE,
                    stream.payee,
                    f"{_money(before.amount)} to {_money(after.amount)} ({_signed(delta)}, {pct:+}%), {stream.cadence}",
                    after.amount,
                    before.amount,
                    after.account,
                )
            )
    if stream.first.date == first_ever and first_ever >= quiet_until:
        tail = "" if stream.confirmed else " (2 charges so far)"
        events.append(
            SubEvent(
                stream.first.date,
                NEW,
                stream.payee,
                f"{stream.cadence} charge of {_money(stream.first.amount)}{tail}",
                stream.first.amount,
                None,
                stream.first.account,
            )
        )
    due = _expected_next(stream)
    stop_date = due + timedelta(days=settings.grace(stream.cadence))
    exact = abs(stream.charges[-1].amount - stream.charges[-2].amount) <= _CENT if len(stream.charges) > 1 else False
    eligible = stream.confirmed or (exact and stream.last.amount >= Decimal(5))
    if eligible and asof >= stop_date:
        note = _status_note(settings, stream.payee, stream.last.amount, asof)
        if note is None or note.status == "free":
            tail = "" if stream.confirmed else f" (only {len(stream.charges)} charges were seen)"
            events.append(
                SubEvent(
                    stop_date,
                    STOPPED,
                    stream.payee,
                    f"last charge {_money(stream.last.amount)} on {stream.last.date.isoformat()}, "
                    f"expected {due.isoformat()}{tail}",
                    None,
                    stream.last.amount,
                    stream.last.account,
                )
            )
    return events


def _bills_regularly(rows: list[Charge]) -> bool:
    """A payee that bills now and then (a utility, a plan), not one the user shops at."""
    days = sorted({row.date for row in rows})
    if len(rows) < 4 or len(days) < 4:
        return False
    gaps = sorted((later - earlier).days for earlier, later in zip(days, days[1:]))
    return gaps[len(gaps) // 2] >= 20


def _duplicate_events(rows: list[Charge], orphans: list[int], has_stream: bool, payee: str) -> list[SubEvent]:
    if (not has_stream or len(rows) > BUSY_PAYEE_CHARGES) and not _bills_regularly(rows):
        return []
    events = []
    orphan_set = set(orphans)
    for index in orphans:
        charge = rows[index]
        if charge.amount < Decimal(10):
            continue
        for other_index, other in enumerate(rows):
            if other_index == index or abs(other.amount - charge.amount) > _CENT:
                continue
            days = (charge.date - other.date).days
            if abs(days) > 5:
                continue
            if other_index in orphan_set and (days < 0 or (days == 0 and other_index > index)):
                continue
            events.append(
                SubEvent(
                    charge.date,
                    DUPLICATE,
                    payee,
                    f"{_money(charge.amount)} charged twice, on {other.date.isoformat()} and {charge.date.isoformat()}",
                    charge.amount,
                    None,
                    charge.account,
                )
            )
            break
    return events


def _hint_events(payee, rows, found, settings, hint_from: date, quiet_until: date) -> list[SubEvent]:
    """First charge of a payee in an account the config calls subscription-like."""
    firsts: dict[str, Charge] = {}
    for row in rows:
        firsts.setdefault(row.account, row)
    events = []
    for account, row in firsts.items():
        if row.date < hint_from or row.date < quiet_until or row.amount < settings.min_amount:
            continue
        if not _has_segment(account, settings.hint_segments):
            continue
        events.append(
            SubEvent(
                row.date,
                NEW,
                payee,
                f"first charge {_money(row.amount)} in {account}, repeat not seen yet",
                row.amount,
                None,
                account,
            )
        )
    return events


def _note_events(settings: SubscriptionSettings) -> list[SubEvent]:
    return [
        SubEvent(note.when, NOTE, note.payee, note.text or note.status, note.expected_amount, None, "")
        for note in settings.notes
        if note.when is not None and (note.text or note.status)
    ]


# ---------------------------------------------------------------- rows


def _monthly(amount: Decimal, cadence: str) -> Decimal:
    return amount / CADENCES[cadence].months


def _is_inactive(status: str) -> bool:
    return status.startswith((CANCELLED, PAUSED)) or status == STOPPED_STATUS


def _row_for(stream: Stream, settings: SubscriptionSettings, asof: date, known: date) -> tuple[SubscriptionRow, bool] | None:
    due = _expected_next(stream)
    stop_date = due + timedelta(days=settings.grace(stream.cadence))
    months_since = (asof.year - stream.last.date.year) * 12 + asof.month - stream.last.date.month
    if asof >= stop_date and months_since > settings.stopped_show_months + stream.spec.months:
        return None  # stopped long ago
    note = _status_note(settings, stream.payee, stream.last.amount, known)
    forecast = _forecast_note(settings, stream.payee, stream.last.amount, known)
    texts = [
        n.text
        for n in settings.notes
        if _matches(n, stream.payee, stream.last.amount) and n.text and (n.when is None or n.when <= known)
    ]
    next_date: date | None = due
    next_amount: Decimal | None = None
    effective = stream.last.amount
    if forecast is not None:
        if forecast.expected_next:
            next_date = forecast.expected_next
        if forecast.expected_amount is not None:
            next_amount = forecast.expected_amount
            effective = forecast.expected_amount
    if note is not None and note.status in ("cancelled", "paused"):
        if note.status == "cancelled":
            ends = note.ends
            label = f"Cancelled, ends {ends.isoformat()}" if ends else "Cancelled"
            next_date = None
        else:
            label = f"Paused until {note.resumes.isoformat()}" if note.resumes else "Paused"
            next_date = note.resumes
        status = label
        monthly = _ZERO
    elif note is not None and note.status == "free":
        status = FREE
        monthly = _monthly(effective, stream.cadence)
    elif not stream.confirmed:
        status = UNCONFIRMED
        monthly = _monthly(effective, stream.cadence)
    elif asof >= stop_date:
        status = STOPPED_STATUS
        monthly = _ZERO
        next_date = None
    elif asof > due:
        status = DUE
        monthly = _monthly(effective, stream.cadence)
    else:
        status = ACTIVE
        monthly = _monthly(effective, stream.cadence)
    row = SubscriptionRow(
        payee=stream.payee,
        account=stream.last.account,
        cadence=stream.cadence,
        last_amount=stream.last.amount,
        last_date=stream.last.date,
        next_date=next_date,
        next_amount=next_amount if next_amount is not None and next_amount != stream.last.amount else None,
        monthly=monthly,
        status=status,
        note="; ".join(texts),
        count=len(stream.charges),
    )
    return row, _is_inactive(status)


def _manual_rows(settings: SubscriptionSettings, streams: list[Stream], asof: date, known: date) -> list[SubscriptionRow]:
    rows = []
    for item in settings.manual:
        if any(
            s.payee.casefold() == item.payee.casefold() and _near(s.last.amount, item.amount) and s.last.date >= asof - timedelta(days=60)
            for s in streams
        ):
            continue  # now detected from the journal
        note = _status_note(settings, item.payee, item.amount, known)
        forecast = _forecast_note(settings, item.payee, item.amount, known)
        texts = [item.note] if item.note else []
        texts += [
            n.text for n in settings.notes if _matches(n, item.payee, item.amount) and n.text and (n.when is None or n.when <= known)
        ]
        next_date, next_amount, effective, status = item.next_date, None, item.amount, ACTIVE
        monthly = None
        if forecast is not None:
            if forecast.expected_next:
                next_date = forecast.expected_next
            if forecast.expected_amount is not None:
                next_amount, effective = forecast.expected_amount, forecast.expected_amount
        if note is not None:
            if note.status == "cancelled":
                status = f"{CANCELLED}, ends {note.ends.isoformat()}" if note.ends else CANCELLED
                next_date, monthly = None, _ZERO
            elif note.status == "paused":
                status = f"{PAUSED} until {note.resumes.isoformat()}" if note.resumes else PAUSED
                next_date, monthly = note.resumes, _ZERO
            elif note.status == "free":
                status = FREE
        rows.append(
            SubscriptionRow(
                payee=item.name,
                account=item.account,
                cadence=item.cadence,
                last_amount=item.amount,
                last_date=None,
                next_date=next_date,
                next_amount=next_amount if next_amount != item.amount else None,
                monthly=_monthly(effective, item.cadence) if monthly is None else monthly,
                status=status,
                note="; ".join(texts),
                count=0,
                manual=True,
            )
        )
    return rows


# ---------------------------------------------------------------- report


def build_subscriptions(
    postings: list[Posting],
    settings: SubscriptionSettings,
    period: "Period",
    today: date | None = None,
) -> SubscriptionsReport | None:
    real = [p for p in postings if not p.virtual]
    if not real:
        return None
    today = today or date.today()
    data_start = min(p.date for p in real)
    data_end = min(max(p.date for p in real), today)
    asof = period.now
    known = today
    main = analyse(postings, settings, asof, period.begin, data_start)

    since: list[SubEvent] = []
    if data_end > asof:
        later = analyse(postings, settings, data_end, period.begin, data_start)
        seen_keys = {event.key for event in main.events}
        limit = asof + timedelta(days=settings.since_days)
        since = [e for e in later.events if e.key not in seen_keys and asof < e.date <= limit]

    rows: list[SubscriptionRow] = []
    inactive: list[SubscriptionRow] = []
    for stream in main.streams:
        built = _row_for(stream, settings, asof, known)
        if built is not None:
            (inactive if built[1] else rows).append(built[0])
    for row in _manual_rows(settings, main.streams, asof, known):
        (inactive if _is_inactive(row.status) else rows).append(row)
    confirmed = [r for r in rows if r.status != UNCONFIRMED]
    unconfirmed = [r for r in rows if r.status == UNCONFIRMED]
    confirmed.sort(key=lambda r: (-r.monthly, r.payee.casefold()))
    unconfirmed.sort(key=lambda r: (-r.monthly, r.payee.casefold()))
    inactive.sort(key=lambda r: (r.last_date or date.min), reverse=True)

    first_log_month = add_months(period.begin, -settings.log_months)
    notes = [e for e in _note_events(settings) if e.date <= today]
    this_month = sorted(
        [e for e in main.events if period.begin <= e.date <= period.now] + [e for e in notes if period.begin <= e.date <= period.now],
        key=lambda e: (e.date, KINDS.index(e.kind), e.payee),
    )
    since = sorted(
        since + [e for e in notes if period.now < e.date <= period.now + timedelta(days=settings.since_days)],
        key=lambda e: (e.date, KINDS.index(e.kind), e.payee),
    )
    grouped: dict[tuple[int, int], list[SubEvent]] = defaultdict(list)
    for event in main.events + [e for e in notes if e.date < period.begin]:
        if first_log_month <= event.date < period.begin:
            grouped[(event.date.year, event.date.month)].append(event)
    log = sorted(grouped.items(), reverse=True)
    return SubscriptionsReport(
        period_label=period.label,
        begin=period.begin,
        end=period.now,
        active=confirmed,
        unconfirmed=unconfirmed,
        inactive=inactive,
        this_month=this_month,
        since=since,
        log=log,
        monthly_total=sum((r.monthly for r in confirmed if r.status in COUNTED), _ZERO),
        unconfirmed_monthly=sum((r.monthly for r in unconfirmed), _ZERO),
        data_through=data_end,
        notes_used=len(settings.notes),
    )
