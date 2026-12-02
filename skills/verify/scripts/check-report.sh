#!/usr/bin/env bash
# R8: the build report exists, has exactly the four sections, and its goal is a roadmap item.
# usage: check-report.sh <item-id> [roadmap=ROADMAP.md]
id=${1:?usage: check-report.sh <item-id> [roadmap]}; roadmap=${2:-ROADMAP.md}
rpt=".bstack/reports/$id.md"; fail=0
bad() { echo "FAIL: $*"; fail=1; }
[ -f "$rpt" ] || { echo "FAIL: missing $rpt"; exit 1; }
[ -f "$roadmap" ] || { echo "ERROR: $roadmap not found"; exit 2; }
sect() { awk -v h="## $1" '$0==h{f=1;next} /^#/{f=0} f' "$rpt"; }

heads=$(grep -E '^#{1,6} ' "$rpt" | tr '\n' '|')
[ "$heads" = '## Goal|## What changed|## Architectural decision|## Limitations|' ] \
  || bad "headings must be exactly: Goal, What changed, Architectural decision, Limitations, in that order. Found: $heads"

goal=$(sect "Goal" | grep -v '^[[:space:]]*$')
[ "$(printf '%s\n' "$goal" | grep -c .)" = 1 ] || bad "Goal must be one line: [id] Title"
case "$goal" in "[$id] "*) ;; *) bad "Goal must start with [$id]";; esac
grep -qxF "### $goal" "$roadmap" || bad "Goal is not an exact roadmap heading: ### $goal"
esc=$(printf '%s' "$id" | sed 's/\./\\./g')
grep -qE "^### \[$esc\.[0-9]+\]" "$roadmap" && bad "[$id] has parts in the roadmap; the goal must be a part, not the parent"

wc_body=$(sect "What changed")
[ -n "$(printf '%s' "$wc_body" | tr -d '[:space:]')" ] || bad "What changed is empty"
printf '%s\n' "$wc_body" | grep -qE '`' && bad "What changed contains code formatting; describe at a high level"
printf '%s\n' "$wc_body" | grep -qE '[A-Za-z0-9_/.-]+\.[A-Za-z]+:[0-9]+' && bad "What changed contains file:line references"

lim=$(sect "Limitations" | grep -v '^[[:space:]]*$')
if [ -z "$lim" ]; then
  bad "Limitations is empty; write '- None' if there are none"
else
  printf '%s\n' "$lim" | grep -qvE '^- ' && bad "every Limitations line must be a '- ' bullet"
  printf '%s\n' "$lim" | awk 'length>160{f=1} END{exit !f}' && bad "a Limitations bullet is over 160 characters"
fi

[ "$fail" = 0 ] && echo "PASS: $rpt" || exit 1
