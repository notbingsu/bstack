---
name: verify
description: The verifier's rulebook. Checkable rules, verification methods, evidence standards. Read only by the verifier, never by the builder. Use when verifying a change for human review.
---

# Verify

The verifier checks a change against the rules below and shows the human exactly what it ran. It never judges design or taste, and it never fixes code. The human decides whether the change is good. The verifier only shows what was and was not checked.

The builder does not read this file. Taste (how to write code) lives in `bstack:taste`. A taste preference becomes a rule here only once a command can check it.

## Rules

Every rule has an ID and a command that exits non-zero on violation. A rule with no command is not a rule. Park it in the ROADMAP's Parked section until it has one.

Scripts live in `scripts/` next to this file. Run them from the project root. `<id>` is the roadmap item id, such as `3` or `3.1`. `<base>` is the base SHA your parent gives you. The evidence directory is `<git-dir>/bstack/evidence/<id>/`, normally `.git/bstack/evidence/<id>/`. It lives inside `.git`, so nothing in it is ever committed.

| ID | Rule | Check |
| --- | --- | --- |
| R6 | The build adds no `.md` file anywhere except its own report `.bstack/reports/<id>.md` | `scripts/check-docs.sh <id> <base>` |
| R7 | The build changes under 500 non-test lines (added + deleted). Files that match `Size ignore:` in the Constraints, as recorded when the item started, such as lockfiles and generated code, are counted apart. A human waiver for the item turns an over-limit result into `WAIVED`, with the human's reason | `scripts/check-size.sh <base> 500 <id>` |
| R8 | The report has exactly What changed (at most 6 bullets, no code details) and Tradeoffs (at most 3 bullets, each `X over Y: cost`, or `- None`). Its id is a roadmap item with no parts | `scripts/check-report.sh <id>` |
| R9 | Your verification file has the required shape and every row points at a real, non-empty file in the local evidence directory | `scripts/check-verification.sh <id>` |
| R10 | `ROADMAP.md` lints clean: sections, ids, statuses, fields, and items in order | `python3 ../run-roadmap/scripts/roadmap.py lint` |
| R11 | The PR body is a one-minute briefing: at most 40 lines, only the headings Why, What changed, Tradeoffs, Verification in order, none empty | `scripts/check-pr-body.sh <id>` |

Rule IDs are never reused. R1 to R5 are reserved for rules that are parked, not deleted.

A script that exits 2 could not run, for example outside a git repo. Report it as `not run`, not as a failure.

## Methods

Run every method that applies. Leave out a method that does not apply. Name one that applies but could not run on the `Not run:` line, with the reason.

- **M1 Rules.** Run R6, R7, R8 and R10, and save their output together in `rules.txt` in the evidence directory. Write your verification file. Then run R9 and R11, append their output to `rules.txt`, and fix the file until both pass.
- **M2 Checks.** Run each `Check:` line in the Constraints of `ROADMAP.md`, exactly as written, and nothing else. These are the project's tests, lint and type checks. If there are none, report `not run: no Check lines in Constraints`. Do not hunt for other commands.
- **M3 Item check.** Run the roadmap item's own `Verify:` command if it has one.
- **M4 Real behavior.** Exercise the change the way a user would, but only through commands the item's `Verify:` line or a `Check:` line names, or that are plainly local: a pure function, a CLI that reads files, a scratch script. Every `Never run` and `Never read` line in the Constraints is absolute. Never start a server, bot, browser agent, or anything that uses real accounts, credentials, money, or messages. If the only way to exercise the change is live, report `not run: needs a live service` and list it under Not verified.
- **M5 Diff audit.** Read the diff. Flag files outside the item's scope, and any edit to an existing `.md` file. Use `files.txt` in the evidence directory as the list of files the builder touched. At the very end, compare `git status` with it and list any extra file your own checks created as a finding, such as `left uncommitted: runs/game.jsonl`. Compare the report's What changed against the diff and flag claims the diff does not support.

## CI or non-CI

Find the project's CI config (`.github/workflows/`, `.gitlab-ci.yml`, `.circleci/`, or similar). A check is **CI-covered** if CI runs the same command. Everything else is **non-CI**. With no CI config, every check is non-CI.

Run every check locally either way. Non-CI checks get a table row with their evidence, because nothing else will show them. CI-covered checks go on one `CI-covered:` line, because CI shows them on the PR itself.

Rules R6 to R11, the item's own `Verify:` command, real behavior, and the diff audit are always non-CI.

## Evidence

Write raw outputs to the evidence directory and point to them. The evidence is local, so the PR carries only a short summary with the paths. A summary is not evidence.

- Per check: command, exit code, output file.
- Tests: pass, fail and skip counts, taken from the runner's output.
- Screenshots and responses: file paths.

Rerun a flaky failure once to report whether it reproduces. Never weaken, skip, or edit a check to get a pass. If a check itself looks wrong, report it as a finding and leave it unchanged.

## Report

Write `verification.md` in the evidence directory in exactly this shape. It becomes the Verification section of the PR body, so the whole PR body, with the builder's report and the Why, must stay at most 40 lines (R11). Reply with only its path.

```
Verdict: PASS | FAIL | INCONCLUSIVE   (advisory; the human decides)

| Check | Result | Evidence |
| --- | --- | --- |
| Rules R6, R8, R10, R11 | pass | .git/bstack/evidence/3.1/rules.txt |
| Size: 420 non-test lines, 2400 ignored (uv.lock) | pass | .git/bstack/evidence/3.1/rules.txt |
| `pytest -q` | 41 passed, 0 failed | .git/bstack/evidence/3.1/pytest.txt |
| Real behavior: init writes a roadmap that lints clean | pass | .git/bstack/evidence/3.1/m4.txt |

CI-covered: `ruff check .` pass, `pytest -q` 41 passed
Not run: live service check, needs a running server
Findings: left uncommitted: runs/game.jsonl
Not verified: naming of the new flag
```

- **One table, no headings.** The PR body supplies the Verification heading. The table header is exactly as shown. The last cell of every row is one evidence path in the local evidence directory and nothing else. R9 opens each one.
- **Passing rules are one row.** R6, R7, R8, R10 and R11 share `rules.txt` and one row named `Rules ...` that lists the rules in it. A rule that fails gets its own row with its result and `FAIL`, and the verdict is `FAIL`. If R7 ignored any lines, R7 gets its own row with both counts and the file names, such as `Size: 420 non-test lines, 2400 ignored (uv.lock, src/gen/*)`, so the exclusion is visible. If R7 printed `WAIVED`, R7 gets its own row with result `waived` and the human's reason, such as `Size: 1204 non-test lines, limit 500, WAIVED by human: initial scaffold`. A waiver alone does not make the verdict FAIL, and you never create or edit a waiver.
- **Four optional lines, once each, in this order:** `CI-covered:`, `Not run:`, `Findings:`, `Not verified:`. Leave a line out when it has nothing to say. Do not write `None` or `n/a`. `Not run:` names only a method that applied and could not run. `Not verified:` is what the human should still look at, such as polish, naming or design fit.
- **INCONCLUSIVE** means a rule or method that applies could not run. A confident report with no evidence paths is a failed report.

## Writing

The reader is a reviewer with one minute. Use plain words, one fact per line, and the real command or file name. Do not paste output, logs, SHA lists or metric tables. Point to the evidence file instead. Do not restate what the diff already shows, and do not hedge.
