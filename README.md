# Ledger Report Scripts

Monthly reports for a [ledger-cli](https://www.ledger-cli.org/) 3.x journal.
Scripts are tested with ledger 3.3 and bash 5.

## Setup

`~/.ledgerrc` needs the journal, the price database, and a base commodity.
`prices.ledger` is not included from the journal, so pass it here:

```sh
--file ~/path/to/ledger/data/general.ledger
--price-db ~/path/to/ledger/pricesdb/prices.ledger
--exchange $
```

Set the output directory (for example in `.bash_profile`):

```sh
export LEDGER_REPORTS_OUTPUT_DIR="$HOME/path/to/ledger/reports/output"
```

The withdrawal math in `reports.fi/drawdown.sh` and `reports.fi/fi-burndown.sh`
reads `LEDGER_WITHDRAWAL_RATE` as a fraction. It defaults to `0.0385` (3.85%).

```sh
export LEDGER_WITHDRAWAL_RATE="0.0385"
```

## Run

```bash
./reports.sh YYYY/mm

# Example
./reports.sh 2026/11
```

Reports are written to `$LEDGER_REPORTS_OUTPUT_DIR/FY<year>/<Month>/`.

`reports.monthly/ira-contributions` includes every
`Contributions:<year>:` account whose name contains `IRA` (Roth and
Traditional, any institution). February uses 29 days in leap years.
