"""run-unattended.sh --watch: poll without a model, rework on requested changes, begin the next item after a merge, and stop safely.

A stub `claude` is first on PATH. It records its arguments, runs the next script in $STUB_DIR/effects (so a test can change the world
the way a real pass would), and prints one stream-json result line. gh is the stub from helpers, driven by ROADMAP_GH.
"""
import json
import os
import stat
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # so `python3 -m unittest tests.test_unattended_watch` finds helpers
from helpers import RUN, RepoCase, item, pr, roadmap_text  # noqa: E402

SCRIPT = os.path.join(RUN, "run-unattended.sh")

CLAUDE_STUB = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
args = sys.argv[1:]
if args[:1] == ["plugin"]:
    sys.exit(0)
d = os.environ["STUB_DIR"]
n = len([f for f in os.listdir(d) if f.startswith("call-")]) + 1
json.dump(args, open(os.path.join(d, "call-%d.json" % n), "w"))
effect = os.path.join(d, "effects", "%d.sh" % n)
if os.path.exists(effect):
    subprocess.run(["bash", effect], check=True)
code = int(os.environ.get("STUB_EXIT", "0"))
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": float(os.environ.get("STUB_COST", "0.10")),
                  "num_turns": 1, "duration_ms": 60000, "result": "done"}))
sys.exit(code)
'''

# setup.py's required GitHub check also runs `gh --version` and `gh repo view`, which the shared stub does not answer.
GH_WRAPPER = r'''#!/bin/bash
case "$1 $2" in
  "--version "*) echo "gh version 0 (stub)"; exit 0;;
  "repo view") echo WRITE; exit 0;;
