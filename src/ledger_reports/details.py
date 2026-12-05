"""Detail pages behind the dashboard's KPI cards. Static HTML, no network."""

from __future__ import annotations

from collections import defaultdict
from html import escape
from decimal import Decimal

from ledger_reports.devtools import CATEGORIES, NOT_ITEMIZED, last_charge_text, monthly_text
from ledger_reports.ledger import Journal, book_dollars
from ledger_reports.money import fmt_money, fmt_pct, fmt_shares
from ledger_reports.pages import detail_page, section, table
from ledger_reports.subscriptions import KINDS, SubEvent, SubscriptionRow
from ledger_reports.reports import (
    AccountAmount,
    Report,
    is_living_expense,
    is_revenue,
)

# KPI key -> file name, in the order the cards appear.
PAGES = {
    "networth": "networth.html",
    "gain": "gain.html",
    "savings": "savings.html",
    "spending": "spending.html",
    "open": "open-items.html",
}


# Written only when the journal has dev tooling or platform costs.
DEV_TOOLS_PAGE = "dev-tools.html"

# Written whenever the journal has postings. Also built alone by ``reports subscriptions``.
SUBSCRIPTIONS_PAGE = "subscriptions.html"


def issue_count(report: Report) -> int:
    recon = report.reconciliation
    return (
        len(recon.uncleared)
        + len(recon.pending)
        + len(recon.adjustment)
        + len(recon.unknown)
        + len(recon.payables)
        + len(recon.receivables)
        + len(report.warnings)
    )


def render_details(report: Report, journal: Journal) -> dict[str, str]:
    """Return ``{file name: html}`` for every detail page."""
    pages = {
        PAGES["networth"]: _networth(report),
        PAGES["gain"]: _gain(report),
        PAGES["savings"]: _savings(report),
        PAGES["spending"]: _spending(report, journal),
        PAGES["open"]: _open_items(report),
    }
    if report.dev_tools is not None:
        pages[DEV_TOOLS_PAGE] = _dev_tools(report)
    pages.update(render_subscription_pages(report))
    return pages


def render_subscription_pages(report: Report) -> dict[str, str]:
    """The Subscriptions page on its own, as ``{file name: html}``."""
    if report.subscription_changes is None:
        return {}
    return {SUBSCRIPTIONS_PAGE: _subscriptions(report)}


def _tree_rows(rows: list[AccountAmount]) -> list[tuple[str, str]]:
    return [(row.account, fmt_money(row.total)) for row in rows]


def _indent(account: str) -> str:
    depth = account.count(":")
    return "\u00a0\u00a0\u00a0\u00a0" * depth + account.split(":")[-1]


def _gain_pct(gain: Decimal | None, cost: Decimal | None) -> str:
    if gain is None or not cost:
        return "n/a"
    return fmt_pct(gain / cost)


def _networth(report: Report) -> str:
    nw = report.net_worth
    market = {row.account: row.total for row in nw.market_rows}
    cost = {row.account: row.total for row in nw.cost_rows}
    accounts = sorted(set(market) | set(cost))
    rows, classes = [], []
    for account in accounts:
        m, c = market.get(account, Decimal(0)), cost.get(account, Decimal(0))
        rows.append([_indent(account), fmt_money(m), fmt_money(c), fmt_money(m - c)])
        classes.append("group" if ":" not in account else "")
    rows.append(["Net worth", fmt_money(nw.market_total), fmt_money(nw.cost_total),
                 fmt_money(nw.market_total - nw.cost_total)])
    classes.append("total")
    tree = table(["Account", "Market", "Cost", "Unrealized"], rows, "lrrr", row_classes=classes)
    body = section(
        "Balance by account",
        tree,
        "Assets minus liabilities through the report date. Market uses the price database; cost uses lot cost.",
        anchor="market",
    )
    if nw.unpriced:
        body += section("Omitted, no price", f"<p>{escape(', '.join(nw.unpriced))}</p>")
    bs = report.balance_sheet
    bs_rows = [[row.account, fmt_money(row.total)] for row in bs.market_rows]
    body += section("Balance sheet at market", table(["Account", "Market"], bs_rows, "lr"), anchor="sheet")
    return detail_page(
        "Net worth",
        report.period.label,
        f"Market {fmt_money(nw.market_total)}, cost {fmt_money(nw.cost_total)}.",
        body,
    )


