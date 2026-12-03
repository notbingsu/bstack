---
name: setup
description: Set up bstack on a project. Checks the connections bstack needs (Python, git, an origin remote, GitHub login and push access), walks the human through each fix, and records the result. Planned integrations such as Linear and Notion are listed but not connected. Use for /bstack:setup, on first install, or when a run says a connection is missing.
---

# Setup

Get every connection bstack needs working, and say plainly which ones do not exist yet. The checks are deterministic. You run them, explain failures, and help fix them. You never decide that something works without the check passing.

## Steps

1. **Check.** From the project root, run `python3 scripts/setup.py check` (the path is relative to this skill). It prints each connector as `ok`, `FAIL` or `planned`, and for each failure what failed and the fix. It exits 0 when every required connector is ok.
2. **Fix what failed, in the order shown.** For each `FAIL`:
   - Read the failure line and its `fix:` line to the human in plain words.
   - Run a fix yourself only when it is reversible and local, and ask first: `git init`, a first commit when the human says what to commit, `git remote add origin <url>` with a URL the human gives you.
   - `gh auth login` is interactive. Tell the human to type `! gh auth login`. Do not try to run it.
   - Never ask for a token, key or password in the chat. If a connector needs a secret, it goes in `.env` at the project root, and the human pastes it into that file themselves. The check only tests that the variable is set.
   - **The `.env` file.** When the `env` connector fails, or a secret such as `NOTION_TOKEN` is missing and there is no `.env`, ask first with `AskUserQuestion`: **Create or lock down .env**, or **Skip**. On yes, run `python3 scripts/setup.py env init`. It creates `.env` from the template with mode 600, or sets mode 600 on one that others can read, adds `.env` to `.gitignore`, and never changes what is in the file. Say that `.gitignore` changed and is not committed. Then tell the human to open `.env` in their editor and paste the value, and check again. Nobody has to run `chmod` by hand. A `.env` that git already tracks needs `git rm --cached .env` and new tokens, because the old ones are in history: show that to the human and let them decide.
   - Never run anything that pushes, deletes, or changes a remote.
3. **Check again.** Run `python3 scripts/setup.py check --only <id>` for the connector you just fixed, and the full check at the end. Repeat until every required connector is `ok`, or the human stops. If they stop, say what is still failing and that `/bstack:run-roadmap` will refuse to build until it passes.
4. **Planned integrations.** The check lists connectors marked `planned`, such as Linear. Tell the human these are declared but not built, so there is nothing to connect yet. Do not create accounts, tokens, configuration or a stand-in. Say what they are for, from the `purpose` in the output.
5. **Cost cap for unattended runs.** Ask the human with `AskUserQuestion` whether to set a dollar cap, for runs started with `skills/run-roadmap/scripts/run-unattended.sh`. Say plainly what it covers. It limits only those headless runs, through `claude -p --max-budget-usd`. It does not limit an interactive session, and it may not count subagent spend. Offer the human's own choice, with no default of yours: `$10`, `$25`, `$50`, `No cap`, and Other for their own figure. Show the current value first if one is set (`python3 scripts/setup.py config get run_budget_usd`). Record it with `python3 scripts/setup.py config set run_budget_usd <dollars>`, or `config unset run_budget_usd` for no cap. Without a recorded cap, `run-unattended.sh` refuses to start unless given `--no-cap`. Do not pick a figure yourself.
6. **Permissions for subagents.** The builder, verifier and initializer run with your session's permissions, and a plugin cannot grant any. Without rules, each edit, script run or read-only git call can stop to ask. Run `python3 scripts/setup.py permissions check`. It exits 0 when nothing is missing, so skip to step 7. Otherwise show the human the rules it lists, in plain words: file reads and edits, read-only git plus `git add` and `git commit`, bstack's own scripts, and a deny on force push, `gh pr merge` and reading `.env`. Say what stays asked: `git push`, `gh pr create`, installs, and the project's own verify commands. Then ask with `AskUserQuestion`: `.claude/settings.local.json` (just you, not shared), `.claude/settings.json` (the whole team, once committed), or Skip. Offer no default of yours. On a choice, run `python3 scripts/setup.py permissions apply --scope local` or `--scope project`, and say which rules it added. It only adds rules, never removes yours, and a second run changes nothing. If it exits 2, the settings file is not valid JSON: show the error and leave the file alone. On Skip, say the subagents will ask before each of those actions. Never edit a settings file by hand, and never add a rule that pushes or merges. The rules name this plugin's install path, so run it again after the plugin updates.
7. **Save.** Run `python3 scripts/setup.py check --required --save`. It writes `<git-dir>/bstack/setup.json` with each connector's status and no command output, and nothing in it is committed.
8. **Offer once, then move on.** If the project has no `ROADMAP.md`, ask once whether to set it up now. On yes, follow **First use** in `bstack:run-roadmap`. On no, say that `/bstack:run-roadmap` will do it later.

Finish with a short table of connectors and their status, what is still failing, and the next command to run.

## What the connectors are

Each one is a JSON file in `connectors/`. `available` ones have checks that run. `planned` ones are only declared, so setup reports them and never pretends.

| Connector | Group | Status | Needed for |
| --- | --- | --- | --- |
| `python` | tools | required | the roadmap and survey scripts |
| `git` | project | required | branches, diffs, the base commit, `origin` |
| `env` | project | required | passes with no `.env`, or one that git ignores and only you can read, so secrets stay out of git |
| `github` | services | required | pushing branches, opening PRs, reading their review state |
| `linear` | integrations | planned | keeping reports and evidence out of the PR |
| `notion` | integrations | optional | the Notion roadmap tracker, still being built. Needs `NOTION_TOKEN` in `.env` |

## Adding a connector

Add one file `connectors/<id>.json`. The file name must equal the id, and the checker rejects unknown keys, so a typo fails loudly.

```json
{
  "id": "linear",
  "name": "Linear",
  "group": "integrations",
  "status": "available",
  "required": false,
  "purpose": "one line on what it is for",
  "secrets": ["LINEAR_API_KEY"],
  "checks": [
    {"name": "can read the team", "run": ["linear-cli", "whoami"], "match": "optional regex on stdout", "fix": "what the human should do"}
  ]
}
```

- Every check is an argv list, never a shell string. The placeholder `{origin_repo}` becomes the `origin` remote as `HOST/OWNER/REPO`. Use it for any `gh` call about the project's repo, because with several remotes `gh` picks one on its own, often `upstream`. It passes when the command exits 0 and, if `match` is given, when stdout matches. Checks run in order and stop at the first failure.
- `secrets` lists variable names only. The runner checks that each is set and never reads, prints or saves the value.
- Keep a connector `planned` until its checks exist and have been tried against a real failure. An `available` connector with no checks is rejected.
- Use only documented interfaces. Do not call an undocumented endpoint.
- A connector fails closed. If a check cannot tell, it fails.

## Never

- Write a secret value anywhere: a file, a command line, the chat, or a PR.
- Read `.env`. The check needs only whether a named variable is set, and `permissions apply` denies the Read tool on it.
- Mark a connection as working because the human says it is. Only the check does.
- Commit anything. The saved result is local, and so is `.claude/settings.local.json`.
- Add permission rules without the human's yes in this run.
