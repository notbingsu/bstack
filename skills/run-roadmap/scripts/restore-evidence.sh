#!/usr/bin/env bash
# Bring back the sealed evidence for an item into this worktree's .bstack/evidence/<id>/, without overwriting anything there.
# start-item.sh runs it when it resumes an item, so a new worktree or session picks up where the last one sealed.
# Restored stamps are only claims: roadmap.py recomputes the build's fingerprint, so evidence for a build that has since
# changed is seen as stale and is not used.
# usage: restore-evidence.sh <item-id>
set -eu
id=${1:?usage: restore-evidence.sh <item-id>}
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
ref="refs/bstack/evidence/$id"
git rev-parse -q --verify "$ref" >/dev/null || exit 0
ex="$(git rev-parse --git-dir)/info/exclude"; mkdir -p "$(dirname "$ex")"
grep -qxF '.bstack/evidence/' "$ex" 2>/dev/null || echo '.bstack/evidence/' >> "$ex"
n=0
while IFS= read -r f; do
  [ -n "$f" ] || continue
  [ -e "$f" ] && continue
  mkdir -p "$(dirname "$f")"; git show "$ref:$f" > "$f"; n=$((n+1))
done < <(git ls-tree -r --name-only "$ref")
[ "$n" -eq 0 ] || echo "restored $n evidence file(s) for [$id] from $ref"
