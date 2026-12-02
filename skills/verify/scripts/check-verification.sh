#!/usr/bin/env bash
# R9: the verification file has the required shape and every non-CI check points at a real, non-empty evidence file.
# usage: check-verification.sh <item-id>
id=${1:?usage: check-verification.sh <item-id>}
f=".bstack/evidence/$id/verification.md"; fail=0
bad() { echo "FAIL: $*"; fail=1; }
[ -f "$f" ] || { echo "FAIL: missing $f"; exit 1; }
first=$(grep -m1 -v '^[[:space:]]*$' "$f")
printf '%s\n' "$first" | grep -qE '^Verdict: (PASS|FAIL|INCONCLUSIVE)' || bad "first line must be 'Verdict: PASS|FAIL|INCONCLUSIVE'"
heads=$(grep -E '^#{1,6} ' "$f" | tr '\n' '|')
[ "$heads" = '### Non-CI checks|### CI-covered checks (also run locally)|### Not run|### Findings|### Not verified|' ] \
  || bad "headings must be exactly: Non-CI checks, CI-covered checks (also run locally), Not run, Findings, Not verified. Found: $heads"
rows=$(awk '$0=="### Non-CI checks"{s=1;next} /^#/{s=0} s&&/^\|/' "$f" | tail -n +3)
if [ -z "$rows" ]; then
  bad "Non-CI checks has no table rows"
else
  while IFS= read -r row; do
    p=$(printf '%s' "$row" | awk -F'|' '{print $(NF-1)}' | tr -d '` ' )
    if [ -z "$p" ]; then bad "row has no evidence path: $row"
    elif [ ! -s "$p" ]; then bad "evidence missing or empty: $p"; fi
  done <<EOR
$rows
EOR
fi
[ "$fail" = 0 ] && echo "PASS: $f" || exit 1
