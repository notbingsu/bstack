"""The shell scripts, run for real in scratch repos: start-item, snapshot-build, open-pr (against a stub gh), and the R6 to R11 checks."""
import os
import subprocess
import tempfile
import unittest

from helpers import RUN, RepoCase, item, pr, roadmap_text

ROADMAP = roadmap_text(item("1", "First thing", "- Why: it unlocks the next item\n"))
REPORT = "## What changed\n- Adds the first thing\n\n## Tradeoffs\n- None\n"
VERIFICATION = ("Verdict: PASS\n\n| Check | Result | Evidence |\n| --- | --- | --- |\n"
                "| Rules R6, R8, R10, R11 | pass | .bstack/evidence/1/rules.txt |\n")


class BranchName(RepoCase):
    def test_slug_from_the_heading(self):
        self.repo_setup(roadmap=roadmap_text(item("3.1", "Add `--json` flag, now!") + item("4", "!!!")))
        out = lambda i: self.script("branch-name.sh", i).stdout.strip()
        self.assertEqual(out("3.1"), "bstack/3.1-add-json-flag-now")
        self.assertEqual(out("4"), "bstack/4")
        self.assertEqual(self.script("branch-name.sh", "9").returncode, 1)


class StartItem(RepoCase):
    def test_creates_the_branch_from_the_current_one_and_derives_doing(self):
        self.repo_setup(roadmap=ROADMAP)
        base = self.head()
        p = self.script("start-item.sh", "1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("branch: bstack/1-first-thing", p.stdout)
        self.assertIn("base_sha: " + base, p.stdout)
        self.assertEqual(self.git("symbolic-ref", "--short", "HEAD").stdout.strip(), "bstack/1-first-thing")
        self.assertTrue(os.path.isfile(self.path(".bstack/evidence/1/size-ignore.txt")))
        row = self.status()["1"]
        self.assertEqual((row["status"], row["phase"]), ("doing", "build"))
        self.assertEqual(self.rm("get", "1", "base").stdout.strip(), "main @ " + base)

    def test_a_dirty_roadmap_is_carried_but_other_dirt_is_refused(self):
        self.repo_setup(roadmap=ROADMAP)
        self.write("ROADMAP.md", ROADMAP + "\n")
        self.write("stray.txt", "x\n")
        p = self.script("start-item.sh", "1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("stray.txt", p.stdout)
        os.remove(self.path("stray.txt"))
        self.assertEqual(self.script("start-item.sh", "1").returncode, 0)
        self.assertEqual(self.read("ROADMAP.md"), ROADMAP + "\n")

    def test_size_ignore_is_recorded_when_the_item_starts_and_can_be_refreshed(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First thing"), constraints="- Size ignore: uv.lock"))
        self.script("start-item.sh", "1")
        rec = lambda: self.read(".bstack/evidence/1/size-ignore.txt").split()
        self.assertEqual(rec(), ["uv.lock"])
        self.commit_file("ROADMAP.md", roadmap_text(item("1", "First thing"), constraints="- Size ignore: uv.lock, gen/*"), "build edits the list")
        self.script("start-item.sh", "1")
        self.assertEqual(rec(), ["uv.lock"], "a build cannot add to its own list, even by committing the edit")
        self.script("start-item.sh", "1", "--refresh-size-ignore")
        self.assertEqual(rec(), ["uv.lock", "gen/*"])

    def test_running_it_again_resumes_instead_of_branching_twice(self):
        self.repo_setup(roadmap=ROADMAP)
        self.script("start-item.sh", "1")
        again = self.script("start-item.sh", "1")
        self.assertEqual(again.returncode, 0)
        self.assertIn("already on it", again.stdout)
        self.git("switch", "-q", "main")
        resumed = self.script("start-item.sh", "1")
        self.assertIn("resumed", resumed.stdout)
        self.assertEqual(self.git("branch", "--list", "bstack/*").stdout.count("bstack/"), 1)

    def test_it_will_not_start_from_another_items_branch_or_a_detached_head(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First thing") + "\n" + item("2", "Second thing")))
        self.script("start-item.sh", "1")
        other = self.script("start-item.sh", "2")
        self.assertEqual(other.returncode, 1)
        self.assertIn("Switch to the base branch first", other.stdout)
        self.git("switch", "-q", "--detach", "main")
        self.assertEqual(self.script("start-item.sh", "2").returncode, 2)

    def test_outside_a_git_repo_it_stops(self):
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.run(["bash", os.path.join(RUN, "start-item.sh"), "1"], cwd=d, capture_output=True, text=True, env=self.env)
        self.assertEqual(p.returncode, 2)


class SnapshotBuild(RepoCase):
    def test_records_the_files_the_build_touched_and_nothing_else(self):
        self.repo_setup(roadmap=ROADMAP)
        self.script("start-item.sh", "1")
        self.assertEqual(self.script("snapshot-build.sh", "1").returncode, 1, "a build that changed nothing is an error")
        self.write("src/app.py", "print(1)\n")
        self.write("README.txt", "changed\n")
        self.write(".bstack/reports/1.md", REPORT)
        self.write("ROADMAP.md", ROADMAP + "\n")
        p = self.script("snapshot-build.sh", "1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.read(".bstack/evidence/1/files.txt").split(), ["README.txt", "src/app.py"])
        with open(self.path(".git/info/exclude")) as f:
            self.assertIn(".bstack/evidence/", f.read())


class OpenPr(RepoCase):
    def ready(self, verification=VERIFICATION, seal=True):
        """An item that is built, snapshotted, verified and sealed, on its branch, in the order the orchestrator does it."""
        self.repo_setup(roadmap=ROADMAP)
        self.script("start-item.sh", "1", check=True)
        self.write("src/app.py", "print(1)\n")
        self.write(".bstack/reports/1.md", REPORT)
        self.script("snapshot-build.sh", "1", check=True)
        self.write(".bstack/evidence/1/rules.txt", "R6 pass\n")
        self.write(".bstack/evidence/1/verification.md", verification)
        if seal:
            self.script("seal-evidence.sh", "1", check=True)

    def creates(self):
        return [c for c in self.gh_calls() if c[:2] == ["pr", "create"]]

    def test_opens_one_pr_with_one_commit_and_writes_nothing_back_to_the_roadmap(self):
        self.ready()
        before = self.read("ROADMAP.md")
        p = self.script("open-pr.sh", "1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "https://github.com/acme/widgets/pull/1")
        self.assertEqual(self.git("rev-list", "--count", "main..HEAD").stdout.strip(), "1", "no second 'record PR' commit")
        self.assertEqual(self.git("log", "-1", "--format=%s").stdout.strip(), "[1] First thing")
        self.assertEqual(self.read("ROADMAP.md"), before)
        self.assertEqual(self.git("status", "--porcelain").stdout.strip(), "")
        pushed = subprocess.run(["git", "--git-dir", self.bare, "rev-parse", "refs/heads/bstack/1-first-thing"], capture_output=True, text=True)
        self.assertEqual(pushed.returncode, 0)
        create = self.creates()[0]
        self.assertEqual(create[create.index("--base") + 1], "main")
        self.assertEqual(create[create.index("-R") + 1], "github.com/acme/widgets")
        self.assertEqual(self.status()["1"]["status"], "review", "the PR is what makes it review")

    def test_a_second_run_edits_the_open_pr_instead_of_opening_another(self):
        self.ready()
        self.script("open-pr.sh", "1", check=True)
        self.script("open-pr.sh", "1", check=True)
        self.assertEqual(len(self.creates()), 1)
        self.assertTrue([c for c in self.gh_calls() if c[:2] == ["pr", "edit"]])

    def test_a_closed_pr_on_a_reused_branch_is_left_alone_and_a_new_one_opens(self):
        self.ready()
        self.set_gh({"prs": {"bstack/1-first-thing": [pr(1, "CLOSED", "bstack/1-first-thing")]}})
        p = self.script("open-pr.sh", "1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(self.creates()), 1)
        self.assertEqual(p.stdout.strip().splitlines()[-1], "https://github.com/acme/widgets/pull/2")

    def test_dry_run_shows_the_title_the_files_and_the_body_and_changes_nothing(self):
        self.ready()
        head = self.head()
        p = self.script("open-pr.sh", "1", "--dry-run")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for want in ("title:  [1] First thing", "src/app.py", "## Why", "it unlocks the next item", "## What changed", "## Verification"):
            self.assertIn(want, p.stdout)
        self.assertNotIn("## Tradeoffs", p.stdout, "a Tradeoffs section that only says None is left out")
        self.assertEqual(self.head(), head)
        self.assertEqual(self.creates(), [])
        pushed = subprocess.run(["git", "--git-dir", self.bare, "rev-parse", "refs/heads/bstack/1-first-thing"], capture_output=True, text=True)
        self.assertNotEqual(pushed.returncode, 0)

    def test_it_refuses_a_failed_verdict_a_secret_and_the_wrong_branch(self):
        self.ready(VERIFICATION.replace("Verdict: PASS", "Verdict: FAIL"))
        p = self.script("open-pr.sh", "1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("verifier verdict is FAIL", p.stdout)
        self.write(".env", "TOKEN=1\n")
        self.script("snapshot-build.sh", "1", check=True)
        self.write(".bstack/evidence/1/rules.txt", "R6 pass\n")
        self.write(".bstack/evidence/1/verification.md", VERIFICATION)
        self.script("seal-evidence.sh", "1", check=True)
        p = self.script("open-pr.sh", "1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("possible secrets", p.stdout)
        self.git("switch", "-q", "main")
        p = self.script("open-pr.sh", "1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("not on this item's branch", p.stdout)
        self.assertEqual(self.creates(), [])

    def test_it_refuses_when_the_evidence_is_missing_or_the_roadmap_is_broken(self):
        self.ready()
        os.remove(self.path(".bstack/evidence/1/verification.md"))
        self.assertEqual(self.script("open-pr.sh", "1").returncode, 2)
        self.write(".bstack/evidence/1/verification.md", VERIFICATION)
        self.write("ROADMAP.md", ROADMAP.replace("- Done when: it works\n", ""))
        p = self.script("open-pr.sh", "1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("no 'Done when'", p.stdout)

    def test_leftover_files_are_reported_not_committed(self):
        self.ready()
        self.write("scratch.log", "x\n")
        p = self.script("open-pr.sh", "1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("scratch.log", p.stderr)
        self.assertEqual(self.git("ls-tree", "-r", "--name-only", "HEAD").stdout.count("scratch.log"), 0)


class Checks(RepoCase):
    """R6 to R11, one script each. A rule that cannot fail is not a rule."""

    def test_r6_docs(self):
        self.repo_setup(roadmap=ROADMAP)
        self.write(".bstack/reports/1.md", REPORT)
        self.assertEqual(self.script("check-docs.sh", "1").returncode, 0)
        self.write("notes.md", "x\n")
        p = self.script("check-docs.sh", "1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("notes.md", p.stdout)

    def test_r7_size(self):
        self.repo_setup(roadmap=ROADMAP)
        self.write("big.py", "x = 1\n" * 10)
        self.write("tests/test_big.py", "x = 1\n" * 100)
        self.assertEqual(self.script("check-size.sh", "HEAD", "50", "1").returncode, 0, "test files do not count")
        p = self.script("check-size.sh", "HEAD", "5", "1")
        self.assertEqual(p.returncode, 1)
        self.assertIn("split the item", p.stdout)
        self.write(".bstack/evidence/1/size-waiver.txt", "initial scaffold\n")
        p = self.script("check-size.sh", "HEAD", "5", "1")
        self.assertEqual(p.returncode, 0)
        self.assertIn("WAIVED", p.stdout)
        self.assertIn("initial scaffold", p.stdout)

    def test_r7_size_ignore_comes_from_the_start_record_not_the_working_tree(self):
        self.repo_setup(roadmap=ROADMAP)
        self.write("uv.lock", "x\n" * 100)
        self.write("app.py", "x = 1\n")
        self.write(".bstack/evidence/1/size-ignore.txt", "uv.lock\n")
        p = self.script("check-size.sh", "HEAD", "50", "1")
        self.assertEqual(p.returncode, 0)
        self.assertIn("ignored by Size ignore (from item start): 100 lines", p.stdout)
        self.write(".bstack/evidence/1/size-ignore.txt", "")
        self.write("ROADMAP.md", roadmap_text(item("1", "First thing"), constraints="- Size ignore: uv.lock"))
        self.assertEqual(self.script("check-size.sh", "HEAD", "50", "1").returncode, 1, "editing the roadmap mid-build must not hide lines")

    def test_r8_report(self):
        self.repo_setup(roadmap=ROADMAP)
        ok = lambda text: (self.write(".bstack/reports/1.md", text), self.script("check-report.sh", "1"))[1]
        self.assertEqual(ok(REPORT).returncode, 0)
        bad = {
            "wrong headings": "## Summary\n- x\n",
            "seven bullets": "## What changed\n" + "- x\n" * 7 + "\n## Tradeoffs\n- None\n",
            "code formatting": "## What changed\n- uses `foo`\n\n## Tradeoffs\n- None\n",
            "file:line": "## What changed\n- see app.py:12\n\n## Tradeoffs\n- None\n",
            "tradeoff shape": "## What changed\n- x\n\n## Tradeoffs\n- we picked a thing\n",
            "long bullet": "## What changed\n- " + "x" * 161 + "\n\n## Tradeoffs\n- None\n",
        }
        for why, text in bad.items():
            self.assertEqual(ok(text).returncode, 1, why)
        self.assertEqual(ok("## What changed\n- x\n\n## Tradeoffs\n- A over B: costs C\n").returncode, 0)
        self.write("ROADMAP.md", roadmap_text(item("1", "A") + item("1.1", "Part")))
        self.assertIn("has parts", ok(REPORT).stdout)

    def test_r9_verification(self):
        self.repo_setup(roadmap=ROADMAP)
        self.write(".bstack/evidence/1/rules.txt", "ok\n")
        ok = lambda text: (self.write(".bstack/evidence/1/verification.md", text), self.script("check-verification.sh", "1"))[1]
        self.assertEqual(ok(VERIFICATION).returncode, 0)
        bad = {
            "no verdict": VERIFICATION.replace("Verdict: PASS", "All good"),
            "missing evidence": VERIFICATION.replace("rules.txt", "nope.txt"),
            "evidence outside the folder": VERIFICATION.replace(".bstack/evidence/1/rules.txt", "README.txt"),
            "unknown label": VERIFICATION + "Summary: fine\n",
            "empty label": VERIFICATION + "Findings: none\n",
            "heading": VERIFICATION + "## Notes\n",
        }
        for why, text in bad.items():
            self.assertEqual(ok(text).returncode, 1, why)
        self.write(".bstack/evidence/1/empty.txt", "")
        self.assertEqual(ok(VERIFICATION.replace("rules.txt", "empty.txt")).returncode, 1, "an empty evidence file is not evidence")

    def test_r11_pr_body_limit(self):
        self.repo_setup(roadmap=ROADMAP)
        self.write(".bstack/reports/1.md", REPORT)
        self.write(".bstack/evidence/1/verification.md", VERIFICATION)
        self.assertEqual(self.script("check-pr-body.sh", "1").returncode, 0)
        p = self.script("check-pr-body.sh", "1", "5")
        self.assertEqual(p.returncode, 1)
        self.assertIn("limit is 5", p.stdout)
        self.write(".bstack/reports/1.md", REPORT + "\n## Extra\n- x\n")
        self.assertEqual(self.script("check-pr-body.sh", "1").returncode, 1)


class WaiveSize(RepoCase):
    def test_records_clears_and_validates_the_reason(self):
        self.repo_setup(roadmap=ROADMAP)
        f = ".bstack/evidence/1/size-waiver.txt"
        self.assertEqual(self.script("waive-size.sh", "1").returncode, 1)
        self.assertEqual(self.script("waive-size.sh", "1", "x" * 161).returncode, 1)
        self.assertEqual(self.script("waive-size.sh", "1", "two\nlines").returncode, 1)
        self.assertEqual(self.script("waive-size.sh", "9", "reason").returncode, 1)
        self.assertEqual(self.script("waive-size.sh", "1", "no seam to split on").returncode, 0)
        self.assertEqual(self.read(f), "no seam to split on\n")
        self.script("waive-size.sh", "1", "--clear")
        self.assertFalse(os.path.exists(self.path(f)))


if __name__ == "__main__":
    unittest.main()
