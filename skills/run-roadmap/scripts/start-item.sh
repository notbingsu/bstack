#!/usr/bin/env bash
# First step of an item: require a clean tree, then create the item's branch from the current base branch.
# If the item's branch already exists (rework, or a pass that died midway), switch to it instead. Its ROADMAP.md is newer than the base's.
# Only ROADMAP.md may be dirty. It carries onto the branch and ships in the PR.
# usage: start-item.sh <item-id>        prints base_branch and base_sha for a new branch
set -eu
id=${1:?usage: start-item.sh <item-id>}
here=$(cd "$(dirname "$0")" && pwd)
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
cur=$(git symbolic-ref --short -q HEAD) || { echo "ERROR: detached HEAD; check out the base branch"; exit 2; }
case "$cur" in
  "bstack/$id"|"bstack/$id-"*) echo "branch: $cur (already on it; rework round, keep the base recorded in ROADMAP.md)"; exit 0;;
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
  echo "branch: $existing (resumed; re-read ROADMAP.md, this branch has the item's latest state; keep its recorded Base)"; exit 0
fi
base_sha=$(git rev-parse HEAD)
git switch -q -c "$branch"
echo "branch: $branch"; echo "base_branch: $cur"; echo "base_sha: $base_sha"
