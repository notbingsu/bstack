"""next-action: the orchestrator's state machine in code, evidence sealed against the build, and stale verification refused."""
import json
import os
import subprocess
import sys
import unittest

from helpers import RUN, RepoCase, item, pr, roadmap_text

sys.path.insert(0, RUN)
import nextaction  # noqa: E402

ROADMAP = roadmap_text(item("1", "First thing") + "\n" + item("2", "Second thing"))
REPORT = "## What changed\n- Adds the first thing\n\n## Tradeoffs\n- None\n"


def verification(verdict="PASS"):
    return ("Verdict: %s\n\n| Check | Result | Evidence |\n| --- | --- | --- |\n"
            "| Rules R6, R8, R10, R11 | pass | .bstack/evidence/1/rules.txt |\n" % verdict)


# ---- the pure function: every state, no git ----

CTX = {"scripts": "/s", "heading": "[1] First thing", "notes": "", "errors": []}


def row(status="doing", phase="build", **kw):
    r = {"id": "1", "status": status, "phase": phase, "branch": "bstack/1-first-thing", "pr": "", "base_branch": "main",
         "base_sha": "abc", "source": "git", "detail": ""}
    r.update(kw)
    return r


def facts(**kw):
    f = {"report": True, "current": "A", "snapshot": "A", "sealed": None, "opened": None, "size": "PASS", "verification": False,
         "verdict": None, "fail_rounds": 0}
    f.update(kw)
    return f


class Plan(unittest.TestCase):
    def action(self, r, f=None, **ctx):
        return nextaction.plan(r, f if f is not None else facts(), dict(CTX, **ctx))

    def test_each_state_has_exactly_one_next_action(self):
        cases = [
            ("fix-roadmap", None, None, {"errors": ["ROADMAP.md:1: bad"]}),
            ("finished", None, None, {}),
            ("blocked", row("blocked"), None, {"notes": "needs a call"}),
            ("wait-review", row("review", pr="https://x/pull/1"), None, {}),
            ("start", row("todo"), None, {}),
            ("resume", row(phase="resume"), facts(), {}),
            ("build", row(), facts(report=False, current=None, snapshot=None, size=None), {}),
            ("snapshot", row(), facts(snapshot=None, size=None), {}),
            ("snapshot", row(), facts(current="B"), {}),  # a shipped file changed since the snapshot
            ("size-exceeded", row(), facts(size="FAIL"), {}),
            ("verify", row(), facts(), {}),
            ("seal", row(), facts(verification=True, verdict="PASS"), {}),
            ("verify", row(), facts(verification=True, verdict="PASS", sealed="OLD"), {}),
            ("open-pr", row(), facts(verification=True, verdict="PASS", sealed="A"), {}),
            ("open-pr", row(), facts(verification=True, verdict="INCONCLUSIVE", sealed="A"), {}),
            ("build", row(), facts(verification=True, verdict="FAIL", sealed="A", fail_rounds=1), {}),
            ("block", row(), facts(verification=True, verdict="FAIL", sealed="A", fail_rounds=3), {}),
        ]
        for want, r, f, ctx in cases:
            got = self.action(r, f, **ctx)
            self.assertEqual(got["action"], want, (want, r and r["status"], got))

    def test_stop_actions_are_the_ones_that_need_a_human(self):
        stops = {"fix-roadmap", "finished", "blocked", "wait-review", "block"}
        for r, f in [(row("blocked"), None), (row("review"), None), (row(), facts(verification=True, verdict="FAIL", sealed="A", fail_rounds=3)),
                     (row("todo"), None), (row(), facts())]:
            got = self.action(r, f)
            self.assertEqual(got["stop"], got["action"] in stops, got["action"])

    def test_rework_waits_for_a_builder_before_anything_else(self):
        review = row(phase="rework")
        # nothing rebuilt since the PR was opened: even a sealed, passing verification does not mean "open it again"
        got = self.action(review, facts(verification=True, verdict="PASS", sealed="A", opened="A"))
        self.assertEqual(got["action"], "build")
        self.assertIn("feedback", got)
        self.assertEqual(self.action(review, facts(current=None, snapshot=None, opened=None, size=None))["action"], "build")
        # the builder changed a file: snapshot, verify, seal and push like any build
        self.assertEqual(self.action(review, facts(current="B", snapshot="A", opened="A"))["action"], "snapshot")

    def test_a_failed_round_goes_to_a_fresh_builder_with_the_findings(self):
        got = self.action(row(), facts(verification=True, verdict="FAIL", sealed="A", fail_rounds=2))
        self.assertEqual((got["action"], got["spawn"]), ("build", "bstack:builder"))
        self.assertTrue(got["findings"].endswith("verification.md"))
        self.assertIn("2", got["why"])

    def test_oversized_defaults_to_split_and_never_waives(self):
        got = self.action(row(), facts(size="FAIL"))
        self.assertEqual(got["default"], "split")
        self.assertTrue(any("roadmap.py split" in c for c in got["split"]))
        self.assertTrue(any("status blocked" in c for c in got["block"]))
        self.assertTrue(any("note" in c for c in got["block"]), "blocking needs a note saying why")
        self.assertNotIn("waive-size.sh", " ".join(got["split"]))
        self.assertIn("Never waive", got["rule"])

    def test_run_commands_use_the_scripts_path_it_was_given(self):
        self.assertEqual(self.action(row("todo"))["run"], ["bash /s/start-item.sh 1"])
        self.assertEqual(self.action(row(), facts(snapshot=None))["run"], ["bash /s/snapshot-build.sh 1"])


