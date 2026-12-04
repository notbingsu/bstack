# bstack

A Claude Code plugin that runs a roadmap through a **builder**, an independent **verifier**, and a **pull request for human review**. It keeps your taste, your verification rules and your controls in separate files, so the agent that writes the code never grades its own work.

You write a linear `ROADMAP.md`. bstack takes the first item that is not done, builds it, verifies it, and opens a PR. You review and merge. It then moves to the next item.

## How it works

```
ROADMAP.md  ->  builder  ->  verifier  ->  PR for you  ->  you merge  ->  next item
 (you write)   (taste)      (rules,        (report +        (bstack never
                            evidence)      verification)     merges)
```

- **The builder** reads your taste (`bstack:taste`) and nothing about the checks. It makes the smallest change that meets the item's `Done when`, and writes a short build report: What changed and Tradeoffs.
- **The verifier** is a fresh agent that reads only the rules (`bstack:verify`), never the taste. It runs the rules and the project's checks, saves the raw output locally, and writes a short Verification section.
- **The PR body** is a one-minute briefing of at most 40 lines: Why (from the item), What changed, Tradeoffs, Verification. A script assembles it and rule R11 refuses a longer one. The raw evidence stays on your machine. You review the PR; CI covers whatever CI covers.
- **The orchestrator asks, then does.** `roadmap.py next-action` prints the one thing to do now (start, build, snapshot, verify, seal, open the PR, wait, stop). The state machine is code with tests, not prose, so a new session or a crash resumes from the same answer.
- **Verification is bound to the build.** Each build has a fingerprint: the base commit, the content of every file that ships, and the report. The snapshot, the seal and the PR each stamp it. `open-pr.sh` refuses unless the sealed verification matches the build as it is now, so evidence can never be older than the code, and a verifier that edits code cannot be sealed.
- **Progress lives in git.** `ROADMAP.md` is only the spec. An item's status, base and PR are read back from its branch and pull request every time, so there is no stored status to go stale, and any checkout or worktree gives the same answer.

## Requirements

- Claude Code
- `git`, with an `origin` remote you can push to
- `gh`, logged in (`gh auth login`)
- `python3` (tested on 3.9; standard library only)

## Try it

Install from this repository (Claude Code 2.1.275 or later):

```
/plugin install bstack --marketplace notbingsu/bstack
```

Or load a local checkout while you develop it:

```
claude --plugin-dir /path/to/bstack
```

Then, in the project you want to work on:

1. Run `/bstack:setup`. It checks that `git`, `origin` and your GitHub login and push access work, walks you through any fix, and lists integrations that are planned but not built yet. Keep the working tree clean.
2. Run `/bstack:run-roadmap`. With no `ROADMAP.md`, bstack surveys the repo and creates one for you (see below), then stops so you can read it.
3. Read the Constraints it wrote, fix anything wrong, and add your first item. Describe it to `/bstack:add-item`, or write it by hand. Each item needs a checkable `Done when`.
4. Run `/bstack:run-roadmap` again.

Check the file any time with `python3 skills/run-roadmap/scripts/roadmap.py lint`.

## Setup and connections

`/bstack:setup` runs one check per **connector**. Each connector is a JSON file in `skills/setup/connectors/`.

| Connector | Status | What the check proves |
| --- | --- | --- |
| Python 3.9+ | required | the scripts can run |
| git | required | you are in a repo with a commit and an `origin` remote |
| GitHub | required | `gh` is installed and logged in, and you can push to `origin` |
| Linear | **planned, not built** | nothing yet |
| Notion | **planned, not built** | nothing yet |

Setup never reports a planned connector as working. It lists them, says what they are for, and creates nothing. When one is built, it becomes a new file in `connectors/` with real checks, and `/bstack:setup` picks it up.

It never asks for a token in the chat and never reads `.env`. A connector that needs a secret names the environment variable, and the check only tests that it is set. The saved result in `.git/bstack/setup.json` has statuses only. `/bstack:run-roadmap` runs the required checks before it builds, so a missing login stops the run before a builder is spent.

## Permissions for subagents

