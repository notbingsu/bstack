#!/usr/bin/env bash
# Run right after the builder finishes, before the verifier. Records exactly which files the build touched.
# open-pr.sh stages only these files, the report, the evidence, and ROADMAP.md.
# usage: snapshot-build.sh <item-id>
set -eu
id=${1:?usage: snapshot-build.sh <item-id>}; out=".bstack/evidence/$id/files.txt"
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
mkdir -p "$(dirname "$out")"
{ git diff --name-only --no-renames HEAD; git ls-files --others --exclude-standard; } | sort -u \
  | grep -v -e '^\.bstack/' -e '^ROADMAP\.md$' > "$out" || true
n=$(grep -c . "$out" || true)
[ "$n" -gt 0 ] || { echo "ERROR: the build changed no files"; exit 1; }
echo "recorded $n files in $out"