def _position_row(row) -> list:
    return [
        row.account,
        row.commodity,
        (fmt_shares(row.shares), row.shares),
        (fmt_money(row.cost), row.cost if row.cost is not None else ""),
        (fmt_money(row.price), row.price if row.price is not None else ""),
        (fmt_money(row.market), row.market if row.market is not None else ""),
        (fmt_money(row.gain), row.gain if row.gain is not None else ""),
        _gain_pct(row.gain, row.cost),
    ]


def _gain(report: Report) -> str:
    perf = report.performance
    headers = ["Account", "Commodity", "Quantity", "Cost basis", "Price", "Market value", "Gain", "Gain %"]
    total_gain = perf.market_total - perf.cost_total
    by_commodity = [_position_row(row) for row in perf.by_commodity]
    positions = [_position_row(row) for row in perf.positions]
    body = section(
        "By commodity",
        table(headers, by_commodity, "llrrrrrr", sortable=True),
        "All accounts combined. Click a header to sort.",
        anchor="commodity",
    )
    body += section(
        "By holding",
        table(headers, positions, "llrrrrrr", sortable=True),
        "One row per account and commodity.",
        anchor="holdings",
    )
    stale = [f"{r.commodity} ({r.price_date})" for r in perf.by_commodity if r.stale and r.price_date]
    if stale:
        body += section("Stale prices", f"<p>{escape(', '.join(stale))}</p>")
    return detail_page(
        "Unrealized gain",
        report.period.label,
        f"Market value {fmt_money(perf.market_total)} less cost basis {fmt_money(perf.cost_total)} "
        f"= {fmt_money(total_gain)}.",
        body,
    )


def _savings(report: Report) -> str:
    s = report.savings
    calc_rows = [
        ["Revenues before taxes", fmt_money(s.income_before_tax.total), fmt_money(s.income_before_tax.average),
         fmt_money(s.income_before_tax.month)],
        ["Taxes and deductions", fmt_money(s.taxes_and_deductions.total), fmt_money(s.taxes_and_deductions.average),
         fmt_money(s.taxes_and_deductions.month)],
        ["Revenues after taxes", fmt_money(s.income_after_tax.total), fmt_money(s.income_after_tax.average),
         fmt_money(s.income_after_tax.month)],
        ["Living expenses", fmt_money(s.living_expenses.total), fmt_money(s.living_expenses.average),
         fmt_money(s.living_expenses.month)],
        ["Saved (after taxes and expenses)", fmt_money(s.after_expenses.total), fmt_money(s.after_expenses.average),
         fmt_money(s.after_expenses.month)],
        ["Savings rate, pre-tax", "", fmt_pct(s.rate_average), fmt_pct(s.rate_month)],
        ["Savings rate, after tax", "", fmt_pct(s.rate_excluding_tax_average), fmt_pct(s.rate_excluding_tax_month)],
    ]
    calc = table(["", "Year to date", "Monthly average", report.period.folder], calc_rows, "lrrr",
                 row_classes=["", "", "", "", "total", "total", "total"])
    explain = (
        "<div class='calc'><p><strong>How it is calculated.</strong> "
        "Savings rate = saved / revenues before taxes, where saved = revenues before taxes &minus; taxes and "
        "deductions &minus; living expenses. Living expenses exclude taxes and deductions, except sales tax. "
        "The after-tax rate divides by revenues after taxes instead.</p>"
        f"<p><code>{fmt_money(s.after_expenses.month)} / {fmt_money(s.income_before_tax.month)} "
        f"= {fmt_pct(s.rate_month)}</code> for {report.period.folder}.</p></div>"
    )
    month_rows = [r for r in report.cash_flow.market.rows if r.account.startswith(("Revenues", "Expenses"))]
    month_inc = [[_indent(r.account), fmt_money(r.total)] for r in month_rows if is_revenue(r.account) or r.account == "Revenues"]
    month_exp = [[_indent(r.account), fmt_money(r.total)] for r in month_rows if r.account.startswith("Expenses")]
    ytd_inc = [[_indent(r.account), fmt_money(r.total), fmt_money(r.average)] for r in report.revenues_ytd]
    ytd_exp = [[_indent(r.account), fmt_money(r.total), fmt_money(r.average)] for r in report.expenses_ytd]
    body = section("Calculation", calc) + explain
    body += section(f"Income, {report.period.folder}", table(["Account", "Amount"], month_inc, "lr"))
    body += section(f"Expenses, {report.period.folder}", table(["Account", "Amount"], month_exp, "lr"),
                    "Includes taxes and deductions, which are not living expenses.")
    body += section("Income, year to date", table(["Account", "Total", "Monthly average"], ytd_inc, "lrr"))
    body += section("Expenses, year to date", table(["Account", "Total", "Monthly average"], ytd_exp, "lrr"))
    return detail_page(
        "Savings rate",
        report.period.label,
        f"{fmt_pct(s.rate_month)} this month on pre-tax revenues; {fmt_pct(s.rate_average)} year to date.",
        body,
    )