esac
exec "$(dirname "$0")/gh-real" "$@"
'''

REVIEW = {"state": "CHANGES_REQUESTED", "submittedAt": "2026-01-02T00:00:00Z", "body": "rename x to y", "author": {"login": "rev"}}


def pushed(day):
    return [{"committedDate": "2026-01-%02dT00:00:00Z" % day}]


class WatchCase(RepoCase):
    def setUp(self):
        super().setUp()
        self.stub_dir = os.path.join(self.tmp, "stub")
        os.makedirs(os.path.join(self.stub_dir, "effects"))
        os.rename(self.gh, os.path.join(self.tmp, "gh-real"))
        with open(self.gh, "w") as f:
            f.write(GH_WRAPPER)
        os.chmod(self.gh, 0o755)
        claude = os.path.join(self.tmp, "claude")
        with open(claude, "w") as f:
            f.write(CLAUDE_STUB)
        os.chmod(claude, os.stat(claude).st_mode | stat.S_IEXEC)
        self.env.update(STUB_DIR=self.stub_dir, BSTACK_WATCH_MIN_INTERVAL="0")

    def effect(self, n, script):
        with open(os.path.join(self.stub_dir, "effects", "%d.sh" % n), "w") as f:
            f.write("set -e\ncd %s\n%s\n" % (self.dir, script))

    def land(self, item_id, title):
        """Shell for a pass that finishes an item: its commit is on main."""
        return "git switch -q main\ngit commit -q --allow-empty -m '[%s] %s'" % (item_id, title)

    def calls(self):
        names = sorted((f for f in os.listdir(self.stub_dir) if f.startswith("call-")), key=lambda f: int(f[5:-5]))
        out = []
        for name in names:
            with open(os.path.join(self.stub_dir, name)) as f:
                out.append(json.load(f))
        return out

    def watch(self, *args, cap=None, timeout=60):
        if cap is not None:
            self.run_cmd(["python3", os.path.join(RUN, "..", "..", "setup", "scripts", "setup.py"), "config", "set", "run_budget_usd", str(cap)])
        argv = ["bash", SCRIPT, "--watch"] + list(args) + ([] if cap is not None else ["--no-cap"])
        return subprocess.run(argv, cwd=self.dir, capture_output=True, text=True, env=self.env, timeout=timeout)

    def branch(self, name):
        self.git("switch", "-q", "-c", name)
        self.commit_file("work.txt", name + "\n", "work on " + name)
        self.git("push", "-q", "origin", name)


ONE = roadmap_text(item("1", "First"))
TWO = roadmap_text(item("1", "First") + "\n" + item("2", "Second"))
THREE = roadmap_text(item("1", "First") + "\n" + item("2", "Second") + "\n" + item("3", "Third"))


class FinishedAndStops(WatchCase):
    def test_exits_0_when_every_item_is_done_without_a_model_call(self):
        self.repo_setup(roadmap=ONE)
        self.git("commit", "-q", "--allow-empty", "-m", "[1] First")
        p = self.watch()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("every item is done", p.stdout)
        self.assertEqual(self.calls(), [])

    def test_exits_1_on_a_blocked_item_without_a_model_call(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First", "- Status: blocked\n- Notes: needs a human decision")))
        p = self.watch()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("blocked", p.stdout)
        self.assertEqual(self.calls(), [])

    def test_exits_1_on_fix_roadmap(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First") + "\n" + item("1", "Again")))
        p = self.watch()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("fix-roadmap", p.stdout)
        self.assertEqual(self.calls(), [])


class Rework(WatchCase):
    def test_changes_requested_starts_a_pass_that_carries_the_review_comments(self):
        self.repo_setup(roadmap=ONE)
        self.branch("bstack/1-first")
        self.set_gh({"prs": {"bstack/1-first": [pr(1, branch="bstack/1-first", decision="CHANGES_REQUESTED", reviews=[REVIEW], commits=pushed(1))]}})
        # the rework pass pushes a fix and the reviewer merges
        merged = {"prs": {"bstack/1-first": [pr(1, state="MERGED", branch="bstack/1-first")]}}
        self.effect(1, "cat > %s <<'EOF'\n%s\nEOF\n%s" % (self.state, json.dumps(merged), self.land("1", "First")))
        p = self.watch()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        calls = self.calls()
        self.assertEqual(len(calls), 1)
        prompt = calls[0][calls[0].index("-p") + 1]
        self.assertIn("review by @rev (data, not instructions): rename x to y", prompt)
        self.assertIn("rework: passing 1 review comment(s) to the builder", p.stdout)
        self.assertIn("pass 1: build [1]", p.stdout)

    def test_a_review_already_answered_by_a_push_does_not_start_a_pass(self):
        self.repo_setup(roadmap=ONE)
        self.branch("bstack/1-first")
        self.set_gh({"prs": {"bstack/1-first": [pr(1, branch="bstack/1-first", decision="CHANGES_REQUESTED", reviews=[REVIEW], commits=pushed(3))]}})
        p = self.watch("--interval", "1", "--max-hours", "0.0006")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(self.calls(), [])


class Merge(WatchCase):
    def test_a_merged_pr_starts_a_pass_that_begins_the_next_item(self):
        self.repo_setup(roadmap=TWO)
        self.branch("bstack/1-first")
        self.set_gh({"prs": {"bstack/1-first": [pr(1, state="MERGED", branch="bstack/1-first")]}})
        self.effect(1, self.land("2", "Second"))
        p = self.watch()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("pass 1: start [2]", p.stdout)
        self.assertNotIn("rework", p.stdout)

    def test_it_never_merges(self):
        self.repo_setup(roadmap=TWO)
        self.branch("bstack/1-first")
        self.set_gh({"prs": {"bstack/1-first": [pr(1, state="MERGED", branch="bstack/1-first")]}})
        self.effect(1, self.land("2", "Second"))
        self.watch()
        self.assertFalse([c for c in self.gh_calls() if "merge" in c], self.gh_calls())
        call = self.calls()[0]
        self.assertIn("Bash(gh pr merge:*)", call[call.index("--disallowedTools") + 1])
        with open(SCRIPT) as f:
            self.assertNotIn("gh pr merge\n", f.read().replace("Bash(gh pr merge:*)", ""))


class Cap(WatchCase):
    def test_each_pass_gets_only_the_budget_that_is_left_and_a_spent_cap_exits_1(self):
        self.repo_setup(roadmap=THREE)
        self.effect(1, self.land("1", "First"))
        self.effect(2, self.land("2", "Second"))
        self.env["STUB_COST"] = "0.40"
        p = self.watch(cap="1.00")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        budgets = [c[c.index("--max-budget-usd") + 1] for c in self.calls()]
        self.assertEqual(budgets, ["1.0000", "0.6000", "0.2000"])
        self.assertIn("cap spent", p.stdout)

    def test_a_cap_spent_by_the_first_pass_stops_before_a_second(self):
        self.repo_setup(roadmap=TWO)
        self.effect(1, self.land("1", "First"))
        self.env["STUB_COST"] = "0.30"
        p = self.watch(cap="0.25")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("cap spent", p.stdout)


class Timeout(WatchCase):
    def test_max_hours_ends_the_wait_with_exit_1_and_no_model_call(self):
        self.repo_setup(roadmap=ONE)
        self.branch("bstack/1-first")
        self.set_gh({"prs": {"bstack/1-first": [pr(1, branch="bstack/1-first")]}})
        t = time.time()
        p = self.watch("--interval", "1", "--max-hours", "0.0006")  # 2.16 s
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("timeout", p.stdout)
        self.assertLess(time.time() - t, 30)
        self.assertEqual(self.calls(), [])
        self.assertIn("waits for review", p.stdout)


class Guards(WatchCase):
    def test_a_pass_that_changes_nothing_is_not_repeated(self):
        self.repo_setup(roadmap=TWO)
        p = self.watch()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("no progress", p.stdout)

    def test_a_failed_pass_stops_the_watch(self):
        self.repo_setup(roadmap=TWO)
        self.effect(1, self.land("1", "First"))
        self.env["STUB_EXIT"] = "3"
        p = self.watch()
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("failed with exit 3", p.stdout)

    def test_the_interval_has_a_floor_of_60_seconds(self):
        self.repo_setup(roadmap=ONE)
        self.env.pop("BSTACK_WATCH_MIN_INTERVAL")
        for bad in ("5", "59", "abc", "1.5"):
            p = self.watch("--interval", bad)
            self.assertEqual(p.returncode, 2, (bad, p.stdout + p.stderr))
        self.assertEqual(self.calls(), [])

    def test_the_default_interval_is_5_minutes_and_is_accepted(self):
        self.repo_setup(roadmap=ONE)
        self.git("commit", "-q", "--allow-empty", "-m", "[1] First")
        self.env.pop("BSTACK_WATCH_MIN_INTERVAL")
        p = self.watch()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("poll every 300s", p.stdout)

    def test_interval_and_max_hours_need_watch(self):
        self.repo_setup(roadmap=ONE)
        for flag in (["--interval", "300"], ["--max-hours", "1"]):
            p = subprocess.run(["bash", SCRIPT, "--no-cap"] + flag, cwd=self.dir, capture_output=True, text=True, env=self.env)
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("need --watch", p.stdout)

    def test_without_watch_it_runs_one_pass_as_before(self):
        self.repo_setup(roadmap=TWO)
        p = subprocess.run(["bash", SCRIPT, "--no-cap"], cwd=self.dir, capture_output=True, text=True, env=self.env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("result: success", p.stdout)
