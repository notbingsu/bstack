#!/usr/bin/env bash
# R7: non-test lines changed (added + deleted) must be under the limit.
# Files matched by `Size ignore:` in the Constraints of ROADMAP.md are counted apart and do not count toward the limit.
# The list comes from the record start-item.sh made when the item started (<git-dir>/bstack/evidence/<id>/size-ignore.txt),
# else from ROADMAP.md at the base commit. It never comes from the working tree, which a build could have edited.
# A pattern without a slash matches the file name anywhere (uv.lock). One with a slash matches the whole path, and
# `*` also crosses folders (src/gen/*). Patterns are comma-separated and may repeat across lines.
# A human waiver for the item (waive-size.sh, <git-dir>/bstack/evidence/<id>/size-waiver.txt) turns an over-limit result
# into WAIVED, with the reason printed. It is never silent, and it lifts only this rule for only this item.
# usage: check-size.sh [base=HEAD] [limit=500] [item-id]
base=${1:-HEAD}; limit=${2:-500}; id=${3:-}
here=$(cd "$(dirname "$0")" && pwd); rm_="python3 $here/../../run-roadmap/scripts/roadmap.py"
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }

snap=""; [ -z "$id" ] || snap="$(git rev-parse --git-dir)/bstack/evidence/$id/size-ignore.txt"
if [ -n "$snap" ] && [ -f "$snap" ]; then
  base_ign=$(grep . "$snap"); source="from item start"
else
  tmp=$(mktemp); git show "$base:ROADMAP.md" > "$tmp" 2>/dev/null || : > "$tmp"
  base_ign=$($rm_ --file "$tmp" size-ignore | grep .); source="from the base commit"; rm -f "$tmp"
fi
work_ign=$($rm_ size-ignore 2>/dev/null | grep .)
too_broad=$(printf '%s\n' "$base_ign" | grep -E '^[*/]+$' | sort -u | paste -sd' ' -)
ignored() { # <path>: does a base-commit Size ignore pattern match it?
  local pat
  while IFS= read -r pat; do
    [ -n "$pat" ] || continue
    case "$pat" in *[!*/]*) ;; *) continue;; esac
    case "$pat" in
      */*) case "$1" in $pat) return 0;; esac;;
      *)   case "${1##*/}" in $pat) return 0;; esac;;
    esac
  done <<EOP
$base_ign
EOP
  return 1
}
skip() {
  case "$1" in .bstack/*|ROADMAP.md) return 0;; esac
  printf '%s\n' "$1" | grep -qE '(^|/)(tests?|__tests__|specs?)/|\.(test|spec)\.[^/]*$|_test\.[^/]*$|(^|/)test_[^/]*$'
}
add=0; del=0; skipped=0; ig_lines=0; ig_names=""
while IFS=$'\t' read -r a d f; do
  [ -z "$f" ] && continue
  [ "$a" = "-" ] && continue
  if skip "$f"; then skipped=$((skipped+1)); continue; fi
  if ignored "$f"; then ig_lines=$((ig_lines+a+d)); ig_names="$ig_names$f"$'\n'; continue; fi
  add=$((add+a)); del=$((del+d))
done < <(git diff --numstat --no-renames "$base")
while IFS= read -r f; do
  [ -f "$f" ] || continue
  if skip "$f"; then skipped=$((skipped+1)); continue; fi
  grep -Iq . "$f" 2>/dev/null || continue
  n=$(wc -l < "$f")
  if ignored "$f"; then ig_lines=$((ig_lines+n)); ig_names="$ig_names$f"$'\n'; continue; fi
  add=$((add+n))
done < <(git ls-files --others --exclude-standard)
total=$((add+del))
echo "non-test lines: +$add -$del = $total (limit: under $limit; $skipped test, .bstack and ROADMAP.md files excluded)"
if [ -n "$ig_names" ]; then
  nf=$(printf '%s' "$ig_names" | grep -c .)
  names=$(printf '%s' "$ig_names" | sort -u | head -5 | paste -sd, - | sed 's/,/, /g')
  echo "ignored by Size ignore ($source): $ig_lines lines in $nf file$([ "$nf" = 1 ] || echo s) ($names)"
fi
[ -z "$too_broad" ] || echo "WARN: Size ignore pattern too broad, skipped: $too_broad"
if [ "$work_ign" != "$base_ign" ]; then
  echo "NOTE: ROADMAP.md has Size ignore lines that differ from the list recorded $source. Only the recorded list applies. To adopt the change: start-item.sh ${id:-<id>} --refresh-size-ignore"
fi
if [ "$total" -ge "$limit" ]; then
  waiver=""; [ -z "$id" ] || waiver="$(git rev-parse --git-dir)/bstack/evidence/$id/size-waiver.txt"
  if [ -n "$waiver" ] && [ -s "$waiver" ]; then
    echo "WAIVED: $total non-test lines is over the limit of $limit. Human waiver: $(head -1 "$waiver")"; exit 0
  fi
  echo "FAIL: split the item into parts, or ask the human whether to waive it (waive-size.sh ${id:-<id>} \"<reason>\")"; exit 1
fi
echo "PASS"