A plugin cannot grant permissions, so the builder, verifier and initializer ask before each edit or script unless your settings allow it. `/bstack:setup` offers to add the rules in `skills/setup/permissions.json` to `.claude/settings.local.json` (just you) or `.claude/settings.json` (shared). It asks first, only adds rules, and a second run changes nothing. It allows file edits, read-only git, `git add`, `git commit` and bstack's own scripts, and denies force push and `gh pr merge`. `git push` and `gh pr create` still ask. Check without writing: `python3 skills/setup/scripts/setup.py permissions check`.

## Unattended runs and cost

`/bstack:setup` asks for a **dollar cap** for unattended runs, and you choose the figure. bstack has no default. It is stored locally in `.git/bstack/config.json`. Change it with `python3 skills/setup/scripts/setup.py config set run_budget_usd <dollars>`.

`skills/run-roadmap/scripts/run-unattended.sh` is how you use it. Run it from the project root. It starts `/bstack:run-roadmap` as a headless `claude -p` with `--max-budget-usd` set to your cap, and it:

- **refuses to start** when no cap is recorded, unless you pass `--no-cap`
- **runs the required setup checks first**, so a missing login stops the run before anything is spent
- **denies PR merges and force pushes**, and allows only git, `gh`, python3, bash, this plugin's scripts, your `Check:` lines and a few read-only tools
- **logs every run** in `.git/bstack/runs/<time>/` and prints the result, the cost and the final reply at the end

### Watching a PR through review and merge

One pass stops at `wait-review`. Add `--watch` to keep going until the roadmap is finished:

```
run-unattended.sh --watch [--interval SECONDS] [--max-hours N]
```

Between passes it asks `roadmap.py next-action` every `--interval` seconds (default 300, minimum 60). That reads git and GitHub and makes no model call. A model pass starts only when there is work:

- **Changes requested after the last push:** a rework pass, with the review comments in its prompt (shown in the log as `passing N review comment(s) to the builder`).
- **The PR merged:** a pass that begins the next item.

It exits 0 when every item is done. It exits 1 on `blocked`, `block` or `fix-roadmap`, when the cap is spent, when `--max-hours` passes, when a pass fails, or when a pass leaves the state unchanged. The cap covers all passes together, and each pass gets only what is left. It never runs `gh pr merge`. Polling every 5 minutes costs about 1 to 2 `gh` calls per poll against GitHub's 5,000 an hour, and a review waits at most 5 minutes to be seen.

What the cap does not do:

- **It does not limit an interactive session.** Claude Code has no budget flag there, and a plugin cannot add one. Your own plan limits and `/cost` are the control.
- **It may not bound the whole run.** I have not confirmed that the cap counts subagent spend.
- **If it stops a run midway, the item stays `doing`.** Running the script again resumes it.
- **`Never run` is not turned into rules**, because it is prose. Name entrypoints to block in `BSTACK_EXTRA_DENY`, for example `BSTACK_EXTRA_DENY="Bash(.venv/bin/jev:*)"`.

## First use

bstack is the same on every repo. What differs per repo goes into the **Constraints** of its `ROADMAP.md`, and you do not write that by hand. On first use the `bstack:initializer` agent runs `survey.py`, a read-only script that gathers facts, then creates the roadmap with `roadmap.py init`.

The survey finds:

- lockfiles and files with a generated marker (`@generated`, `DO NOT EDIT`, `Code generated by`), which become the `Size ignore` line
- the stack, and the project's own checks: from a `Checks:` line in `AGENTS.md` or `CLAUDE.md` first, else inferred from `pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod` or a `Makefile` (tests, lint and type checks only, never build or deploy)
- secret files and `.env` key names (never values), and whether git ignores them
- signs that the project acts on the real world: trading, payments, messaging, cloud, calendar, paid APIs, browser automation, and its entrypoints
- rules in your instruction files, such as "do not commit or push unless asked"
- gaps: no remote, a dirty tree, no tests, no CI, a secret that is not ignored

From that it writes Constraints with fixed keys: `Stack`, `Check` (one command each, run by the verifier), `Size ignore` (lockfiles and generated code that do not count toward the 500-line limit), `Never run`, `Never read`, `Override` (for example, that bstack may commit and open PRs despite your `AGENTS.md`) and `Note`. Gaps go to the Inbox. For an empty repo it asks you for a one-line goal.

