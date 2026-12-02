#!/usr/bin/env bash
# Record a human's decision to waive the 500-line limit (R7) for one item, with their reason. Splitting is the default.
# The orchestrator runs this only after the human chose "waive" when asked, with the reason they gave. The PR shows it.
# The waiver is local: <git-dir>/bstack/evidence/<id>/size-waiver.txt. It lifts only R7, for only this item.
# usage: waive-size.sh <item-id> "<reason>"      waive-size.sh <item-id> --clear
set -eu
id=${1:?usage: waive-size.sh <item-id> \"<reason>\" | waive-size.sh <item-id> --clear}; reason=${2:-}
here=$(cd "$(dirname "$0")" && pwd)
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
heading=$(python3 "$here/roadmap.py" get "$id" heading) || { echo "ERROR: no item [$id] in ROADMAP.md"; exit 1; }
out="$(git rev-parse --git-dir)/bstack/evidence/$id/size-waiver.txt"
if [ "$reason" = "--clear" ]; then rm -f "$out"; echo "cleared the size waiver for $heading"; exit 0; fi
[ -n "$reason" ] || { echo "ERROR: give a reason, such as: waive-size.sh $id \"initial scaffold, no seam to split on\""; exit 1; }
case "$reason" in *$'\n'*) echo "ERROR: the reason must be one line"; exit 1;; esac
[ "${#reason}" -le 160 ] || { echo "ERROR: keep the reason under 160 characters"; exit 1; }
mkdir -p "$(dirname "$out")"; printf '%s\n' "$reason" > "$out"
echo "waived the 500-line limit for $heading: $reason"
echo "The PR will show this. To undo it: waive-size.sh $id --clear"
