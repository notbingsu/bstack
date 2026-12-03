#!/usr/bin/env bash
# Collect a redacted diagnostic trace of where a bstack run is stuck. Writes one text file and prints its path.
# It reads bstack's own state (roadmap, reports, evidence, git metadata) and tool versions.
# It never reads source files, .env files, or Claude Code transcripts. Read the file before you share it.
# usage: trace.sh [item-id]      (default: the first item that is not done)
set -u
here=$(cd "$(dirname "$0")" && pwd); root=$(cd "$here/../../.." && pwd)
rm_="python3 $root/skills/run-roadmap/scripts/roadmap.py"; verify="$root/skills/verify/scripts"
id=${1:-$($rm_ next 2>/dev/null | cut -f1)}; [ "$id" = "none" ] && id=""
ts=$(date -u +%Y%m%dT%H%M%SZ)
if git rev-parse --git-dir >/dev/null 2>&1; then dir="$(git rev-parse --git-dir)/bstack"; else dir="."; fi
mkdir -p "$dir"; out="$dir/trace-$ts.txt"

redact() {
  sed -E \
    -e "s#${HOME//#/\\#}#~#g" \
    -e 's#(gh[pousr])_[A-Za-z0-9]{20,}#<redacted-token>#g' \
    -e 's#github_pat_[A-Za-z0-9_]{20,}#<redacted-token>#g' \
    -e 's#sk-[A-Za-z0-9_-]{20,}#<redacted-key>#g' \
    -e 's#AKIA[0-9A-Z]{16}#<redacted-key>#g' \
    -e 's#([Bb]earer )[A-Za-z0-9._~+/=-]+#\1<redacted>#g' \
    -e 's#(://)[^/@[:space:]]+@#\1<redacted>@#g' \
    -e 's#([A-Za-z_-]*([Kk][Ee][Yy]|[Tt][Oo][Kk][Ee][Nn]|[Ss][Ee][Cc][Rr][Ee][Tt]|[Pp][Aa][Ss][Ss][A-Za-z]*)[A-Za-z_-]*[=:][[:space:]]*)[^[:space:]]+#\1<redacted>#g'
}
section() { printf '\n== %s ==\n' "$1"; }
run() { printf '$ %s\n' "$*"; "$@" 2>&1 | head -${LINES_MAX:-60}; }

{
  echo "bstack trace $ts  item: ${id:-none}"
  section "bstack"; grep -E '"(name|version)"' "$root/.claude-plugin/plugin.json" 2>/dev/null
  section "environment"
  uname -sr; python3 --version 2>&1; git --version 2>&1; gh --version 2>&1 | head -1
  if gh auth status >/dev/null 2>&1; then echo "gh: logged in"; else echo "gh: NOT logged in (or not installed)"; fi
  section "git"
  if git rev-parse --git-dir >/dev/null 2>&1; then
    echo "branch: $(git symbolic-ref --short -q HEAD || echo DETACHED)"
    echo "upstream: $(git rev-parse --abbrev-ref '@{u}' 2>/dev/null || echo none)"
    run git status --porcelain
    run git log --oneline -5
    run git branch --list 'bstack/*'
    run git remote -v
  else
    echo "NOT A GIT REPO"
  fi
  section "roadmap lint"; run $rm_ lint
  section "roadmap next"; run $rm_ next
  section "next action"; run $rm_ next-action
  section "items not done"
  [ -f ROADMAP.md ] && awk '
    function flush() { if (b != "" && b !~ /- Status: done/) printf "%s", b; b = "" }
    /^### \[/ { flush(); item = 1 }
    /^## /     { flush(); item = 0 }
    item       { b = b $0 "\n" }
    END        { flush() }' ROADMAP.md | head -80
  section "setup"; run python3 "$root/skills/setup/scripts/setup.py" check
  section "item status (derived from git and GitHub)"; run $rm_ status
  if [ -n "$id" ]; then
    section "item $id artifacts"
    ls -la ".bstack/reports/$id.md" ".bstack/evidence/$id" 2>&1 | head -30
    section "R8 report check"; run bash "$verify/check-report.sh" "$id"
    section "R9 verification check"; run bash "$verify/check-verification.sh" "$id"
    section "R11 PR body check"; run bash "$verify/check-pr-body.sh" "$id"
    section "verification verdict"; grep -m1 '^Verdict:' ".bstack/evidence/$id/verification.md" 2>&1
  fi
} 2>&1 | redact > "$out"
echo "$out"
