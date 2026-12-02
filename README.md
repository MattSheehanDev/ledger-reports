# Ledger reports

Monthly reports and a static HTML dashboard for a [ledger-cli](https://www.ledger-cli.org/) 3.x journal.

The tool shells out to `ledger`. It does not use the ledger Python bindings, and it does not read `~/.ledgerrc`. The journal and the price database are set in a TOML file and passed with `--file` and `--price-db`. Market values use the price database the same way `ledger -X $` does.

The journal is expected to use ledger 3 features this tool does not try to reimplement: `{$unit}` lot costs, `=` automated transactions, virtual `Contributions:{year}:...` accounts, and `market()`-style pricing. `prices.ledger` is not included from the journal, so it has to be passed on its own.

## Keep real finances out of git

Generated reports and a real journal must not be committed or published.

- Copy `config.example.toml` to `config.toml`. `config.toml` is gitignored.
- Report text and the dashboard are written to `output/` (or whatever `output_dir` you set). That directory is gitignored.
- `*.ledger` files are gitignored except the fictional journal in `tests/fixtures/`.
- Generated `.html`, `.csv`, `.svg`, and `.png` files are gitignored.
- The fixture journal is invented. Do not replace it with a personal journal. Point `config.toml` at a journal that lives outside this repository.
- A dashboard screenshot for the fixture, when one is attached to a change, is an artifact only. Do not commit it.

## Setup

On macOS, install ledger 3:

```sh
brew install ledger
```

Install [uv](https://docs.astral.sh/uv/), then from this repository:

```sh
uv sync --group dev
```

Try the fictional fixture before pointing the tool at a real journal:

```sh
uv run reports run 2026/11
uv run reports dashboard
```

That writes text reports and the HTML dashboard to `output/FY2026/November/`, and refreshes `output/index.html`, which lists every generated month. Open `output/index.html` in a browser. Nothing in `output/` should be committed.

## Your journal

```sh
cp config.example.toml config.toml
```

A checkout of the private journal can live in `ledger-data/` inside this repository. That directory is gitignored. This workspace's `config.toml` points at `ledger-data/data/general.ledger` and `ledger-data/data/prices.ledger`.

Edit `config.toml`:

- `journal` is the main ledger file.
- `price_db` is the price file. It is not pulled in with `include`.
- `output_dir` is where reports are written. Keep the default `output/`, or choose another path that is not committed.
- `withdrawal_rate` is the annual fraction used by the drawdown report (`0.0385` is 3.85%).
- `[limits.YEAR]` holds the IRS limits the contribution report compares against. The sample numbers are the published base limits with no catch-up. If you can make a catch-up contribution, or you have family HSA coverage, put that higher limit in the file.
- `[[loans]]` describes each liability the payoff report amortizes. `annual_rate` is a fraction (`0.0654` is 6.54%).

```sh
uv run reports run 2026/11
uv run reports dashboard 2026/11
uv run reports run 2026/11 --stdout
uv run reports run 2026/11 --no-dashboard
```

`reports dashboard` with no month uses the month of the latest posting.

## Reports

Text reports and the HTML dashboard for a month land in `output/FY<year>/<Month>/`. The dashboard embeds Plotly, so it works offline. `output/index.html` lists every month that has a dashboard, newest first.

- Cash flow, at cost and at market
- Savings rate. Living expenses are `Expenses` except taxes and deductions, and they include `Expenses:Tax:Sales`. The savings rate uses pre-tax income. "Savings rate, excluding tax" uses income after taxes and deductions.
- Drawdown against `withdrawal_rate`, including annualized living expenses and the savings required to fund them
- Net worth at cost and at market
- Expense and revenue year-to-date totals and monthly averages, at market
- Balance sheet at cost and at market
- Gasoline year to date, by the `VEHICLE` tag
- Credit-card reward balances for the Discover, Huntington, and Citi cashback accounts
- Portfolio register for the month
- Price warnings when a held commodity has no price, or the latest price is older than `stale_price_days`
- Contributions versus the IRS limits for the tax year. 401(k) employee postings are tagged `TYPE: TRADITIONAL` or `TYPE: ROTH`, and the match is `TYPE: MATCH`. IRA totals come from every virtual `Contributions:{year}:` account whose name contains `IRA`, so Roth and Traditional are both included. HSA postings are tagged `TYPE: INDIVIDUAL` or `TYPE: COMPANY`.
- Investment performance: shares, lot cost, market value, unrealized gain, and allocation by account and by commodity. A stale or missing price is marked on the row.
- Net worth at market, month by month, from the first posting through the report month
- Trailing 12-month cash flow and savings rate
- Loan payoff. Each `[[loans]]` entry supplies the liability account, the interest account, the annual rate, and the maturity. The report shows the remaining balance, interest paid, the payment that finishes on the maturity date, and the payoff if the latest payment keeps up.
- Trailing 12-month spending by top-level expense category
- Subscriptions and other recurring charges, detected from a payee and amount that repeat
- Reconciliation: uncleared and pending postings, balances in `Equity:Adjustment`, unknown or uncategorized accounts, leftover payables and receivables, and commodities with no recent price. Payable and receivable names match a whole account segment, by default `Payable`, `Payables`, `Accounts Payable`, `Receivable`, `Receivables`, and `Accounts Receivable`. Override them with `[reconciliation]` in the config.
- Tax-year income: wages, dividends, capital gains, employer retirement and HSA amounts, and federal, state, and city withholding

Budget versus actual is not reported. The journal has no budgets.

## Tests

```sh
uv run pytest
```

The tests use `tests/fixtures/journal.ledger` and `tests/fixtures/prices.ledger`. Regenerate those files with `python tests/fixtures/build_fixture.py` if you change the builder. They are fictional.
