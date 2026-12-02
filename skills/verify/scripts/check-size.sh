#!/usr/bin/env bash
# R7: non-test lines changed (added + deleted) must be under the limit.
# usage: check-size.sh [base=HEAD] [limit=500]
base=${1:-HEAD}; limit=${2:-500}
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
skip() {
  case "$1" in .bstack/*|ROADMAP.md) return 0;; esac
  printf '%s\n' "$1" | grep -qE '(^|/)(tests?|__tests__|specs?)/|\.(test|spec)\.[^/]*$|_test\.[^/]*$|(^|/)test_[^/]*$'
}
add=0; del=0; skipped=0
while IFS=$'\t' read -r a d f; do
  [ -z "$f" ] && continue
  [ "$a" = "-" ] && continue
  if skip "$f"; then skipped=$((skipped+1)); continue; fi
  add=$((add+a)); del=$((del+d))
done < <(git diff --numstat --no-renames "$base")
while IFS= read -r f; do
  [ -f "$f" ] || continue
  if skip "$f"; then skipped=$((skipped+1)); continue; fi
  grep -Iq . "$f" 2>/dev/null || continue
  add=$((add+$(wc -l < "$f")))
done < <(git ls-files --others --exclude-standard)
total=$((add+del))
echo "non-test lines: +$add -$del = $total (limit: under $limit; $skipped test, .bstack and ROADMAP.md files excluded)"
if [ "$total" -ge "$limit" ]; then echo "FAIL: split the item into parts"; exit 1; fi
echo "PASS"
