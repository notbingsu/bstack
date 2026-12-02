#!/usr/bin/env bash
# Final step of every item: commit it on its own branch and open (or refresh) a PR for human review.
# Stages only: the files in files.txt (from snapshot-build.sh), the report, and ROADMAP.md.
# The evidence stays local in <git-dir>/bstack/evidence/<id>/ and is never committed.
# The PR body is rendered by render-pr-body.sh (Why, the report, Verification) and must pass R11. Never merges.
# usage: open-pr.sh <item-id> [--dry-run]     env: BASE_BRANCH=<branch to open the PR against>
set -eu
id=${1:?usage: open-pr.sh <item-id> [--dry-run]}; dry=${2:-}
here=$(cd "$(dirname "$0")" && pwd); verify="$here/../../verify/scripts"
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
rpt=".bstack/reports/$id.md"; evd="$(git rev-parse --git-dir)/bstack/evidence/$id"; ver="$evd/verification.md"
branch=$(git symbolic-ref --short -q HEAD || true)
case "$branch" in "bstack/$id"|"bstack/$id-"*) ;; *) echo "ERROR: not on this item's branch (bstack/$id-<slug>). Run start-item.sh $id first."; exit 1;; esac
for f in "$rpt" "$ver" "$evd/files.txt"; do [ -f "$f" ] || { echo "ERROR: missing $f"; exit 2; }; done
rm_="python3 $here/roadmap.py"
$rm_ lint || exit 1
[ "$($rm_ get "$id" status)" = "review" ] || { echo "ERROR: item [$id] must be 'review' before opening the PR: roadmap.py set $id status review"; exit 1; }
bash "$verify/check-report.sh" "$id" || exit 1
bash "$verify/check-verification.sh" "$id" || exit 1
bash "$verify/check-pr-body.sh" "$id" || exit 1
case "$(grep -m1 '^Verdict:' "$ver")" in *FAIL*) echo "ERROR: verifier verdict is FAIL; fix before opening a PR"; exit 1;; esac
title=$($rm_ get "$id" heading)

dirty=$( { git diff --name-only --no-renames HEAD; git ls-files --others --exclude-standard; } | sort -u )
want=$( { grep . "$evd/files.txt"; echo "$rpt"; echo ROADMAP.md; } | sort -u )
stage=$(printf '%s\n' "$dirty" | grep -Fxf <(printf '%s\n' "$want") || true)
left=$(printf '%s\n' "$dirty" | grep -vFxf <(printf '%s\n' "$want") | grep . || true)
secret=$(printf '%s\n' "$stage" | grep -E '(^|/)(\.env[^/]*|.*\.pem|.*\.key|id_rsa[^/]*|credentials[^/]*)$' || true)
[ -z "$secret" ] || { echo "ERROR: refusing to commit possible secrets (add to .gitignore or remove):"; printf '%s\n' "$secret"; exit 1; }
if [ -n "$left" ]; then echo "WARN: left uncommitted, not part of this build:" >&2; printf '%s\n' "$left" | sed 's/^/  /' >&2; fi

body=$(mktemp); trap 'rm -f "$body"' EXIT
bash "$here/render-pr-body.sh" "$id" > "$body"
if [ "$dry" = "--dry-run" ]; then
  echo "branch: $branch"; echo "title:  $title"; echo "would stage:"; printf '%s\n' "$stage" | sed 's/^/  /'
  echo "----- PR body -----"; cat "$body"; exit 0
fi

printf '%s\n' "$stage" | while IFS= read -r f; do [ -z "$f" ] || git add -- "$f"; done
git diff --cached --quiet || git commit -q -m "$title"
git push -q -u origin "$branch"
args=(); [ -n "${BASE_BRANCH:-}" ] && args+=(--base "$BASE_BRANCH")
if gh pr view "$branch" >/dev/null 2>&1; then
  gh pr edit "$branch" --title "$title" --body-file "$body" >/dev/null
else
  gh pr create --head "$branch" --title "$title" --body-file "$body" ${args[@]+"${args[@]}"} >/dev/null
fi
url=$(gh pr view "$branch" --json url -q .url)

# Record the PR on the item and push it, so the PR carries it and the tree stays clean.
if [ "$($rm_ get "$id" pr)" != "$url" ]; then
  $rm_ set "$id" pr "$url"
  git add ROADMAP.md && git commit -q -m "[$id] record PR" && git push -q origin "$branch"
fi
echo "$url"
