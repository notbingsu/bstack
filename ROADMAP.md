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

### [8] Make lint catch roadmap changes that break branches and PRs
- Why: An item's id is how git and GitHub status are found, so a rename, delete or reorder can orphan a branch or PR without anyone noticing.
- Done when: In scratch-repo tests, `roadmap.py lint` exits 1 and names the item or branch when: a branch `bstack/<id>` or `bstack/<id>-<slug>`, local or on origin, has no matching item; the title on an open PR, a merged PR or a `[<id>]` commit on main differs from that item's title; an id is reused, meaning its title differs from the title it had in an earlier committed version of ROADMAP.md; or a `todo` item sits above one that is `doing` or `review` and not `blocked`. `roadmap.py add` never hands out an id that appears in an earlier committed version of ROADMAP.md, in a `bstack/<id>*` branch or in a `[<id>]` commit on main, even when that item was deleted. A clean roadmap exits 0. If GitHub cannot be read for a check that needs it, lint exits 3 and names the check, and with no origin the PR checks are skipped. The id-reuse check reads only git. `next-action` then returns `fix-roadmap` with the same errors, and for an ordering error its message tells the human to run /bstack:add-item, because run-roadmap never reorders. `add`, `set`, `note` and `split` refuse to write a roadmap that introduces an error. The existing suite passes unmodified.
- Verify: `python3 -m unittest tests.test_lint_flight`

### [9] Let add and a new move command place items in the order safely
- Why: Priority changes need a tool that reorders under rules, so nobody edits ROADMAP.md by hand.
- Done when: `roadmap.py move <id> --before ID | --after ID | --first` moves an item with its parts. `roadmap.py add` keeps `--after` only and gains no position flags. Ids are never renumbered. `move --dry-run` prints the resulting order and writes nothing. It exits 1 with the reason when: the item to move is a part, or has a branch, a PR or a landed commit; the target is the item itself, one of its parts, or a part of another item; the new position puts an unstarted item above one that is `doing` or `review` and not `blocked`; or the result fails lint. Moving an item to where it already is changes nothing and exits 0. Tests cover each refusal and each success. Only /bstack:add-item reorders: skills/add-item/SKILL.md names `move` and says to ask the user to confirm every move first, and no file under skills/run-roadmap other than scripts/roadmap.py contains `roadmap.py move`, `--before` or `--first`, which a test checks with grep.
- Verify: `python3 -m unittest tests.test_roadmap_order`

### [1] Build the Notion client and its connector checks
- Why: Every later Notion item needs one tested way to talk to the API, and setup needs to say whether it works.
- Done when: With NOTION_TOKEN set neither in the environment nor in .env at the project root, `python3 skills/setup/scripts/setup.py check --only notion` prints FAIL with a fix line naming NOTION_TOKEN and .env, and exits 1. Against a local fake Notion server (tests set NOTION_API_BASE), it prints ok when the token is accepted, whether it is in the environment or only in .env (a real variable wins), and FAIL with a fix line on a 401 or a missing database. A new required connector `env` passes when there is no .env and prints FAIL with a fix line when .env is tracked by git, is not git-ignored, or is readable by group or others. `setup.py env init` creates .env from skills/setup/env.example with mode 600, adds it to .gitignore, and changes nothing when run again. The token value never appears in any output, exception or the saved setup.json. A 429 is retried with the server's Retry-After, then fails closed. permissions.json denies Read(./.env).
- Verify: `python3 -m unittest tests.test_notion_client tests.test_envfile`
- Notes: Standard library only, no new dependencies. Official REST API only, pinned to Notion-Version 2025-09-03, with the token read from NOTION_TOKEN: the environment first, then .env in the project root.

### [10] Let unattended runs react to PR reviews and merges
- Why: Today one pass stops at wait-review, so a requested change or a merge waits for a human to start the next run.
- Done when: `run-unattended.sh --watch [--interval SECONDS] [--max-hours N]` repeats passes until the roadmap is finished. Between passes it polls with `roadmap.py next-action` and makes no model call. When the PR has changes requested after the last push, it starts a rework pass whose log shows the review comments were passed to the builder. When the PR is merged, it starts a pass that begins the next item. It exits 0 when every item is done. It exits 1 on `blocked`, `block` or `fix-roadmap`, when the cap is spent, or when --max-hours passes. The cap covers all passes together, and each pass gets only the budget that is left. It never runs `gh pr merge`. Tests drive it with a stub `claude` on PATH and ROADMAP_GH, and cover rework, merge, cap spent and timeout.
- Verify: `python3 -m unittest tests.test_unattended_watch`

### [2] Add setup notion init-database to create the roadmap database
- Why: The user should not have to build the database schema by hand, and a wrong schema is the likeliest way to break the Notion tracker.
- Done when: Against the fake server, `setup.py notion init-database --parent <page-id>` creates a database with the properties Id, Title, Why, Done when, Verify, Notes and Order, prints its id, and exits 0. Run again with `--database <id>` on a correct database it creates nothing and exits 0. On a database missing a property it exits 1 and names the property. The skill asks the user before the first create.
- Verify: `python3 -m unittest tests.test_notion_setup`

### [3] Put item storage behind one seam in roadmap.py
- Why: Adding Notion without touching how every command reads and writes items is the least fragile route, and this change must alter nothing for git users.
- Done when: roadmap.py reads and writes items through a single store interface with the ROADMAP.md file store as its only implementation. The existing suite passes unmodified, and `roadmap.py status`, `lint`, `next` and `add --dry-run` output is byte-identical to before on this repo's ROADMAP.md and on the test fixtures.
- Verify: `python3 -m unittest discover -s tests`
- Notes: No behavior change. No new dependencies.