def _spending(report: Report, journal: Journal) -> str:
    period = report.period
    # Category tree at cost, to match the register below.
    cost_rows = [r for r in report.cash_flow.cost.rows if is_living_expense(r.account)]
    tree_rows = [[_indent(r.account), fmt_money(r.total)] for r in cost_rows]
    register = []
    totals: dict[str, Decimal] = defaultdict(lambda: Decimal(0))
    for p in journal.postings:
        if p.virtual or not (period.begin <= p.date < period.end) or not is_living_expense(p.account):
            continue
        amount = book_dollars(p)
        if amount is None:
            continue
        totals[p.account] += amount
        register.append([p.date.isoformat(), p.payee or "-", p.account, (fmt_money(amount), amount)])
    register.sort(key=lambda r: (r[0], r[2]))
    total = report.savings.living_expenses.month
    body = section(
        "By category",
        table(["Account", "Amount"], tree_rows, "lr"),
        "Living expenses only: taxes and deductions are excluded, sales tax is included.",
    )
    body += section(
        f"Register, {len(register)} postings",
        table(["Date", "Payee", "Account", "Amount"], register, "lllr", sortable=True),
        "Click a header to sort.",
        anchor="register",
    )
    return detail_page(
        "Spending",
        period.label,
        f"Living expenses for {period.folder}: {fmt_money(total)} at market, "
        f"{fmt_money(sum(totals.values(), Decimal(0)))} at cost.",
        body,
    )


