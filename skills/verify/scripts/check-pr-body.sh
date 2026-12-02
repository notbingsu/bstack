#!/usr/bin/env bash
# R11: the PR body is a one-minute briefing: at most 40 lines, only the headings Why, What changed, Tradeoffs and
# Verification in that order, and no empty section.
# usage: check-pr-body.sh <item-id> [limit=40]
id=${1:?usage: check-pr-body.sh <item-id> [limit]}; limit=${2:-40}
here=$(cd "$(dirname "$0")" && pwd)
body=$(bash "$here/../../run-roadmap/scripts/render-pr-body.sh" "$id") || { echo "ERROR: could not render the PR body"; exit 2; }
n=$(printf '%s\n' "$body" | wc -l | tr -d ' '); fail=0
if [ "$n" -gt "$limit" ]; then echo "FAIL: PR body is $n lines; the limit is $limit. Shorten What changed, Tradeoffs or the Verification table."; fail=1; fi
printf '%s\n' "$body" | awk '
  BEGIN { split("Why|What changed|Tradeoffs|Verification", ord, "|"); last = 0 }
  function close_section() { if (cur != "" && !has[cur]) { print "FAIL: empty section: " cur; bad = 1 } }
  /^#/ {
    if ($0 !~ /^## /) { print "FAIL: only ## headings are allowed: " $0; bad = 1; next }
    name = substr($0, 4); idx = 0
    for (i = 1; i <= 4; i++) if (ord[i] == name) idx = i
    if (!idx) { print "FAIL: heading not allowed: " $0 " (use Why, What changed, Tradeoffs, Verification)"; bad = 1; next }
    if (idx <= last) { print "FAIL: heading repeated or out of order: " $0; bad = 1 }
    close_section(); last = idx; cur = name; seen[name] = 1; next
  }
  NF { has[cur] = 1 }
  END {
    close_section()
    if (!seen["What changed"]) { print "FAIL: missing What changed"; bad = 1 }
    if (!seen["Verification"]) { print "FAIL: missing Verification"; bad = 1 }
    exit bad
  }' || fail=1
[ "$fail" = 0 ] && echo "PASS: PR body is $n lines (limit $limit)" || exit 1
