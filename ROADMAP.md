# Roadmap

<!-- bstack's own roadmap. The template other projects copy is templates/ROADMAP.md. Format rules: the run-roadmap skill. -->

## Goal

bstack is a Claude Code plugin that holds my taste, writing style, verification rules and subagent controls. It runs a roadmap through a builder, an independent verifier, and a pull request for human review.

## Constraints

- Review: human   <!-- human | auto (auto is reserved, not built yet) -->
- Skills and agents are markdown. Checks are bash scripts. Each script is tested in a scratch git repo before it is relied on.
- `claude plugin validate .` passes.
- Check: python3 -m unittest discover -s tests
- Status is read from git, never stored in an item. `Tracker:` defaults to git until a Linear or Notion connector exists.
- The builder never reads the verifier's rules, and the verifier never reads the taste.

## Items

<!-- None yet. Move a line up from Parked when you choose. -->

## Inbox

## Parked

Not on the roadmap. Agents do not work these. Move a line up into Items yourself when you choose.

**Taste (`bstack:taste`)**
- [ ] Write 3 to 7 code rules from real corrections, each with the failure it prevents.
- [ ] Write writing-style rules: banned words and phrases, reply length, tone.
- [ ] Mine past Claude Code transcripts for taste candidates, pstack `/automate-me` style, and review the list.

**Rules (`bstack:verify`)**
- [ ] R4 new behavior has a test that fails without the change: needs a scripted check.
- [ ] R5 no debug prints or commented-out code in the diff: needs a scripted check.
- [ ] Extend R6 to flag edits to existing `.md` files, not only new ones.
- [ ] Per-app `verify-<app>` recipe: launch command, ready signal, teardown.
- [ ] Run the project's checks once at init to record a baseline, once it is clear that is safe for projects that act on real accounts.
- [ ] Re-survey: a command to refresh Constraints when the repo changes, without overwriting hand edits.
- [ ] Tests for `survey.py` and `roadmap.py init` against fixture repos for each stack.

**Controls and automation**
- [ ] `Review: auto` switch: let the rules decide instead of the human, once they carry the decision.
- [ ] Enforce verifier independence: separate worktree or a hook, since its Bash can still edit files today.
- [ ] Pin models per role for builder and verifier.
- [ ] Move build reports and verification evidence into an external tracker such as Notion or Linear, and link them from the PR. Evidence is local-only today, so a reviewer on another machine cannot open the paths in the PR table.
- [ ] Build the Linear connector: a `linear.json` with real checks (reachable, can read and create issues in the chosen team), then a step that files the report and evidence as an issue and links it from the PR.
- [ ] Build the Notion connector the same way, once the Linear shape is proven.
- [ ] Let `/bstack:setup` record non-secret per-project choices (team, database id) in `.git/bstack/setup.json`, once a connector needs one.
- [ ] Add a `Blast radius` line to the PR body, written by the verifier.
- [ ] Stacked PRs, so the next item can start before the previous PR is merged.

**Plugin**
- [ ] Bind `verification.md` to the HEAD SHA it ran against, so `open-pr.sh` refuses evidence that predates the last commit.
- [ ] Tests for `survey.py`, `setup.py`, `trace.sh` and `run-unattended.sh` in the same scratch-repo style as `tests/`.
- [ ] Persist the verifier round count, so a new session does not restart the 3-round limit.
- [ ] Run the whole loop once on a real project and real GitHub.
- [ ] Add `reflect` and `correct` skills that turn repeated failures into rules.
