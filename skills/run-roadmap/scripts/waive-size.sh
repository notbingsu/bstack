#!/usr/bin/env bash
# Record a human's decision to waive the 500-line limit (R7) for one item, with their reason. Splitting is the default.
# Only a human runs this, with their own reason: the orchestrator never waives, it splits or blocks the item with a note. The PR shows it.
# The waiver is local: .bstack/evidence/<id>/size-waiver.txt, which git ignores. It lifts only R7, for only this item.
# usage: waive-size.sh <item-id> "<reason>"      waive-size.sh <item-id> --clear
set -eu
id=${1:?usage: waive-size.sh <item-id> \"<reason>\" | waive-size.sh <item-id> --clear}; reason=${2:-}
here=$(cd "$(dirname "$0")" && pwd)
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
heading=$(python3 "$here/roadmap.py" get "$id" heading) || { echo "ERROR: no item [$id] in ROADMAP.md"; exit 1; }
out=".bstack/evidence/$id/size-waiver.txt"
if [ "$reason" = "--clear" ]; then rm -f "$out" "$(dirname "$out")/size-gate.txt"; echo "cleared the size waiver for $heading"; exit 0; fi
[ -n "$reason" ] || { echo "ERROR: give a reason, such as: waive-size.sh $id \"initial scaffold, no seam to split on\""; exit 1; }
case "$reason" in *$'\n'*) echo "ERROR: the reason must be one line"; exit 1;; esac
[ "${#reason}" -le 160 ] || { echo "ERROR: keep the reason under 160 characters"; exit 1; }
rm -f "$(dirname "$out")/size-gate.txt"  # snapshot-build.sh records the size result again
mkdir -p "$(dirname "$out")"; printf '%s\n' "$reason" > "$out"
echo "waived the 500-line limit for $heading: $reason"
echo "The PR will show this. To undo it: waive-size.sh $id --clear"
