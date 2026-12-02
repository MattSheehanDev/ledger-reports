#!/bin/bash


# Colors for reporting to the terminal
export startBlue=$'\e[34m'
# export startBlue=$'\e[1;31m'
export startBlueBold="\e[32;01m;"
export startGreen="\e[32m"
export startGreenBold=$'\e[32;01m'
export startGreenBlack=$'\e[32;40;01m'   # green foreground w/ black background
export startRed="\e[31m"
export startRedBold="\e[31;01m"
export endColor=$'\e[m'

# Array of month names
declare months_long
months_long[1]="January"
months_long[2]="February"
months_long[3]="March"
months_long[4]="April"
months_long[5]="May"
months_long[6]="June"
months_long[7]="July"
months_long[8]="August"
months_long[9]="September"
months_long[10]="October"
months_long[11]="November"
months_long[12]="December"

# Array of month days. February is overwritten for leap years in parse_date.
declare month_days
month_days[1]=31
month_days[2]=28
month_days[3]=31
month_days[4]=30
month_days[5]=31
month_days[6]=30
month_days[7]=31
month_days[8]=31
month_days[9]=30
month_days[10]=31
month_days[11]=30
month_days[12]=31


#
# Helper Functions
#
create_dir(){
  if [ ! -d $1 ]
  then
    # echo "Creating directory $1"
    mkdir -p $1
  fi
}
remove_existing_file(){
  if [ -f $1 ]; then
    rm $1
  fi
}
check_last_result(){
  # Capture $? on the first line. A later [[ test replaces it, so reading
  # $? again in the same conditional never sees the original failure.
  local status=$?
  if [[ "$status" -ne 0 ]]; then
    echo -e "${startRedBold}${status}${endColor}"
    exit "$status"
  fi
}

#
# Parse script param into year and month via Parameter Expansion.
# Replaces all instances of '/' with ' ' in variable $1, then interprets the space
# delimitted string as an array (...)
#
is_leap_year(){
  local year=$((10#$1))
  if (( year % 400 == 0 )); then
    return 0
  fi
  if (( year % 100 == 0 )); then
    return 1
  fi
  if (( year % 4 == 0 )); then
    return 0
  fi
  return 1
}

parse_date(){
  local arr=(${1//\// })                   # local variable

  local year=${arr[0]}                     # local variable
  local month=${arr[1]}                    # local variable
  local month_index=$((10#$month))
  local month_long=${months_long[$month_index]}  # local variable
  local month_day=${month_days[$month_index]}

  # month_days[2] is the common-year length. Leap years have a 29th.
  if [[ "$month_index" -eq 2 ]] && is_leap_year "$year"; then
    month_day=29
  fi

  echo "$year $month $month_long $month_day"
}


#
# Export functions
#
export -f create_dir
export -f remove_existing_file
export -f check_last_result
export -f is_leap_year
export -f parse_date