def _open_items(report: Report) -> str:
    recon = report.reconciliation
    summary = [
        ["Uncleared transactions", (str(len(recon.uncleared)), len(recon.uncleared))],
        ["Pending transactions", (str(len(recon.pending)), len(recon.pending))],
        ["Equity:Adjustment balances", (str(len(recon.adjustment)), len(recon.adjustment))],
        ["Unknown or uncategorized balances", (str(len(recon.unknown)), len(recon.unknown))],
        ["Payables", (str(len(recon.payables)), len(recon.payables))],
        ["Receivables", (str(len(recon.receivables)), len(recon.receivables))],
        ["Commodity price warnings", (str(len(report.warnings)), len(report.warnings))],
        ["Total", str(issue_count(report))],
    ]
    body = section("Summary", table(["Item", "Count"], summary, "lr", row_classes=[""] * 7 + ["total"]))

    def by_account(title: str, items) -> str:
        groups: dict[str, list] = defaultdict(list)
        for item in items:
            groups[item.account].append(item)
        rows = [
            [account, (str(len(g)), len(g)), (fmt_money(sum((i.amount for i in g), Decimal(0))),
                                              sum((i.amount for i in g), Decimal(0)))]
            for account, g in groups.items()
        ]
        rows.sort(key=lambda r: -r[1][1])
        grouped = table(["Account", "Count", "Net amount"], rows, "lrr", sortable=True, empty="None.")
        listing_rows = [
            [i.date.isoformat(), i.payee or "-", i.account, (fmt_money(i.amount), i.amount)]
            for i in sorted(items, key=lambda i: (i.account, i.date))
        ]
        listing = table(["Date", "Payee", "Account", "Amount"], listing_rows, "lllr", sortable=True, empty="None.")
        return (
            section(f"{title} by account", grouped, anchor=title.lower())
            + section(f"{title}, all {len(items)}", listing)
        )

    body += by_account("Uncleared", recon.uncleared)
    body += by_account("Pending", recon.pending)

    def balances(title: str, items) -> str:
        rows = [[i.account, (fmt_money(i.amount), i.amount)] for i in items]
        return section(title, table(["Account", "Balance"], rows, "lr", empty="None."))

    body += balances("Equity:Adjustment", recon.adjustment)
    body += balances("Unknown or uncategorized", recon.unknown)
    body += balances("Payables", recon.payables)
    body += balances("Receivables", recon.receivables)
    body += section(
        "Commodity price warnings",
        "<ul>" + "".join(f"<li>{escape(w)}</li>" for w in report.warnings) + "</ul>" if report.warnings else "<p>None.</p>",
    )
    return detail_page(
        "Open items",
        report.period.label,
        "Everything the reconciliation check flags: uncleared and pending transactions, "
        "suspense balances, payables and receivables, and stale prices.",
        body,
    )


def _dev_tools(report: Report) -> str:
    data = report.dev_tools
    assert data is not None
    total_rows = []
    classes = []
    for total in data.totals:
        monthly = "-" if total.category == NOT_ITEMIZED else fmt_money(total.monthly)
        total_rows.append([total.category, monthly, fmt_money(total.month_actual), fmt_money(total.ytd_actual)])
        classes.append("")
    it = data.itemized
    total_rows.append(["Total itemized", fmt_money(it.monthly), fmt_money(it.month_actual), fmt_money(it.ytd_actual)])
    classes.append("total")
    total_rows.append(["All ledger charges", "-", fmt_money(data.ledger_month), fmt_money(data.ledger_ytd)])
    classes.append("")
    notes = []
    if data.unknown:
        notes.append(f"{data.unknown} service(s) have no known price and are left out of the monthly total.")
    if data.estimated:
        notes.append(f"{data.estimated} monthly amount(s) are estimates, marked ~.")
    body = section(
        "Totals",
        table(["Category", "Monthly", report.period.folder, "Year to date"], total_rows, "lrrr", row_classes=classes),
        " ".join(notes),
        anchor="totals",
    )
    for category in CATEGORIES:
        rows = data.lines_for(category)
        if not rows:
            continue
        cells = [
            [
                row.name,
                row.plan or "-",
                monthly_text(row),
                fmt_money(row.month_actual),
                fmt_money(row.ytd_actual),
                row.paying_account,
                last_charge_text(row),
                row.status,
                row.notes,
            ]
            for row in rows
        ]
        sub = data.totals[CATEGORIES.index(category)]
        if category != NOT_ITEMIZED:
            cells.append(["Subtotal", "", fmt_money(sub.monthly), fmt_money(sub.month_actual),
                          fmt_money(sub.ytd_actual), "", "", "", ""])
        row_classes = [""] * len(rows) + ([] if category == NOT_ITEMIZED else ["total"])
        body += section(
            category,
            table(
                ["Service", "Plan", "Monthly", report.period.folder, "Year to date", "Paying account",
                 "Last charge", "Status", "Notes"],
                cells,
                "llrrrllll",
                row_classes=row_classes,
            ),
            anchor=category.lower().replace(" ", "-"),
        )
    return detail_page(
        "Dev tooling and platform costs",
        report.period.label,
        f"Monthly equivalent {fmt_money(it.monthly)}, charged {fmt_money(it.month_actual)} in "
        f"{report.period.folder}, {fmt_money(it.ytd_actual)} so far this year. Free services are listed too.",
        body,
    )