The `Size ignore` list is recorded when each item starts, so it applies to the very first item even though `ROADMAP.md` is not committed yet, and a build cannot add to its own list. To change it mid-item, edit the line and run `start-item.sh <id> --refresh-size-ignore`.

It does not run your code or your checks, so their baseline is unknown until the first item is verified. It never overwrites an existing `ROADMAP.md`. Because `Never run` protects real accounts, read those lines before your first item.

## The roadmap

One file, read top to bottom. Items look like this:

```
### [3] Short imperative title
- Status: todo
- Why: one line on what this unlocks
- Done when: a checkable predicate
- Verify: `command that exits 0` (optional)
- Notes: (optional) anything you want the builder to know
```

- **Statuses are derived, never stored.** `roadmap.py status` reads them from git and GitHub:

  | Status | What git shows |
  | --- | --- |
  | `todo` | no `bstack/<id>-…` branch, or its PR was closed without merging |
  | `doing` | a branch with no PR yet, or a PR with changes requested after the last push |
  | `review` | a PR is open |
  | `done` | the PR merged, or a commit titled `[<id>] …` is on the default branch |
  | `blocked` | `Status: blocked` in the file, with `Notes` saying why. Set it back to `todo` to unblock |

  Only `blocked`, and `Status: done` as a manual pin, live in the file, because git cannot know them. Any other `Status` left in an older roadmap is ignored.
- **`Tracker:`** in Constraints defaults to `git`. `linear` and `notion` are not built, so they fall back to git with a warning.
- **No GitHub?** With no `origin`, or `gh` missing or logged out, status comes from git alone and a `WARN` says so. A merged PR is still found by its commit title. An open or closed PR is not visible.
- **Order matters.** Items run in file order, and an item cannot start until the one before it is merged.
- **Size.** A build must stay under 500 non-test lines. A bigger item is split into parts `[3.1]`, `[3.2]` before it starts. The size is checked right after the build, before a verifier is spent. Splitting is the default and nobody is asked. If splitting would only add complexity, the item is marked `blocked` with a note saying why. bstack never waives the limit itself. To accept a big build, run `waive-size.sh <id> "<reason>"` yourself and set the item back to `todo`. The waiver covers only that item, and the PR shows it with your reason.
- **Parked** at the bottom is never worked. You move lines up into Items when you choose.
- **Only `roadmap.py` changes an item's fields.** It refuses an edit that would leave the file invalid, and writes by replacing the file whole, so a crash cannot leave half of one.

## What bstack writes to your repo

| Path | What | Committed |
| --- | --- | --- |
| `ROADMAP.md` | splits, `Notes`, `blocked`. Never status, `Base` or `PR` | only if you commit it. Edits you leave dirty ride into the next PR |
| `.bstack/reports/<id>.md` | the build report | yes |
| `refs/bstack/evidence/<id>` | a sealed copy of the folder below, one commit per verification, so every worktree sees it and the verdict history is kept | no, local only: nothing pushes it. To share it: `git push origin refs/bstack/evidence/<id>` |
| `.bstack/evidence/<id>/` | raw check outputs, `verification.md`, `files.txt`, `size-ignore.txt`, `size-gate.txt` and three fingerprint stamps | no, local only: git ignores it through `.git/info/exclude`, which is never committed |
| `bstack/<id>-<slug>` | one git branch per item | pushed to `origin` |
| `.git/bstack/setup.json` | the last setup result: status only, no secrets, no command output | no, local only |
| `.git/bstack/trace-*.txt` | help traces, see below | no, never |

The builder may create **no other `.md` file**. Rule R6 checks that.

**bstack never:** merges a PR, force-pushes, deletes a branch, or commits a file that looks like a secret. It stages only the files the build touched, plus the report and `ROADMAP.md`. Anything else left dirty is reported and left alone.

## The rules the verifier checks

