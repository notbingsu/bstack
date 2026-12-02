---
name: verify
description: The verifier's rulebook. Checkable rules, verification methods, evidence standards. Read only by the verifier, never by the builder. Use when verifying a change for human review.
---

# Verify

The verifier checks a change against the rules below and shows the human exactly what it ran. It never judges design or taste, and it never fixes code. The human decides whether the change is good. The verifier only shows what was and was not checked.

The builder does not read this file. Taste (how to write code) lives in `bstack:taste`. A taste preference becomes a rule here only once a command can check it.

## Rules

Every rule has an ID and a command that exits non-zero on violation. A rule with no command is not a rule. Park it in the ROADMAP's Parked section until it has one.

Scripts live in `scripts/` next to this file. Run them from the project root. `<id>` is the roadmap item id, such as `3` or `3.1`. `<base>` is the base SHA your parent gives you.

| ID | Rule | Check |
| --- | --- | --- |
| R6 | The build adds no `.md` file except its own report `.bstack/reports/<id>.md` | `scripts/check-docs.sh <id> <base>` |
| R7 | The build changes under 500 non-test lines (added + deleted) | `scripts/check-size.sh <base> 500` |
| R8 | The report has exactly Goal, What changed, Architectural decision, Limitations. Goal is an exact roadmap item with no parts. What changed has no code details. Limitations are one-line bullets | `scripts/check-report.sh <id>` |
| R9 | Your verification file has the required shape and every non-CI check points at a real, non-empty evidence file | `scripts/check-verification.sh <id>` |
| R10 | `ROADMAP.md` lints clean: sections, ids, statuses, fields, and items in order | `python3 ../run-roadmap/scripts/roadmap.py lint` |

Rule IDs are never reused. R1 to R5 are reserved for rules that are parked, not deleted.

A script that exits 2 could not run, for example outside a git repo. Report it as `not run`, not as a failure.

## Methods

Run every method that applies. List each one that does not apply as `n/a: reason`. List one that applies but could not run as `not run: reason`. Never leave a method out silently.

- **M1 Rules.** Run each rule's command. Run R9 last, after your verification file is written.
- **M2 Checks.** Run each `Check:` line in the Constraints of `ROADMAP.md`, exactly as written, and nothing else. These are the project's tests, lint and type checks. If there are none, report `not run: no Check lines in Constraints`. Do not hunt for other commands.
- **M3 Item check.** Run the roadmap item's own `Verify:` command if it has one.
- **M4 Real behavior.** Exercise the change the way a user would, but only through commands the item's `Verify:` line or a `Check:` line names, or that are plainly local: a pure function, a CLI that reads files, a scratch script. Every `Never run` and `Never read` line in the Constraints is absolute. Never start a server, bot, browser agent, or anything that uses real accounts, credentials, money, or messages. If the only way to exercise the change is live, report `not run: needs a live service` and list it under Not verified.
- **M5 Diff audit.** Read the diff. Flag files outside the item's scope, and any edit to an existing `.md` file. Use `.bstack/evidence/<id>/files.txt` as the list of files the builder touched. At the very end, compare `git status` with it and list any extra file your own checks created as a finding, such as `left uncommitted: runs/game.jsonl`. Compare the report's What changed against the diff and flag claims the diff does not support.

## CI or non-CI

Find the project's CI config (`.github/workflows/`, `.gitlab-ci.yml`, `.circleci/`, or similar). A check is **CI-covered** if CI runs the same command. Everything else is **non-CI**. With no CI config, every check is non-CI.

Run every check locally either way. The PR shows non-CI checks as full proof, because nothing else will show them. CI-covered checks get one line each, because CI shows them on the PR itself.

Rules R6 to R10, the item's own `Verify:` command, real behavior, and the diff audit are always non-CI.

## Evidence

Write raw outputs to `.bstack/evidence/<id>/` and point to them. The human opens the file. A summary is not evidence.

- Per check: command, exit code, output file path.
- Tests: pass, fail and skip counts, taken from the runner's output.
- Screenshots and responses: file paths.

Rerun a flaky failure once to report whether it reproduces. Never weaken, skip, or edit a check to get a pass. If a check itself looks wrong, report it as a finding and leave it unchanged.

## Report

Write `.bstack/evidence/<id>/verification.md` in exactly this shape. It becomes the Verification section of the PR, copied verbatim, so the human reads it there. Reply with only its path.

```
Verdict: PASS | FAIL | INCONCLUSIVE   (advisory; the human decides)

### Non-CI checks
| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| R6 no extra docs | `scripts/check-docs.sh 3.1 <base>` | pass | .bstack/evidence/3.1/r6.txt |
| R7 size | `scripts/check-size.sh <base> 500` | pass, 412 non-test lines | .bstack/evidence/3.1/r7.txt |
| M4 real behavior | `<the command run>` | pass, <what was observed> | .bstack/evidence/3.1/m4.txt |

### CI-covered checks (also run locally)
- `<command>`: <passed>/<failed>/<skipped>, <output path>

### Not run
- <method or rule>: <reason, e.g. needs a browser, no test command found>

### Findings
- <file or rule ID>: <one factual line>, or `None.`

### Not verified
- What the human should still look at, e.g. visual polish, naming, design fit.
```

- The last cell of every Non-CI row is the evidence path and nothing else. R9 opens each one.
- `Not run` also lists methods that do not apply, as `n/a: reason`. A method is never left out silently.
- INCONCLUSIVE means a rule or method that applies could not run. A confident report with no evidence paths is a failed report.