def _event_rows(events: list[SubEvent], with_month: bool = False) -> list[list[str]]:
    rows = []
    for event in events:
        row = [event.kind, event.date.isoformat(), event.payee, event.detail]
        rows.append(row)
    return rows


def _event_classes(events: list[SubEvent]) -> list[str]:
    return ["" for _ in events]


def _subscription_rows(rows: list[SubscriptionRow]) -> list[list]:
    cells = []
    for row in rows:
        following = row.next_date.isoformat() if row.next_date else "-"
        if row.next_amount is not None:
            following += f" ({fmt_money(row.next_amount)})"
        cells.append(
            [
                row.payee,
                row.account or "-",
                row.cadence,
                (fmt_money(row.last_amount) if row.last_amount is not None else "-",
                 str(row.last_amount if row.last_amount is not None else 0)),
                row.last_date.isoformat() if row.last_date else "-",
                following,
                (fmt_money(row.monthly) if row.monthly else "-", str(row.monthly)),
                row.status,
                row.note,
            ]
        )
    return cells


_SUBSCRIPTION_HEADERS = ["Payee", "Account", "Cadence", "Last charge", "Last date", "Next expected", "Monthly", "Status", "Notes"]
_SUBSCRIPTION_ALIGNS = "lllrllrll"


def _subscriptions(report: Report) -> str:
    data = report.subscription_changes
    assert data is not None
    counts = ", ".join(f"{data.count(kind)} {kind.lower()}" for kind in KINDS if kind != "NOTE")
    body = section(
        f"Changes in {data.period_label}",
        table(["Kind", "Date", "Payee", "What changed"], _event_rows(data.this_month), "llll", empty="Nothing flagged this month."),
        "NEW is a first-seen recurring charge, PRICE CHANGE a move beyond the dollar and percent thresholds, "
        "STOPPED a charge that is overdue past its grace period, DUPLICATE the same amount twice within days.",
        anchor="changes",
    )
    if data.since:
        through = data.data_through.isoformat() if data.data_through else "n/a"
        body += section(
            "Since month end",
            table(["Kind", "Date", "Payee", "What changed"], _event_rows(data.since), "llll"),
            f"Charges after {data.end.isoformat()}; the books run through {through}.",
            anchor="since",
        )
    total = ["Total", "", "", "", "", "", (fmt_money(data.monthly_total), str(data.monthly_total)), "", ""]
    active = _subscription_rows(data.active)
    body += section(
        "Current subscriptions",
        table(
            _SUBSCRIPTION_HEADERS,
            active + [total],
            _SUBSCRIPTION_ALIGNS,
            row_classes=[""] * len(active) + ["total"],
        ),
        "Monthly is the monthly equivalent: yearly charges divided by 12, quarterly by 3. Free and "
        "unchanged rows count; unconfirmed, stopped, cancelled and paused rows do not.",
        anchor="current",
    )
    if data.unconfirmed:
        body += section(
            "Unconfirmed",
            table(_SUBSCRIPTION_HEADERS, _subscription_rows(data.unconfirmed), _SUBSCRIPTION_ALIGNS),
            f"Two charges so far ({fmt_money(data.unconfirmed_monthly)} a month if they repeat). Not in the total.",
            anchor="unconfirmed",
        )
    if data.inactive:
        body += section(
            "Stopped, cancelled or paused",
            table(_SUBSCRIPTION_HEADERS, _subscription_rows(data.inactive), _SUBSCRIPTION_ALIGNS),
            anchor="inactive",
        )
    if data.log:
        log_rows = []
        for (year, month), events in data.log:
            for event in events:
                log_rows.append([f"{year}-{month:02d}", event.kind, event.date.isoformat(), event.payee, event.detail])
        body += section(
            "Changes log",
            table(["Month", "Kind", "Date", "Payee", "What changed"], log_rows, "lllll"),
            "Earlier months, recomputed from the journal on every run.",
            anchor="log",
        )
    return detail_page(
        "Subscriptions",
        data.period_label,
        f"{fmt_money(data.monthly_total)} a month across {len(data.active)} subscriptions. This month: {counts}.",
        body,
    )
