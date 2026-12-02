#!/usr/bin/env bash
# Run /bstack:run-roadmap with no one watching, as a headless `claude -p`, under a dollar cap and fixed guardrails.
# Run it from the project root. The cap is the one /bstack:setup recorded (setup.py config run_budget_usd).
# With none recorded it refuses, so an unattended run never starts uncapped by accident. --no-cap says you mean it.
# The cap applies only here. An interactive session has no such limit, and I have not confirmed that the cap counts
# subagent spend. If it stops a run midway, the item stays `doing`, and running this again resumes it.
#
# Guardrails: PR merges and force pushes are denied. Bash is allowed for git, gh, python3, bash, this plugin's scripts,
# the project's own `Check:` lines from ROADMAP.md, and a few read-only tools. `Never run` in the Constraints is prose,
# so it is NOT turned into rules. Name the entrypoints to block in BSTACK_EXTRA_DENY, e.g. "Bash(.venv/bin/jev:*)".
# Every run is logged in <git-dir>/bstack/runs/<time>/ (run.jsonl, run.err, and a one-screen summary printed at the end).
#
# usage: run-unattended.sh [--no-cap] [--prompt TEXT]        env: BSTACK_EXTRA_DENY="Bash(a:*),Bash(b:*)"
set -eu
here=$(cd "$(dirname "$0")" && pwd); root=$(cd "$here/../../.." && pwd); setup="python3 $root/skills/setup/scripts/setup.py"
nocap=0; prompt="/bstack:run-roadmap"
while [ $# -gt 0 ]; do
  case "$1" in
    --no-cap) nocap=1;;
    --prompt) [ $# -ge 2 ] || { echo "ERROR: --prompt needs text"; exit 2; }; prompt=$2; shift;;
    *) echo "ERROR: unknown argument $1. usage: run-unattended.sh [--no-cap] [--prompt TEXT]"; exit 2;;
  esac
  shift
done
git rev-parse --git-dir >/dev/null 2>&1 || { echo "ERROR: not a git repo. Run this from the project root."; exit 2; }
[ -f ROADMAP.md ] || { echo "ERROR: no ROADMAP.md here. Run /bstack:run-roadmap once, interactively, to set the project up."; exit 2; }
command -v claude >/dev/null 2>&1 || { echo "ERROR: the claude CLI is not on PATH"; exit 2; }

cap=$($setup config get run_budget_usd 2>/dev/null || true)
if [ -z "$cap" ] && [ "$nocap" != 1 ]; then
  echo "REFUSED: no cost cap is recorded for unattended runs."
  echo "  Set one:  /bstack:setup   (or: $setup config set run_budget_usd <dollars>)"
  echo "  Or run uncapped on purpose:  run-unattended.sh --no-cap"
  exit 1
fi
$setup check --required --quiet || exit 1

# The project's own Check: lines become allow rules, so the verifier can run them.
checks=$(awk '/^## Constraints[[:space:]]*$/{s=1;next} /^## /{s=0} s && /^- Check:/{sub(/^- Check:[ \t]*/,""); sub(/[ \t]+$/,""); if ($0 != "") print}' ROADMAP.md \
  | grep -v '[,"]' | sed 's/^/Bash(/; s/$/:*)/' | paste -sd, - || true)
allow="Read,Write,Edit,Grep,Glob,Agent,Skill,Bash(git:*),Bash(gh:*),Bash(python3:*),Bash(bash:*),Bash($root/skills/*),Bash(mkdir:*),Bash(ls:*),Bash(cat:*),Bash(grep:*),Bash(wc:*),Bash(head:*),Bash(tail:*),Bash(diff:*),Bash(sed:*),Bash(awk:*),Bash(echo:*),Bash(cd:*),Bash(test:*)${checks:+,$checks}"
deny="Bash(git push --force:*),Bash(git push -f:*),Bash(gh pr merge:*)${BSTACK_EXTRA_DENY:+,$BSTACK_EXTRA_DENY}"

# Load the plugin from this checkout unless it is installed already, which would load it twice.
plugin_args=(--plugin-dir "$root")
if claude plugin list 2>/dev/null | grep -qE '^[[:space:]]*❯ bstack@'; then plugin_args=(); fi

log="$(git rev-parse --git-dir)/bstack/runs/$(date -u +%Y%m%dT%H%M%SZ)"; mkdir -p "$log"
if [ -n "$cap" ]; then echo "cost cap: \$$cap"; else echo "cost cap: none (--no-cap)"; fi
echo "log: $log"
rc=0
claude -p "$prompt" ${plugin_args[@]+"${plugin_args[@]}"} --permission-mode acceptEdits \
  --allowedTools "$allow" --disallowedTools "$deny" ${cap:+--max-budget-usd "$cap"} \
  --output-format stream-json --verbose > "$log/run.jsonl" 2> "$log/run.err" || rc=$?
echo "exit=$rc" > "$log/exit.txt"

python3 - "$log/run.jsonl" "$cap" <<'PY'
import json, sys
last = None
for line in open(sys.argv[1]):
    try:
        e = json.loads(line)
    except ValueError:
        continue
    if e.get("type") == "result":
        last = e
if not last:
    print("no result recorded; see run.err"); sys.exit(0)
cost = last.get("total_cost_usd") or 0
print("result: %s%s, %s turns, %.1f min, $%.2f%s" % (last.get("subtype"), " (error)" if last.get("is_error") else "", last.get("num_turns"),
      (last.get("duration_ms") or 0) / 60000, cost, " of $%s cap" % sys.argv[2] if sys.argv[2] else ""))
print(); print((last.get("result") or "")[:3000])
PY
exit "$rc"
