#!/usr/bin/env bash
# Run right after the verifier finishes. Seals the evidence: ties the verification to the build it checked, and stores a copy
# that every worktree of this clone can see.
#  - Refuses if the build changed after snapshot-build.sh (the verifier edited code, or someone did while it ran).
#  - Writes verified-fingerprint.txt. open-pr.sh refuses unless it equals the build's current fingerprint.
#  - Copies .bstack/evidence/<id>/ into a commit on refs/bstack/evidence/<id> in the common git dir. Each seal is a new commit
#    on the last one, so the history of verdicts is kept, and three FAIL verdicts in a row can be counted across sessions.
# The ref is local. Nothing is pushed: raw check output can hold paths and secrets. To share it: git push origin refs/bstack/evidence/<id>
# usage: seal-evidence.sh <item-id>
set -eu
id=${1:?usage: seal-evidence.sh <item-id>}
here=$(cd "$(dirname "$0")" && pwd)
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
evd=".bstack/evidence/$id"
[ -f "$evd/verification.md" ] || { echo "ERROR: missing $evd/verification.md; the verifier has not finished"; exit 2; }
python3 "$here/roadmap.py" stamp "$id" verified > /dev/null || { python3 "$here/roadmap.py" stamp "$id" verified; exit 1; }
fp=$(cat "$evd/verified-fingerprint.txt")
v=$(grep -m1 '^Verdict:' "$evd/verification.md" | sed -E 's/^Verdict:[[:space:]]*([A-Z]+).*/\1/')
case "$v" in PASS|FAIL|INCONCLUSIVE) ;; *) echo "ERROR: no verdict in $evd/verification.md"; exit 1;; esac

tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
export GIT_INDEX_FILE="$tmp/index"
git add -f -A -- "$evd"
tree=$(git write-tree)
unset GIT_INDEX_FILE
ref="refs/bstack/evidence/$id"
parent=$(git rev-parse -q --verify "$ref" || true)
export GIT_AUTHOR_NAME=${GIT_AUTHOR_NAME:-bstack} GIT_AUTHOR_EMAIL=${GIT_AUTHOR_EMAIL:-bstack@localhost}
export GIT_COMMITTER_NAME=${GIT_COMMITTER_NAME:-bstack} GIT_COMMITTER_EMAIL=${GIT_COMMITTER_EMAIL:-bstack@localhost}
commit=$(git commit-tree "$tree" ${parent:+-p "$parent"} -m "bstack evidence [$id] $fp verdict=$v")
git update-ref "$ref" "$commit"
echo "sealed [$id]: verdict $v, build ${fp:0:10}, stored as $ref"
