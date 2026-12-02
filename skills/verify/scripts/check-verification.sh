#!/usr/bin/env bash
# R9: the verification file has the required shape, and every check points at a real, non-empty, local evidence file.
# usage: check-verification.sh <item-id>
id=${1:?usage: check-verification.sh <item-id>}
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
evd="$(git rev-parse --git-dir)/bstack/evidence/$id"; f="$evd/verification.md"; fail=0
bad() { echo "FAIL: $*"; fail=1; }
[ -f "$f" ] || { echo "FAIL: missing $f"; exit 1; }
first=$(grep -m1 -v '^[[:space:]]*$' "$f")
printf '%s\n' "$first" | grep -qE '^Verdict: (PASS|FAIL|INCONCLUSIVE)' || bad "first line must be 'Verdict: PASS|FAIL|INCONCLUSIVE'"
grep -qE '^#' "$f" && bad "no headings: the PR body already has a Verification heading"

[ "$(grep -c '^| Check | Result | Evidence |$' "$f")" = 1 ] || bad "need one table with the header '| Check | Result | Evidence |'"
rows=$(awk '/^\| Check \| Result \| Evidence \|$/{s=1;next} s&&/^\|/{print;next} s{exit}' "$f" | tail -n +2)
if [ -z "$rows" ]; then
  bad "the table has no rows"
else
  while IFS= read -r row; do
    [ "$(printf '%s' "$row" | awk -F'|' '{print NF}')" = 5 ] || { bad "row must have exactly 3 cells: $row"; continue; }
    p=$(printf '%s' "$row" | awk -F'|' '{print $(NF-1)}' | tr -d '` ')
    case "$p" in
      "$evd"/*) [ -s "$p" ] || bad "evidence missing or empty: $p" ;;
      *) bad "evidence must be a file under $evd/ : '$p'" ;;
    esac
  done <<EOR
$rows
EOR
fi

seen="|"
while IFS= read -r l; do
  [ -n "$l" ] || continue
  label=${l%%:*}
  case "$label" in
    "CI-covered"|"Not run"|"Findings"|"Not verified") ;;
    *) bad "unexpected line (allowed labels: CI-covered, Not run, Findings, Not verified): $l"; continue ;;
  esac
  case "$seen" in *"|$label|"*) bad "'$label' appears twice; put it on one line";; esac
  seen="$seen$label|"
  v=$(printf '%s' "${l#*:}" | tr -d '[:space:].' | tr 'A-Z' 'a-z')
  case "$v" in ''|none|n/a) bad "'$label' is empty; leave the line out";; esac
done <<EOL
$(grep -v '^[[:space:]]*$' "$f" | grep -v '^|' | tail -n +2)
EOL
[ "$fail" = 0 ] && echo "PASS: $f" || exit 1
