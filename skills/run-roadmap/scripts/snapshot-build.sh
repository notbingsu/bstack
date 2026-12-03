#!/usr/bin/env bash
# Run right after the builder finishes, before the verifier. It does four things:
#  1. records exactly which files the build touched, against the base commit, so it still works after the build is committed
#  2. stamps the build's fingerprint (build-fingerprint.txt), the build the verifier is about to be shown
#  3. runs the size rule and saves the result (size-gate.txt), so an oversized build is caught before a verifier is spent
#  4. removes any earlier verification, because it was for a different build (the sealed copy in git keeps it)
# open-pr.sh stages only the recorded files, the report, and ROADMAP.md. The folder is .bstack/evidence/<id>/, which git ignores.
# usage: snapshot-build.sh <item-id>
set -eu
id=${1:?usage: snapshot-build.sh <item-id>}
here=$(cd "$(dirname "$0")" && pwd); verify="$here/../../verify/scripts"
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo"; exit 2; }
# Keep the evidence out of git without touching the project: .git/info/exclude is local and never committed.
ex="$(git rev-parse --git-dir)/info/exclude"; mkdir -p "$(dirname "$ex")"
grep -qxF '.bstack/evidence/' "$ex" 2>/dev/null || echo '.bstack/evidence/' >> "$ex"
evd=".bstack/evidence/$id"; out="$evd/files.txt"
mkdir -p "$evd"
base=$(python3 "$here/roadmap.py" get "$id" base | sed 's/^.*@ *//')
[ -n "$base" ] || base=HEAD
{ git diff --name-only --no-renames "$base"; git ls-files --others --exclude-standard; } | sort -u \
  | grep -v -e '^\.bstack/' -e '^ROADMAP\.md$' > "$out" || true
n=$(grep -c . "$out" || true)
[ "$n" -gt 0 ] || { echo "ERROR: the build changed no files"; rm -f "$out"; exit 1; }
rm -f "$evd/verification.md" "$evd/verified-fingerprint.txt"
python3 "$here/roadmap.py" stamp "$id" build >/dev/null
rc=0; bash "$verify/check-size.sh" "$base" 500 "$id" > "$evd/size-gate.txt" 2>&1 || rc=$?
case "$rc" in
  0) if grep -q '^WAIVED' "$evd/size-gate.txt"; then res=WAIVED; else res=PASS; fi;;
  1) res=FAIL;;
  *) res=ERROR;;
esac
echo "RESULT: $res" >> "$evd/size-gate.txt"
echo "recorded $n files in $out; size gate: $res"
