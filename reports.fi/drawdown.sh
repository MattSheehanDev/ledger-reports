#!/bin/bash


BEGIN="${current_date}"
END="${until_date}"
NOW="${now_date}"

YEAR=${year}
MONTH=${month}
MONTH_LONG="${month_long}"

# Override with LEDGER_WITHDRAWAL_RATE (a fraction: 3.85% is 0.0385).
withdrawal_rate="${LEDGER_WITHDRAWAL_RATE:-0.0385}"
withdrawal_rate_percent=$(printf "%.*f\n" 2 $(echo "$withdrawal_rate*100" | bc -l))

net_worth=$(\
ledger bal ^Assets ^Liabilities \
--now $NOW -e $END --current \
--balance-format "%(quantity(display_total))\n" \
| tail -n 1 | sed -e 's/^[ \t]*//' \
)

monthly_expenses_except_tax=$(\
ledger bal "/^Expenses:(?!Tax|Deductions)/" "/^Expenses:Tax:Sales/" \
-c -p $BEGIN --now $NOW -e $END \
--balance-format "%(quantity(display_total))\n" \
| tail -n 1 | sed -e 's/^[ \t]*//' \
)

expenses_except_tax_avg=$(\
ledger bal "/^Expenses:(?!Tax|Deductions)/" "/^Expenses:Tax:Sales/" \
-c --now $NOW -b "$YEAR/01/01" -e $END \
--balance-format "%(quantity(display_total / $MONTH))\n" \
| tail -n 1 | sed -e 's/^[ \t]*//' \
)

withdrawal_amount_monthly=$(\
ledger bal "^Assets" "^Liabilities" \
-c --now $NOW -e $END \
--balance-format "%(quantity(display_total * ${withdrawal_rate} / 12))\n" \
| tail -n 1 | sed -e 's/^[ \t]*//' \
)


total_coverage_avg=$(echo "(($net_worth * $withdrawal_rate / 12) / $expenses_except_tax_avg) * 100" | bc -l)
total_coverage=$(echo "($withdrawal_amount_monthly / $monthly_expenses_except_tax) * 100" | bc -l)

required_drawdown_avg=$(echo "(($expenses_except_tax_avg * 12) / $net_worth) * 100" | bc -l)
required_drawdown=$(echo "(($monthly_expenses_except_tax * 12) / $net_worth) * 100" | bc -l)


pformat="%-30s %12s %12s\n"

printf "$pformat" "" "Average" "$MONTH_LONG"
printf '=%.0s' {1..80}
printf "\n"

printf "$pformat" "Target withdrawal rate" "$withdrawal_rate_percent%" "$withdrawal_rate_percent%"
printf "$pformat" "Expenses" $(printf "($%'.2f)" $expenses_except_tax_avg) $(printf "($%'.2f)" $monthly_expenses_except_tax)
printf "$pformat" "Withdrawal amount" $(printf "$%'.2f" $withdrawal_amount_monthly) $(printf "$%'.2f" $withdrawal_amount_monthly)
printf '%.0s-' {1..80}
printf "\n"
printf "$pformat" "Coverage of expenses" $(printf "%.*f%%\n" 2 $total_coverage_avg) $(printf "%.*f%%\n" 2 $total_coverage)
printf "$pformat" "Required withdrawal rate" $(printf "%.*f%%\n" 2 $required_drawdown_avg) $(printf "%.*f%%\n" 2 $required_drawdown)