### [4] Read items from Notion when Tracker is notion
- Why: Lets a project run from a Notion roadmap before any write path exists, so the read side is proven on its own.
- Done when: With `Tracker: notion` and `Notion database: <id>` in Constraints, and the fake server holding three items, `roadmap.py lint`, `status`, `next` and `get <id> done-when` return the same results as the same three items in ROADMAP.md. Goal and Constraints are still read from ROADMAP.md. Status is still derived from git and GitHub, never from Notion. If NOTION_TOKEN is unset or the server is unreachable, every command exits 1 with a message and never falls back to ROADMAP.md.
- Verify: `python3 -m unittest tests.test_notion_store_read`
- Notes: Fail closed: a Notion tracker that cannot be read must stop the run, not quietly use a stale git copy.

### [5] Write items to Notion when Tracker is notion
- Why: This is what takes roadmap edits out of the PR.
- Done when: With `Tracker: notion` against the fake server, `roadmap.py add`, `set`, `note` and `split` change the Notion items and keep ids and order correct, and `add --dry-run` prints the same text and writes nothing. `git status --porcelain` is identical before and after each command, so ROADMAP.md is not modified. A failed write exits 1 and leaves the earlier items unchanged.
- Verify: `python3 -m unittest tests.test_notion_store_write`

### [6] Add roadmap.py migrate to switch between git and Notion
- Why: Users need to move to Notion, and back, without hand-copying and without losing an item.
- Done when: `roadmap.py migrate --to notion --database <id>` and `migrate --to git` copy every item with its id, order and fields, then re-read the destination and compare it with the source. The Tracker line changes only when the comparison matches, and the source is never deleted or changed. Run twice, the second run changes nothing. `--dry-run` lists what would be copied and writes nothing. A round trip git, notion, git leaves ROADMAP.md byte-identical. If a copy fails halfway, Tracker keeps its old value.
- Verify: `python3 -m unittest tests.test_migrate`
- Notes: Copy then verify then switch. Nothing is deleted from the old location.

### [7] Document the Notion tracker and offer it in setup
- Why: The choice is only usable if setup offers it and the docs say what moves and what stays.
- Done when: notion.json is `available` and README.md, skills/setup/SKILL.md and skills/run-roadmap/SKILL.md no longer say Notion is not built. The setup skill asks whether to track the roadmap in git or Notion, and offers init-database then migrate only on yes. A test runs the whole path against the fake server: setup check, init-database, migrate to notion, add, lint, migrate back to git. `claude plugin validate .` passes.
- Verify: `python3 -m unittest discover -s tests`

### [11] Add roadmap.py supersede to pause an in-flight item
- Why: When a higher priority item must go first, the in-flight item needs an explicit paused state that keeps its branch and PR intact.
- Done when: `roadmap.py supersede <id> --by <new-id>` on an item that is `doing` or `review` sets `Status: blocked` and adds a Notes line `superseded by [<new-id>], resume after it lands`. It prints the PR URL and the two choices, leave the PR open or close it with a comment pointing at the new item. It writes only ROADMAP.md: tests show git refs and the recorded `gh` calls are unchanged, so it never closes a PR or touches a branch. After it, `move <new-id> --before <id>` is accepted and lint passes. `set <id> status todo` resumes the item and `status` still shows its branch and PR. It refuses when <new-id> has already started. Only /bstack:add-item uses it: skills/add-item/SKILL.md says that when a new item outranks an in-flight one, it shows the pause and the move together and asks the user to confirm both before running either, and nothing under skills/run-roadmap calls or documents supersede, which a test checks with grep.
- Verify: `python3 -m unittest tests.test_supersede`

### [12] Bring a resumed item up to date after its superseder lands
- Why: A paused item's branch is behind main once the urgent item merges, and its old verification no longer describes what would ship.
- Done when: In a scratch repo where main has moved past a paused item's branch, resuming the item merges main into its branch with a merge commit, with no force push and no history rewrite. `roadmap.py status` then shows the new main commit as the base, and `next-action` returns `snapshot` or `build`, never `open-pr` on the old verification. On a merge conflict it aborts the merge, leaves the branch as it was, exits 1 and names the conflicting files.
- Verify: `python3 -m unittest tests.test_resume_update`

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
- [ ] Move build reports and verification evidence into an external tracker such as Notion or Linear, and link them from the PR. Evidence is sealed in a local git ref today, so a reviewer on another machine cannot open the paths in the PR table until someone pushes `refs/bstack/evidence/<id>`.
- [ ] Build the Linear connector: a `linear.json` with real checks (reachable, can read and create issues in the chosen team), then a step that files the report and evidence as an issue and links it from the PR.
- [ ] Build the Notion connector the same way, once the Linear shape is proven.
- [ ] Let `/bstack:setup` record non-secret per-project choices (team, database id) in `.git/bstack/setup.json`, once a connector needs one.
- [ ] Add a `Blast radius` line to the PR body, written by the verifier.
- [ ] Stacked PRs, so the next item can start before the previous PR is merged.

**Plugin**
- [ ] Tests for `survey.py`, `setup.py`, `trace.sh` and `run-unattended.sh` in the same scratch-repo style as `tests/`.
- [ ] Run the whole loop once on a real project and real GitHub.
- [ ] Add `reflect` and `correct` skills that turn repeated failures into rules.
