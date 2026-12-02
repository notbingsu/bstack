# bstack

A Claude Code plugin that runs a roadmap through a **builder**, an independent **verifier**, and a **pull request for human review**. It keeps your taste, your verification rules and your controls in separate files, so the agent that writes the code never grades its own work.

You write a linear `ROADMAP.md`. bstack takes the first item that is not done, builds it, verifies it, and opens a PR. You review and merge. It then moves to the next item.

## How it works

```
ROADMAP.md  ->  builder  ->  verifier  ->  PR for you  ->  you merge  ->  next item
 (you write)   (taste)      (rules,        (report +        (bstack never
                            evidence)      verification)     merges)
```

- **The builder** reads your taste (`bstack:taste`) and nothing about the checks. It makes the smallest change that meets the item's `Done when`, and writes a four-section build report: Goal, What changed, Architectural decision, Limitations.
- **The verifier** is a fresh agent that reads only the rules (`bstack:verify`), never the taste. It runs the rules and the project's tests, saves the raw output, and writes the Verification section.
- **The PR body** is the build report with the Verification section appended, copied verbatim by a script, not paraphrased. You review the PR; CI covers whatever CI covers.
- **Progress lives on the roadmap items.** Finished items stay in the file with their status updated. There is no separate log.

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

1. Copy `templates/ROADMAP.md` to the project root as `ROADMAP.md`.
2. Fill in Goal and Constraints, and add your first item. Each item needs a `Status` and a checkable `Done when`.
3. Make sure the working tree is clean and `.env`, `.venv/` and caches are in `.gitignore`.
4. Run `/bstack:run-roadmap`.

Check the file any time with `python3 skills/run-roadmap/scripts/roadmap.py lint`.

## The roadmap

One file, read top to bottom. Items look like this:

```
### [3] Short imperative title
- Status: todo
- Why: one line on what this unlocks
- Done when: a checkable predicate
- Verify: `command that exits 0` (optional)
- Base:        <- bstack fills in
- PR:          <- bstack fills in
- Notes:       <- bstack fills in
```

- **Statuses:** `todo` → `doing` → `review` (PR open) → `done` (PR merged), or `blocked`. A blocked item stops the run until you set it back to `todo`.
- **Order matters.** Items run in file order, and an item cannot start until the one before it is merged.
- **Size.** A build must stay under 500 non-test lines. A bigger item is split into parts `[3.1]`, `[3.2]` before it starts.
- **Parked** at the bottom is never worked. You move lines up into Items when you choose.
- **Only `roadmap.py` changes an item's fields.** It refuses invalid moves, and refuses an edit that would leave the file invalid.

## What bstack writes to your repo

| Path | What | Committed |
| --- | --- | --- |
| `ROADMAP.md` | status, `Base`, `PR`, `Notes`, splits | yes, in the PR |
| `.bstack/reports/<id>.md` | the build report | yes |
| `.bstack/evidence/<id>/` | raw check outputs, `verification.md`, `files.txt` | yes |
| `bstack/<id>-<slug>` | one git branch per item | pushed to `origin` |
| `.git/bstack/trace-*.txt` | help traces, see below | no, never |

The builder may create **no other `.md` file**. Rule R6 checks that.

**bstack never:** merges a PR, force-pushes, deletes a branch, or commits a file that looks like a secret. It stages only the files the build touched, plus the report, the evidence and `ROADMAP.md`. Anything else left dirty is reported and left alone.

## The rules the verifier checks

| ID | Rule |
| --- | --- |
| R6 | The build adds no `.md` file except its own report |
| R7 | The build changes under 500 non-test lines (added + deleted) |
| R8 | The report has exactly the four sections, its Goal is an exact roadmap item, What changed has no code details, Limitations are one-line bullets |
| R9 | The verification file has the required shape and every non-CI check points at a real evidence file |
| R10 | `ROADMAP.md` lints clean |

It also runs the project's tests and the item's own `Verify:` command, and exercises the change as a user would. Checks CI already runs are shown as one line. Everything else is shown with its command, result and evidence path. Anything it could not run is listed under `Not run`. A confident report with no evidence paths fails R9.

## Skills, agents, scripts

| | |
| --- | --- |
| `/bstack:run-roadmap` | the orchestrator: sync, pick, build, verify, open the PR |
| `/bstack:help` | when you are stuck, see below |
| `bstack:taste` | your code and writing preferences, read by the builder only |
| `bstack:verify` | the rules, methods and report shape, read by the verifier only |
| `bstack:builder`, `bstack:verifier` | the two subagents |
| `roadmap.py` | `lint`, `next`, `get`, `set`, `note`, `split`, `sync` |
| `start-item.sh`, `snapshot-build.sh`, `open-pr.sh` | clean-tree branch start, the build's file list, the PR |

## Make it yours

- **Taste.** Edit `skills/taste/SKILL.md`. Add a rule only after a real correction. It starts empty.
- **Rules.** Add a row to the table in `skills/verify/SKILL.md` with a command that exits non-zero on a violation. A rule with no command belongs in taste.
- **Review mode.** `Review: human` is the only working mode. `auto` is reserved.

## Getting help

If you are unsure or stuck, type `/bstack:help` and say what you were trying to do. It collects a **trace**, finds where the run stopped, and gives you the commands to fix it.

The trace is one text file in `.git/bstack/`. It holds tool versions, the git state (branch, status, last commits, remotes), the output of `roadmap.py lint`, `next` and `sync --dry-run`, the roadmap items that are not done, and the checks on the current item's report. Tokens, keys, bearer headers, credentials in URLs and your home path are redacted before it is written.

It never reads source files, `.env` files or your Claude Code transcripts. Open the file and read it before you share it anywhere. If the trace does not explain the problem, `/bstack:help` can draft a bug report for you to review and file yourself. It never files one on its own.

## Status

Early, version 0.0.1. Honest limits:

- Every script was tested in scratch git repos, and `sync` and `open-pr.sh` against a stub `gh`. **Nothing has run against real GitHub yet, and there is no automated test suite.**
- The verifier's independence is a convention. It has `Bash`, so a prompt, not a sandbox, stops it editing code.
- PRs are not stacked. The next item waits for the previous merge.
- No fully automated review mode. A human merges every PR.
- Redaction is pattern-based. It will miss secrets in unusual formats, which is why you read the trace first.

## License

MIT. See `LICENSE`.
