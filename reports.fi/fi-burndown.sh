#!/bin/bash


BEGIN="${current_date}"
END="${until_date}"
NOW="${now_date}"

YEAR=${year}
MONTH=${month}

# Fraction, same convention as drawdown.sh. 3.85% is 0.0385.
withdrawal_rate="${LEDGER_WITHDRAWAL_RATE:-0.0385}"
withdrawal_rate_percent=$(printf "%.*f\n" 2 $(echo "$withdrawal_rate * 100" | bc -l))
growth_rate="5.00"


net_worth=$(\
ledger bal "^Assets" "^Liabilities" \
--now ${NOW} -e ${END} --current \
--balance-format "%(quantity(display_total))\n" \
| tail -n 1 | sed -e 's/^[ \t]*//' \
)


pformat="%-30s %12s\n"
printf "$pformat" "Net worth" $(printf "$%'.2f" $net_worth)
printf "$pformat" "Withdrawal rate" $(printf "%'.2f%%" $withdrawal_rate_percent)
printf "$pformat" "Inflation-adjusted growth rate" $(printf "%'.2f%%" $growth_rate)
printf "\n" {1}


pformat="%-11s %-11s %-11s %-14s %-30s\n"
printf "$pformat" "Daily" "Monthly" "Annually" "Savings required" ""
printf '=%.0s' {1..80}
printf "\n"

annual_expenses=$(ledger bal "/^Expenses:(?!Tax|Deductions)/" "/^Expenses:Tax:Sales/" \
--no-total --now $NOW -b "$YEAR/01/01" -e $END --current \
--balance-format "\
%-12((abs(display_total / $MONTH) * 12) / 365)\
%-12((abs(display_total / $MONTH) * 12) / 12)\
%-12(abs(display_total / $MONTH) * 12)\
%-14((abs(display_total / $MONTH) * 12) / $withdrawal_rate)\
%(depth_spacer)\
%-30(truncated(partial_account(options.flat), int(20), int(2)))\n\
"\
)
echo "$annual_expenses"
