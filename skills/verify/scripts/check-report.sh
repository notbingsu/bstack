#!/usr/bin/env bash
# R8: the build report has exactly What changed and Tradeoffs, in short bullets, and its item is a real roadmap item.
# usage: check-report.sh <item-id> [roadmap=ROADMAP.md]
id=${1:?usage: check-report.sh <item-id> [roadmap]}; roadmap=${2:-ROADMAP.md}
rpt=".bstack/reports/$id.md"; fail=0
bad() { echo "FAIL: $*"; fail=1; }
[ -f "$rpt" ] || { echo "FAIL: missing $rpt"; exit 1; }
[ -f "$roadmap" ] || { echo "ERROR: $roadmap not found"; exit 2; }
sect() { awk -v h="## $1" '$0==h{f=1;next} /^#/{f=0} f' "$rpt" | grep -v '^[[:space:]]*$'; }

grep -qF "### [$id] " "$roadmap" || bad "no roadmap item '### [$id] ...'; the report name must be an item id"
esc=$(printf '%s' "$id" | sed 's/\./\\./g')
grep -qE "^### \[$esc\.[0-9]+\]" "$roadmap" && bad "[$id] has parts in the roadmap; build a part, not the parent"

heads=$(grep -E '^#{1,6} ' "$rpt" | tr '\n' '|')
[ "$heads" = '## What changed|## Tradeoffs|' ] \
  || bad "headings must be exactly: What changed, Tradeoffs, in that order. The goal comes from the roadmap item and the Why from its Why field. Found: $heads"

bullets() { # <section> <max>
  local body n; body=$(sect "$1")
  [ -n "$body" ] || { bad "$1 is empty"; return 1; }
  printf '%s\n' "$body" | grep -qvE '^- ' && bad "every $1 line must be a one-line '- ' bullet"
  printf '%s\n' "$body" | awk 'length>160{f=1} END{exit !f}' && bad "a $1 bullet is over 160 characters"
  n=$(printf '%s\n' "$body" | grep -c '^- ')
  [ "$n" -le "$2" ] || bad "$1 has $n bullets; the limit is $2"
  return 0
}

if bullets "What changed" 6; then
  wc_body=$(sect "What changed")
  printf '%s\n' "$wc_body" | grep -qE '`' && bad "What changed contains code formatting; describe at a high level"
  printf '%s\n' "$wc_body" | grep -qE '[A-Za-z0-9_/.-]+\.[A-Za-z]+:[0-9]+' && bad "What changed contains file:line references"
fi
if bullets "Tradeoffs" 3; then
  t=$(sect "Tradeoffs")
  if [ "$t" != "- None" ]; then
    printf '%s\n' "$t" | grep -qvE '^- .+ over .+: .+' && bad "each Tradeoffs bullet must read '- <choice> over <alternative>: <the cost>', or the section must be '- None'"
  fi
fi

[ "$fail" = 0 ] && echo "PASS: $rpt" || exit 1
