#!/usr/bin/env bash
# Print the PR body for an item: Why (from the roadmap item), the build report, then Verification. open-pr.sh uses this.
# A Tradeoffs section that only says "- None" is left out.
# usage: render-pr-body.sh <item-id>
set -eu
id=${1:?usage: render-pr-body.sh <item-id>}
here=$(cd "$(dirname "$0")" && pwd)
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo" >&2; exit 2; }
rpt=".bstack/reports/$id.md"; ver="$(git rev-parse --git-dir)/bstack/evidence/$id/verification.md"
for f in "$rpt" "$ver"; do [ -f "$f" ] || { echo "ERROR: missing $f" >&2; exit 2; }; done
why=$(python3 "$here/roadmap.py" get "$id" why)
body=$(
  [ -z "$why" ] || printf '## Why\n\n%s\n\n' "$why"
  awk '
    /^## / { cur = $0 }
    { line[NR] = $0; sec[NR] = cur }
    END {
      n = 0; real = 0
      for (i = 1; i <= NR; i++)
        if (sec[i] == "## Tradeoffs" && line[i] != "## Tradeoffs" && line[i] ~ /[^[:space:]]/) { n++; if (line[i] !~ /^- None\.?$/) real++ }
      for (i = 1; i <= NR; i++) { if (sec[i] == "## Tradeoffs" && n > 0 && real == 0) continue; print line[i] }
    }' "$rpt"
  printf '\n## Verification\n\n'
  cat "$ver"
)
printf '%s\n' "$body" | cat -s
