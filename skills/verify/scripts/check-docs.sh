#!/usr/bin/env bash
# R6: the build adds no .md files except .bstack/reports/<id>.md
# usage: check-docs.sh <item-id> [base=HEAD]
id=${1:?usage: check-docs.sh <item-id> [base]}; base=${2:-HEAD}
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
new=$( { git diff --name-only --diff-filter=A --no-renames "$base"; git ls-files --others --exclude-standard; } | sort -u )
bad=$(printf '%s\n' "$new" | grep -iE '\.(md|mdx|markdown)$' | grep -v -e "^\.bstack/reports/$id\.md$" -e '^ROADMAP\.md$')
if [ -n "$bad" ]; then
  echo "FAIL: new markdown files outside the build report:"; printf '%s\n' "$bad"; exit 1
fi
extra=$(find ".bstack/evidence/$id" -name '*.md' ! -name verification.md 2>/dev/null)
if [ -n "$extra" ]; then echo "FAIL: markdown in the evidence folder besides verification.md:"; printf '%s\n' "$extra"; exit 1; fi
echo "PASS: no new .md files besides .bstack/reports/$id.md"