| ID | Rule |
| --- | --- |
| R6 | The build adds no `.md` file except its own report |
| R7 | The build changes under 500 non-test lines (added + deleted). Lockfiles and generated code listed in `Size ignore:` do not count, and the PR shows how many lines were ignored. A waiver you record turns a failure into `WAIVED`, shown with your reason |
| R8 | The report has exactly What changed (at most 6 bullets, no code details) and Tradeoffs (at most 3 bullets, each `X over Y: cost`). Its id is a roadmap item with no parts |
| R9 | The verification file has the required shape and every row points at a real local evidence file |
| R10 | `ROADMAP.md` lints clean |
| R11 | The PR body is at most 40 lines, with only the headings Why, What changed, Tradeoffs, Verification, none empty |

It also runs the project's `Check:` commands and the item's own `Verify:` command, and exercises the change as a user would. The PR shows one table: the rules as one row, then each other check with its result and where its raw output is saved. Checks CI already runs go on one line. Anything it could not run is named under `Not run:`. A confident report with no evidence paths fails R9.

## Skills, agents, scripts

| | |
| --- | --- |
| `/bstack:setup` | checks and fixes the connections bstack needs, see below |
| `/bstack:add-item` | turns a requirement you describe into roadmap items with a checkable `Done when`, sized so each is one reviewable change. It shows you the exact text and adds nothing until you confirm, every time |
| `/bstack:run-roadmap` | the orchestrator: preflight, read status, pick, build, verify, open the PR |
| `/bstack:help` | when you are stuck, see below |
| `bstack:taste` | your code and writing preferences, read by the builder only |
| `bstack:verify` | the rules, methods and report shape, read by the verifier only |
| `bstack:builder`, `bstack:verifier` | the two working subagents |
| `bstack:initializer` | first-use agent: surveys the repo and creates `ROADMAP.md` |
| `roadmap.py` | `init`, `lint`, `status`, `next`, `next-action`, `get`, `feedback`, `add`, `set`, `note`, `split`, `fingerprint`, `fresh`, `stamp` |
| `survey.py` | read-only facts about a repo, used by the initializer |
| `setup.py` | the connection checker behind `/bstack:setup`; one JSON file per connector |
| `start-item.sh`, `snapshot-build.sh`, `open-pr.sh` | clean-tree branch start, the build's file list, the PR |
| `waive-size.sh` | for you, never the orchestrator: records your waiver of the size rule for one item, with your reason |
| `seal-evidence.sh`, `restore-evidence.sh` | tie the verification to the build it checked, and share it between worktrees, see below |
| `run-unattended.sh` | runs the roadmap headless under your cost cap and fixed guardrails, and logs the run. `--watch` keeps going through review and merge |

## Make it yours

- **Constraints.** Generated for you on first use. Edit them any time. The agents read them before they act.
- **Taste.** Edit `skills/taste/SKILL.md`. Add a rule only after a real correction. It starts empty.
- **Rules.** Add a row to the table in `skills/verify/SKILL.md` with a command that exits non-zero on a violation. A rule with no command belongs in taste.
- **Review mode.** `Review: human` is the only working mode. `auto` is reserved.

## Getting help

If you are unsure or stuck, type `/bstack:help` and say what you were trying to do. It collects a **trace**, finds where the run stopped, and gives you the commands to fix it.

The trace is one text file in `.git/bstack/`. It holds tool versions, the git state (branch, status, last commits, remotes), the output of `roadmap.py lint`, `next` and `status`, the roadmap items that are not done, and the checks on the current item's report. Tokens, keys, bearer headers, credentials in URLs and your home path are redacted before it is written.

It never reads source files, `.env` files or your Claude Code transcripts. Open the file and read it before you share it anywhere. If the trace does not explain the problem, `/bstack:help` can draft a bug report for you to review and file yourself. It never files one on its own.

## Status

Early, version 0.0.1. Honest limits:

- The scripts have an automated test suite (`python3 -m unittest discover -s tests`, standard library only) that runs them in scratch git repos against a stub `gh`. **Nothing has run against real GitHub yet.** The orchestrator's prose, and the builder and verifier agents, are not covered by it.
- The verifier's independence is a convention. It has `Bash`, so a prompt, not a sandbox, stops it editing code.
- PRs are not stacked. The next item waits for the previous merge.
- No fully automated review mode. A human merges every PR.
- Redaction is pattern-based. It will miss secrets in unusual formats, which is why you read the trace first.

## License

MIT. See `LICENSE`.
