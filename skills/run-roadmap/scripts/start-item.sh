#!/usr/bin/env bash
# First step of an item: require a clean tree, then create the item's branch from the current base branch.
# If the item's branch already exists (rework, or a pass that died midway), switch to it instead. Its ROADMAP.md is newer than the base's.
# Only ROADMAP.md may be dirty. It carries onto the branch and ships in the PR.
# It also records the `Size ignore:` list that R7 will use for this item, in .bstack/evidence/<id>/size-ignore.txt (local only: git ignores it).
# That is the moment the human's roadmap is trusted and the builder has not run, so the first item works with a roadmap
# that is not committed yet, and a build cannot add to its own list. A recorded list is kept for the life of the item.
# usage: start-item.sh <item-id> [--refresh-size-ignore]    prints base_branch and base_sha for a new branch
#   --refresh-size-ignore  record the list again from the working-tree ROADMAP.md (after you edited Size ignore)
set -eu
id=${1:?usage: start-item.sh <item-id> [--refresh-size-ignore]}; refresh=${2:-}
here=$(cd "$(dirname "$0")" && pwd)
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }

# Keep the evidence out of git without touching the project: .git/info/exclude is local and never committed.
ex="$(git rev-parse --git-dir)/info/exclude"; mkdir -p "$(dirname "$ex")"
grep -qxF '.bstack/evidence/' "$ex" 2>/dev/null || echo '.bstack/evidence/' >> "$ex"
# record_size_ignore <work|head>: work = the working-tree roadmap (a new item), head = the committed one (an existing branch)
record_size_ignore() {
  local evd out src from; evd=".bstack/evidence/$id"; out="$evd/size-ignore.txt"; from=$1
  if [ "$refresh" = --refresh-size-ignore ]; then from=work; elif [ -f "$out" ]; then return 0; fi
  mkdir -p "$evd"; src=$(mktemp)
  rm -f "$evd/size-gate.txt"  # the rule changed, so the recorded size result is out of date
  if [ "$from" = head ] && git cat-file -e HEAD:ROADMAP.md 2>/dev/null; then git show HEAD:ROADMAP.md > "$src"
  elif [ -f ROADMAP.md ]; then cp ROADMAP.md "$src"; else : > "$src"; fi
  python3 "$here/roadmap.py" --file "$src" size-ignore > "$out.tmp" && mv "$out.tmp" "$out"
  rm -f "$src"; echo "size_ignore: $(grep -c . "$out" || true) pattern(s) recorded for R7"
}

cur=$(git symbolic-ref --short -q HEAD) || { echo "ERROR: detached HEAD; check out the base branch"; exit 2; }
case "$cur" in
  "bstack/$id"|"bstack/$id-"*) bash "$here/restore-evidence.sh" "$id"; record_size_ignore head; echo "branch: $cur (already on it; rework round, keep the base recorded in ROADMAP.md)"; exit 0;;
  bstack/*) echo "ERROR: on $cur. Switch to the base branch first, after its PR is merged."; exit 1;;
esac
branch=$(bash "$here/branch-name.sh" "$id") || exit 1
dirty=$(git status --porcelain | grep -vE '^.. ROADMAP\.md$' || true)
if [ -n "$dirty" ]; then
  echo "ERROR: working tree has changes that are not this item's. Commit, stash, or remove them first:"
  printf '%s\n' "$dirty"; exit 1
fi
existing=$(git for-each-ref --format='%(refname:short)' "refs/heads/bstack/$id" "refs/heads/bstack/$id-*" | head -1)
if [ -n "$existing" ]; then
  git switch -q "$existing"
  bash "$here/restore-evidence.sh" "$id"
  record_size_ignore head
  echo "branch: $existing (resumed; re-read ROADMAP.md, this branch has the item's latest state; keep its recorded Base)"; exit 0
fi
base_sha=$(git rev-parse HEAD)
git switch -q -c "$branch"
record_size_ignore work
echo "branch: $branch"; echo "base_branch: $cur"; echo "base_sha: $base_sha"
