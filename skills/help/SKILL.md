---
name: help
description: Use when stuck or unsure while running bstack. Collects a redacted trace of the run, finds where it stopped, and gives the exact fix. Type /bstack:help and say what you were trying to do.
---

# Help

The user is stuck or unsure. Find out where the run actually is, say what is wrong, and give the fix as commands they can run.

## Steps

1. Take the user's description as the question. If they gave none, use "I am stuck" and let the trace answer. Do not interview them.
2. Collect a trace: `bash scripts/trace.sh [item-id]` from the project root, with the path of this skill. It writes one redacted text file under `.git/bstack/` (or the current directory outside git) and prints the path. Read that file in full.
3. Find the situation in the table below. The trace outranks the user's memory: if they disagree, trust the trace and say so.
4. Reply with, in this order:
   - **Where you are.** The item id, its status, the branch, and the one fact that explains the stop.
   - **What is wrong.** One or two sentences.
   - **The fix.** Exact commands, in order.
   - **Then.** What to run next to continue, such as `/bstack:run-roadmap`.
5. Run a fix yourself only if it is read-only or reversible, such as `roadmap.py lint` or `git stash -u`. Ask before anything that rewrites history, discards work, deletes a branch, or touches the remote.

## Situations

| What the trace shows | Cause | Fix |
| --- | --- | --- |
| `setup` section shows `FAIL`, or a run stopped with "Not ready" | A connection bstack needs is missing: git, `origin`, GitHub login or push access. | Type `/bstack:setup`. It names each failure and its fix. |
| `NOT A GIT REPO` | The scripts need git for diffs, branches and PRs. | `git init`, add `.env*`, `.venv/`, caches to `.gitignore`, make a first commit. |
| `start-item.sh`: "working tree has changes that are not this item's" | Uncommitted files from before the item. | Commit or `git stash -u` them. Only `ROADMAP.md` may be dirty. |
| `start-item.sh`: "on bstack/…" | A previous item's branch is still checked out. | After its PR is merged: `git switch <base> && git pull --ff-only`. |
| `roadmap.py lint` says `ROADMAP.md not found` | First use, nothing is set up yet. | Run `/bstack:run-roadmap`. It surveys the repo and creates the roadmap, then stops for you to read it. |
| `roadmap.py lint` prints errors | A hand edit broke the roadmap. | Fix the line each error names. |
| `REFUSED: status is derived from git` | `set` was asked to store a status, base or PR. Those are read from git and GitHub. | Do the real thing instead: starting an item creates its branch, opening the PR makes it `review`, a merge makes it `done`. Only `blocked` (after a `note`) and `todo` (to unblock) can be set. |
| `open-pr.sh`: "refusing to commit possible secrets" | A changed file looks like a secret. | Add it to `.gitignore` or remove it. Never commit it. |
| `check-size.sh` FAIL | The build is 500 or more non-test lines. If most of them are a lockfile or generated code, they were not on the `Size ignore:` list. | `git stash -u`, switch to the base branch, then either `roadmap.py split` the item and start part 1, or add the lockfile or generated path to `Size ignore:` in `ROADMAP.md`, then run `start-item.sh <id> --refresh-size-ignore`. The rule uses the list recorded when the item started, so an edit alone is not applied. Splitting is the default, and `/bstack:run-roadmap` does it without asking. If splitting would only add complexity, it blocks the item with a note instead. To accept the size, run `bash <plugin>/skills/run-roadmap/scripts/waive-size.sh <id> "<reason>"`, set the item back to `todo`, and the PR will show your reason. |
| `open-pr.sh`: "verification ... is stale" or `roadmap.py fresh` says STALE | A shipped file or the report changed after the verification was sealed, or the branch was rebased. | `roadmap.py next-action` says what to do, usually `snapshot-build.sh <id>`, then a fresh verifier, then `seal-evidence.sh <id>`. Never edit `verified-fingerprint.txt` to get past it. |
| `seal-evidence.sh`: "the build changed after it was snapshotted" | A file changed between the snapshot and the seal. The verifier is read-only, so this is a verifier that edited code, or an edit by hand. | Run `snapshot-build.sh <id>` again and spawn a fresh verifier. |
| Evidence is missing in a new worktree | The working folder `.bstack/evidence/<id>/` is per worktree. The sealed copy is shared. | `bash <plugin>/skills/run-roadmap/scripts/restore-evidence.sh <id>` (`start-item.sh` also does it). It never overwrites files. |
| `check-report.sh`, `check-verification.sh` or `check-pr-body.sh` FAIL | The report or the verification file has the wrong shape, or the PR body is over 40 lines. | Rewrite it to the shape the message names, and shorten What changed, Tradeoffs or the table for a length failure. Do not weaken the check. |
| Item `blocked` | Three failed rounds or a human call, written as `Status: blocked` in `ROADMAP.md`. | Read `Notes`, fix the cause, then `roadmap.py set <id> status todo`. |
| `WARN: GitHub is not readable` from `status` or `next` | `gh` is missing, logged out, or offline. Status came from git alone, so an open or closed PR is invisible. | `gh auth status`, check the network, run `roadmap.py status` again. Until then, do not trust `review` or `todo` for an item with a branch. |
| An item shows `todo` and its `detail` says the PR was closed | The PR was closed without merging. The branch is kept. | Nothing is wrong. `start-item.sh <id>` resumes the branch and the next PR replaces the closed one. |
| An item shows `doing` or `todo` but its PR merged | GitHub was unreadable, or the PR was merged with a title other than `[<id>] …`. | Fix `gh`, or pin it: add `- Status: done` to the item in `ROADMAP.md`. |
| `WARN: item [N] is doing but earlier item [M] is not done` | An item was started out of turn. | Finish or close item M first. `next` still returns M. |
| Verifier verdict `INCONCLUSIVE` | A check could not run, often "no test command found". | Read the `Not run` list. Add the missing command, or accept it knowingly. |
| `no heading '### [id] …'` | The id is not in `ROADMAP.md`. | Check the id and the heading format `### [3.1] Title`. |

## When the trace does not explain it

Say so plainly. Then offer two things, and do neither without the user's yes:

- **Dig further** with read-only commands, and say which.
- **Draft a bug report.** Write a title and a body to `.git/bstack/issue-<time>.md`. Use the situation, the commands that failed, and the relevant trace sections. The user reviews it, and files it themselves at the repository named in `.claude-plugin/plugin.json` if it has a `repository`. Never post it, and never attach the whole trace without showing the user what is in it.

## Never

- Read `.env` files, source files, or Claude Code transcripts to diagnose. The trace is the evidence.
- Paste a secret into the reply. If the user's own message contains one, tell them to rotate it.
- Edit `ROADMAP.md` by hand. Use `roadmap.py`.
