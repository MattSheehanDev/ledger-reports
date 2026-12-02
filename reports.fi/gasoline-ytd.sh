#!/bin/bash


# Dates come from reports.sh (year / until_date). Do not hardcode a year.
END="${until_date}"
YEAR=$year


printf "%-9s %-7s %-s\n" "Gallons" "$/Gal" "Automobile"
printf '=%.0s' {1..80}
printf "\n"

ledger bal "^Expenses:Auto:Gas" --exchange " " \
--pivot VEHICLE -b "${YEAR}/01/01" -e ${END} \
--balance-format "\
%-9(roundto(round(quantity(market(display_total, date, 'GAL'))), 2)) \
%-7( market(display_total, date, '$') / quantity(market(display_total, date, 'GAL')) ) \
%-(partial_account(false)) \
\n%/"
