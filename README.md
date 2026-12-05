# ledger-reports

Monthly reports and a static HTML dashboard for [ledger-cli](https://www.ledger-cli.org/) 3.x journals.

This is a Python package that shells out to `ledger`. It writes a set of plain-text reports and a self-contained dashboard you can open from disk. It does not use the ledger Python bindings, and it does not read `~/.ledgerrc`. The journal and the price database come from a TOML config and are passed to ledger as `--file` and `--price-db`. Market values use that price database the same way `ledger -X $` does.

![Dashboard generated from the fictional test fixture](docs/dashboard.png)

The screenshot above is from the invented journal in `tests/fixtures/`. It is not real financial data.

## Features

- **Text reports** for cash flow (cost and market), savings rate, drawdown, net worth, year-to-date income and expenses, the balance sheet, contributions, investment performance, spending, recurring charges, loans, tax-year totals, and a reconciliation check
- **HTML dashboard** with KPI cards for net worth (market and cost), unrealized gain, savings rate, living expenses, and open reconciliation items. Each card opens a detail page
- **Dev tooling and platform costs**: line items per service with plan, monthly equivalent, paying account, last charge and status, with free services included and totals per category. Opens from a dashboard card
- **Charts** for net worth over time, cash flow and savings rate, trailing 12-month spending, allocation, contributions versus limits, and loan payoff
- **Reconciliation / open items**: uncleared and pending postings, adjustment and uncategorized balances, leftover payables and receivables, and stale or missing prices
- **Loan payoff** from configured liabilities: remaining balance, interest paid, the payment that finishes on the maturity date, actual history, and a projected schedule
- **Contributions versus IRS limits** for 401(k), IRA, and HSA
- **Per-month output** under `output/FY<year>/<Month>/`, plus `output/index.html` listing every generated month, newest first

The dashboard embeds Plotly and works offline from `file://`. Nothing is served or uploaded.

## Requirements

- Python 3.11 or later
- [ledger-cli](https://www.ledger-cli.org/) 3.x on your `PATH`
- [uv](https://docs.astral.sh/uv/)

## Installation

Install ledger 3 (for example `brew install ledger` on macOS, or your platform's package) and [uv](https://docs.astral.sh/uv/). Then from a checkout of this repository:

```sh
uv sync
```

## Quick start

The repository ships a fictional journal under `tests/fixtures/`. `config.example.toml` already points at it, so you can try the tool without any of your own data:

```sh
uv run reports run 2026/11
```

That writes text reports and a dashboard to `output/FY2026/November/` and refreshes `output/index.html`. Open `output/index.html` in a browser.

To use your own journal:

```sh
cp config.example.toml config.toml
```

Edit `config.toml` so `journal` and `price_db` point at your files, then run:

```sh
uv run reports run YYYY/MM
```

Other useful commands:

```sh
uv run reports dashboard            # month of the latest posting
uv run reports dashboard 2026/11
uv run reports run 2026/11 --stdout
uv run reports run 2026/11 --no-dashboard
uv run reports run 2026/11 --config path/to/config.toml
uv run reports version
```

If `config.toml` is missing, the commands fall back to `config.example.toml` in the current directory.

## Configuration

Copy `config.example.toml` to `config.toml`. Paths are resolved relative to the config file. `config.toml` is gitignored.

| Key | Meaning |
| --- | --- |
| `journal` | Main ledger journal, passed as `--file` |
| `price_db` | Price database, passed as `--price-db`. It is not read from `include` in the journal, so it has to be set here |
| `output_dir` | Where reports are written. Defaults to `output/`, which is gitignored |
| `dev_tools_inventory` | Optional. A private TOML inventory for the dev tooling and platform report (see below). Keep the file outside this repository |
| `publish_repo` | Optional. A separate git checkout (for example a private one) that contains `output_dir`. After each build the tool commits everything in it as `Reports: <month>` and pushes. `--no-publish` skips it |
| `withdrawal_rate` | Annual safe-withdrawal fraction used by the drawdown report (`0.0385` is 3.85%) |
| `stale_price_days` | A price older than this many days before the report date is flagged (default `45`) |

**`[limits.YEAR]`** — IRS contribution limits the report compares against. Each year has `k401_employee`, `k401_combined`, `ira`, and `hsa`. The sample numbers are the published base limits with no catch-up. If you are eligible for a catch-up contribution, or you have family HSA coverage, put the higher limit here.

**`[[loans]]`** — one table per liability to amortize. Fields: `name`, `liability_account`, `interest_account`, `annual_rate` (a fraction; `0.0654` is 6.54%), and `maturity` (`YYYY-MM-DD`).

**`[reconciliation]`** — optional. `payable_accounts` and `receivable_accounts` are whole account-name segments, matched case-insensitively. Defaults are `Payable`, `Payables`, `Accounts Payable` and `Receivable`, `Receivables`, `Accounts Receivable`. `"Accounts Payable"` matches; `"Payroll"` does not.

## Dev tooling and platform costs

`reports run` also writes `dev-tools.txt` and `dev-tools.html` (a card on the dashboard opens it) when the journal has postings under `Expenses:Dev Tools` or `Expenses:Platform`, or when a `dev_tools_inventory` is configured.

Actual charges come from those two account trees. The inventory adds what a ledger cannot know: the plan, the billing cadence, a prepaid term, the paying account (last 4 digits only), services that are free and never appear as a charge, and cancellations. It is a TOML file with one `[[service]]` table per service, kept outside this repository:

```toml
[[service]]
name = "Acme AI"                  # required
category = "dev tooling"          # "dev tooling", "platform", or "not itemized"
plan = "Pro"
cadence = "monthly"               # monthly, quarterly, yearly, prepaid, free, unknown
price = 12.00                     # used only until a charge exists
paying_account = "Card x1234"     # last 4 digits only
match = ["^Acme AI$"]             # payee patterns, case-insensitive
memo = ["pro plan"]               # optional: also require the posting note to match
accounts = ["Expenses:Services"]  # optional older accounts to also read for this payee
status = "active"                 # active, cancelled, inactive, unconfirmed, unknown
started = 2026-01-01              # optional
ended = 2026-12-01                # optional: cancelled or inactive from this date
term_months = 48                  # required for prepaid
paid_through = 2030-03-31         # optional end of a prepaid term
notes = "Anything worth remembering."
```

Monthly cost is the last positive charge in the ledger (the inventory `price` when there is none), divided by the cycle: yearly by 12, quarterly by 3, prepaid by `term_months`. A charge more than a cycle and a month overdue is flagged `Missing charge` and its monthly figure is marked `~`. A service with an inventory price but no charge in the journal is listed at that price and flagged `Known price, no charge in the books`. A service with no price is listed as `Unknown price` and left out of the monthly total. Charges in the two account trees that match no service are listed as `Not in inventory`. The totals are the monthly equivalent, the month's actual charges, and the year to date, per category. A fictional example is in `tests/fixtures/dev-tools.toml`.

## Publishing to a private repo

Reports can be kept in their own private repository so a CI job there can host them. Set `output_dir` to a folder inside that checkout and set `publish_repo` to the checkout in your untracked `config.toml`. Then the monthly routine is:

```sh
uv run reports run 2026/12   # builds, then commits "Reports: December 2026" and pushes the site repo
```

A push to the site repo triggers a GitHub Action there that deploys the built site. This repository only knows the path; it holds no site content, IDs, or tokens.

## Output layout

```
output/
├── index.html                 # catalog of generated months
└── FY2026/
    └── November/
        ├── dashboard.html     # main dashboard
        ├── networth.html      # KPI detail pages
        ├── gain.html
        ├── savings.html
        ├── spending.html
        ├── open-items.html
        ├── cash-flow.txt      # plain-text reports
        ├── cash-flow-market.txt
        ├── savings-rate.txt
        ├── drawdown.txt
        ├── net-worth.txt
        ├── net-worth-market.txt
        ├── net-worth-series.txt
        ├── expenses-ytd.txt
        ├── revenues-ytd.txt
        ├── balance-sheet.txt
        ├── balance-sheet-market.txt
        ├── contributions.txt
        ├── performance.txt
        ├── cash-flow-trend.txt
        ├── spending-ttm.txt
        ├── subscriptions.txt
        ├── loans.txt
        ├── tax-summary.txt
        ├── gasoline-ytd.txt
        ├── cc-rewards-snapshot.txt
        ├── portfolio-monthly-register.txt
        ├── reconciliation.txt
        └── warnings.txt
```

## Journal conventions

The tool expects a ledger 3 journal with `{$unit}` lot costs, `=` automated transactions, and a separate price file. A few reports look for structure in the accounts and tags:

- Living expenses are `Expenses` except `Expenses:Tax` and `Expenses:Deductions`, but they include `Expenses:Tax:Sales`. The pre-tax savings rate divides by revenues before those taxes and deductions; "savings rate, excluding tax" uses income after them.
- 401(k) employee postings are tagged `TYPE: TRADITIONAL` or `TYPE: ROTH`; the match is `TYPE: MATCH`. HSA postings are tagged `TYPE: INDIVIDUAL` or `TYPE: COMPANY`. IRA totals come from virtual `Contributions:{year}:` accounts whose names contain `IRA`.
- Gasoline is grouped by the `VEHICLE` tag.
- Payables and receivables are detected from the account-name segments in `[reconciliation]`.

Budget versus actual is not reported. The journal has no budgets.

## Privacy

Everything runs locally. The tool does not upload your journal, prices, or reports, and the dashboard does not need a network connection. The one exception is the opt-in `publish_repo` setting, which pushes the generated reports to a git repository you choose.

- `config.toml` is gitignored. Keep real paths and loan terms there, not in `config.example.toml`.
- Generated reports go to `output/` (or your `output_dir`), which is gitignored, as are `*.html`, `*.csv`, `*.svg`, and `*.png` (except the fixture screenshot in `docs/`).
- `*.ledger` files are gitignored except the fictional journal under `tests/fixtures/`. Point `config.toml` at a journal that lives outside this repository. Do not replace the fixture with personal data.
- A private journal checkout may be placed in `ledger-data/` inside the repo; that directory is gitignored.

## Development

```sh
uv sync --group dev
uv run pytest
```

The tests use `tests/fixtures/journal.ledger` and `tests/fixtures/prices.ledger`. Both are invented. If you change the builder, regenerate them with:

```sh
python tests/fixtures/build_fixture.py
```

The package lives in `src/ledger_reports/`. The CLI entry point is `reports` (`ledger_reports.cli`).

| Module | Role |
| --- | --- |
| `cli.py` | Typer commands: `run`, `dashboard`, `version` |
| `config.py` | TOML config |
| `ledger.py` | Invokes `ledger` and parses postings |
| `reports.py` | Report calculations |
| `text.py` | Plain-text report rendering |
| `devtools.py` | Dev tooling and platform costs and the services inventory |
| `dashboard.py` | HTML dashboard and charts |
| `details.py` | KPI detail pages |
| `catalog.py` | Per-month folders and `index.html` |

## License

Released under the [MIT License](LICENSE).