# ---- the real thing, in a scratch repo ----

class Lifecycle(RepoCase):
    def na(self):
        p = self.rm("next-action")
        return json.loads(p.stdout)

    def build(self, text="print(1)\n"):
        self.write("src/app.py", text)
        self.write(".bstack/reports/1.md", REPORT)

    def verify_and_seal(self, verdict="PASS"):
        self.write(".bstack/evidence/1/rules.txt", "R6 pass\n")
        self.write(".bstack/evidence/1/verification.md", verification(verdict))
        return self.script("seal-evidence.sh", "1")

    def start(self):
        self.repo_setup(roadmap=ROADMAP)
        self.script("start-item.sh", "1", check=True)

    def test_a_whole_item_from_todo_to_waiting_for_review_and_on_to_the_next(self):
        self.repo_setup(roadmap=ROADMAP)
        self.assertEqual(self.na()["action"], "start")
        self.script("start-item.sh", "1", check=True)
        self.assertEqual(self.na()["action"], "build")
        self.build()
        self.assertEqual(self.na()["action"], "snapshot")
        self.script("snapshot-build.sh", "1", check=True)
        a = self.na()
        self.assertEqual((a["action"], a["spawn"]), ("verify", "bstack:verifier"))
        self.write(".bstack/evidence/1/rules.txt", "R6 pass\n")
        self.write(".bstack/evidence/1/verification.md", verification())
        self.assertEqual(self.na()["action"], "seal")
        self.script("seal-evidence.sh", "1", check=True)
        self.assertEqual(self.na()["action"], "open-pr")
        self.script("open-pr.sh", "1", check=True)
        a = self.na()
        self.assertEqual((a["action"], a["stop"]), ("wait-review", True))
        self.assertEqual(a["pr"], "https://github.com/acme/widgets/pull/1")
        # the reviewer merges: the next item is next
        self.set_gh({"prs": {"bstack/1-first-thing": [pr(1, "MERGED", "bstack/1-first-thing")]}})
        a = self.na()
        self.assertEqual((a["action"], a["id"]), ("start", "2"))

    def test_next_action_stops_on_a_bad_roadmap_a_block_and_the_end(self):
        self.repo_setup(roadmap=roadmap_text("### [1] A\n- Why: no predicate\n"))
        p = self.rm("next-action")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["action"], "fix-roadmap")
        self.write("ROADMAP.md", roadmap_text(item("1", "A", "- Status: blocked\n- Notes: waiting on design\n")))
        a = self.na()
        self.assertEqual((a["action"], a["stop"]), ("blocked", True))
        self.assertIn("waiting on design", a["why"])
        self.write("ROADMAP.md", roadmap_text(item("1", "A", "- Status: done\n")))
        self.assertEqual(self.na()["action"], "finished")

    # ---- the verification is for this build, or it is refused ----
    def test_editing_a_shipped_file_after_sealing_makes_open_pr_refuse(self):
        self.start()
        self.build()
        self.script("snapshot-build.sh", "1", check=True)
        self.verify_and_seal()
        self.assertEqual(self.rm("fresh", "1").returncode, 0)
        self.write("src/app.py", "print(2)\n")
        p = self.rm("fresh", "1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("stale", p.stdout)
        o = self.script("open-pr.sh", "1")
        self.assertEqual(o.returncode, 1)
        self.assertIn("stale", o.stdout)
        self.assertEqual([c for c in self.gh_calls() if c[:2] == ["pr", "create"]], [])
        self.assertEqual(self.na()["action"], "snapshot", "the machine says what to do about it")

    def test_editing_the_report_after_sealing_is_also_stale(self):
        self.start()
        self.build()
        self.script("snapshot-build.sh", "1", check=True)
        self.verify_and_seal()
        self.write(".bstack/reports/1.md", REPORT.replace("Adds the first thing", "Adds something else"))
        self.assertEqual(self.rm("fresh", "1").returncode, 1)

    def test_a_verifier_that_edits_code_cannot_be_sealed(self):
        self.start()
        self.build()
        self.script("snapshot-build.sh", "1", check=True)
        self.write("src/app.py", "print('the verifier fixed it')\n")
        p = self.verify_and_seal()
        self.assertEqual(p.returncode, 1)
        self.assertIn("changed after it was snapshotted", p.stdout + p.stderr)
        self.assertEqual(self.git("rev-parse", "-q", "--verify", "refs/bstack/evidence/1", check=False).returncode, 1)

    def test_snapshotting_again_discards_the_old_verification(self):
        self.start()
        self.build()
        self.script("snapshot-build.sh", "1", check=True)
        self.verify_and_seal()
        self.write("src/app.py", "print(2)\n")
        self.script("snapshot-build.sh", "1", check=True)
        self.assertFalse(os.path.exists(self.path(".bstack/evidence/1/verification.md")))
        self.assertEqual(self.na()["action"], "verify")

    def test_the_fingerprint_ignores_unshipped_files_and_survives_the_commit(self):
        self.start()
        self.build()
        self.script("snapshot-build.sh", "1", check=True)
        fp = self.rm("fingerprint", "1").stdout.strip()
        self.write("scratch.log", "the verifier left this\n")
        self.assertEqual(self.rm("fingerprint", "1").stdout.strip(), fp)
        os.remove(self.path("scratch.log"))
        self.verify_and_seal()
        self.script("open-pr.sh", "1", check=True)
        self.assertEqual(self.rm("fingerprint", "1").stdout.strip(), fp, "committing the build must not make its verification stale")
        self.assertEqual(self.rm("fresh", "1").returncode, 0)

    def test_the_fingerprint_changes_with_the_base(self):
        self.start()
        self.build()
        self.script("snapshot-build.sh", "1", check=True)
        fp = self.rm("fingerprint", "1").stdout.strip()
        self.git("switch", "-q", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "main moves")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "bstack/1-first-thing")
        self.assertEqual(self.rm("fingerprint", "1").stdout.strip(), fp, "main moving on is not a change to the build")
        self.git("rebase", "-q", "main")
        self.assertNotEqual(self.rm("fingerprint", "1").stdout.strip(), fp, "a rebase puts the build on a new base")

    # ---- rounds, across sessions ----
    def test_three_failed_verifications_in_a_row_block_the_item(self):
        self.start()
        for n in (1, 2, 3):
            self.build("print(%d)\n" % n)
            self.script("snapshot-build.sh", "1", check=True)
            self.verify_and_seal("FAIL")
            a = self.na()
            if n < 3:
                self.assertEqual((a["action"], a["spawn"]), ("build", "bstack:builder"), n)
                self.assertIn("verification.md", a["findings"])
            else:
                self.assertEqual((a["action"], a["stop"]), ("block", True))
                self.assertTrue(any("status blocked" in c for c in a["run"]))

    def test_the_round_count_lives_in_git_so_a_new_worktree_keeps_it(self):
        self.start()
        for n in (1, 2):
            self.build("print(%d)\n" % n)
            self.script("snapshot-build.sh", "1", check=True)
            self.verify_and_seal("FAIL")
        log = self.git("log", "refs/bstack/evidence/1", "--format=%s").stdout.splitlines()
        self.assertEqual([s.endswith("verdict=FAIL") for s in log], [True, True])

    def test_a_pass_ends_the_streak(self):
        self.start()
        for n, v in ((1, "FAIL"), (2, "FAIL"), (3, "PASS")):
            self.build("print(%d)\n" % n)
            self.script("snapshot-build.sh", "1", check=True)
            self.verify_and_seal(v)
        self.assertEqual(self.na()["action"], "open-pr")
        # a later failure starts a new count: FAIL FAIL PASS FAIL is round 1, not round 3
        self.build("print(4)\n")
        self.script("snapshot-build.sh", "1", check=True)
        self.verify_and_seal("FAIL")
        a = self.na()
        self.assertEqual(a["action"], "build")
        self.assertIn("round 1", a["why"])

    # ---- size: split by default, or block with a note. No question, no waiver ----
    def test_an_oversized_build_is_caught_before_a_verifier_is_spent(self):
        self.start()
        self.write("src/big.py", "x = 1\n" * 600)
        self.write(".bstack/reports/1.md", REPORT)
        p = self.script("snapshot-build.sh", "1")
        self.assertEqual(p.returncode, 0)
        self.assertIn("size gate: FAIL", p.stdout)
        a = self.na()
        self.assertEqual((a["action"], a["default"]), ("size-exceeded", "split"))
        self.assertFalse(a["stop"])

    def test_a_human_waiver_reopens_the_item_without_rebuilding(self):
        self.start()
        self.write("src/big.py", "x = 1\n" * 600)
        self.write(".bstack/reports/1.md", REPORT)
        self.script("snapshot-build.sh", "1", check=True)
        self.assertEqual(self.na()["action"], "size-exceeded")
        self.script("waive-size.sh", "1", "initial scaffold, no seam to split on", check=True)
        self.assertEqual(self.na()["action"], "snapshot", "the recorded size result is out of date, so record it again")
        p = self.script("snapshot-build.sh", "1", check=True)
        self.assertIn("size gate: WAIVED", p.stdout)
        self.assertEqual(self.na()["action"], "verify")

    # ---- sharing ----
    def test_sealed_evidence_survives_in_another_worktree(self):
        self.start()
        self.build()
        self.script("snapshot-build.sh", "1", check=True)
        self.verify_and_seal()
        self.script("open-pr.sh", "1", check=True)
        self.git("switch", "-q", "main")
        other = os.path.join(self.tmp, "second-worktree")
        self.git("worktree", "add", "-q", other, "bstack/1-first-thing")
        self.assertFalse(os.path.exists(os.path.join(other, ".bstack/evidence/1/verification.md")), "the working folder is not shared")
        p = self.script("start-item.sh", "1", cwd=other)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("restored", p.stdout)
        self.assertTrue(os.path.exists(os.path.join(other, ".bstack/evidence/1/verification.md")))
        fresh = self.rm("fresh", "1", cwd=other)
        self.assertEqual(fresh.returncode, 0, "the same build in another worktree is still verified: " + fresh.stdout)
        # the evidence outlives the worktree that made it
        self.git("worktree", "remove", "--force", other)
        self.assertEqual(self.git("rev-parse", "-q", "--verify", "refs/bstack/evidence/1", check=False).returncode, 0)

    def test_restoring_never_overwrites_what_is_already_there(self):
        self.start()
        self.build()
        self.script("snapshot-build.sh", "1", check=True)
        self.verify_and_seal()
        self.write(".bstack/evidence/1/rules.txt", "changed locally\n")
        self.script("restore-evidence.sh", "1", check=True)
        self.assertEqual(self.read(".bstack/evidence/1/rules.txt"), "changed locally\n")

    def test_sealing_pushes_nothing(self):
        self.start()
        self.build()
        self.script("snapshot-build.sh", "1", check=True)
        self.verify_and_seal()
        refs = subprocess.run(["git", "--git-dir", self.bare, "for-each-ref", "--format=%(refname)"], capture_output=True, text=True).stdout
        self.assertNotIn("bstack/evidence", refs, "raw check output can hold secrets; publishing it is the human's call")


if __name__ == "__main__":
    unittest.main()
