"""`roadmap.py move` reorders unstarted items under rules, and only /bstack:add-item uses it."""
import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # so `python3 -m unittest tests.test_roadmap_order` finds helpers
from helpers import ROOT, RUN, RepoCase, item, pr, roadmap_text  # noqa: E402

def items(*pairs):
    """Items as a real roadmap has them: one blank line between."""
    return "\n".join(item(i, t).rstrip("\n") + "\n" for i, t in pairs)


THREE = roadmap_text(items(("1", "One"), ("2", "Two"), ("3", "Three")))


class Case(RepoCase):
    def order(self):
        return re.findall(r"^### \[([^\]]+)\]", self.read("ROADMAP.md"), re.M)

    def setup_roadmap(self, text=THREE):
        self.repo_setup(roadmap=text)

    def refused(self, p, *words, rc=1):
        self.assertEqual(p.returncode, rc, p.stdout + p.stderr)
        self.assertIn("REFUSED", p.stdout)
        for w in words:
            self.assertIn(w, p.stdout)
        return p


class Moves(Case):
    def test_first_before_and_after(self):
        self.setup_roadmap()
        self.assertEqual(self.rm("move", "3", "--first").returncode, 0)
        self.assertEqual(self.order(), ["3", "1", "2"])
        self.assertEqual(self.rm("move", "3", "--after", "2").returncode, 0)
        self.assertEqual(self.order(), ["1", "2", "3"])
        self.assertEqual(self.rm("move", "1", "--before", "3").returncode, 0)
        self.assertEqual(self.order(), ["2", "1", "3"])

    def test_a_round_trip_leaves_the_file_byte_identical(self):
        self.setup_roadmap()
        self.rm("move", "3", "--first", check=True)
        self.rm("move", "3", "--after", "2", check=True)
        self.assertEqual(self.read("ROADMAP.md"), THREE)

    def test_ids_are_never_renumbered_and_no_text_is_lost(self):
        self.setup_roadmap()
        before = sorted(l for l in self.read("ROADMAP.md").splitlines() if l.strip())
        self.rm("move", "2", "--first", check=True)
        self.assertEqual(sorted(l for l in self.read("ROADMAP.md").splitlines() if l.strip()), before)
        self.assertEqual(self.order(), ["2", "1", "3"])

    def test_an_item_moves_with_its_parts(self):
        self.setup_roadmap()
        self.rm("split", "2", "Two a", "a works", "Two b", "b works", check=True)
        self.assertEqual(self.order(), ["1", "2", "2.1", "2.2", "3"])
        self.rm("move", "2", "--first", check=True)
        self.assertEqual(self.order(), ["2", "2.1", "2.2", "1", "3"])
        self.rm("move", "1", "--after", "2", check=True)  # after a container means after its last part
        self.assertEqual(self.order(), ["2", "2.1", "2.2", "1", "3"])
        self.rm("move", "3", "--before", "2", check=True)
        self.assertEqual(self.order(), ["3", "2", "2.1", "2.2", "1"])

    def test_moving_to_where_it_already_is_changes_nothing(self):
        self.setup_roadmap()
        p = self.rm("move", "1", "--first")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("already", p.stdout)
        self.assertEqual(self.read("ROADMAP.md"), THREE)

    def test_dry_run_prints_the_result_and_writes_nothing(self):
        self.setup_roadmap()
        p = self.rm("move", "3", "--first", "--dry-run")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[3] Three   <- moved", p.stdout)
        self.assertLess(p.stdout.index("[3]"), p.stdout.index("[1]"))
        self.assertEqual(self.read("ROADMAP.md"), THREE)
        self.assertEqual(self.git("status", "--porcelain").stdout, "")

    def test_an_item_can_go_below_one_in_flight_and_a_blocked_one_does_not_hold_the_order(self):
        self.setup_roadmap()
        self.git("branch", "bstack/1-one")
        self.assertEqual(self.rm("move", "3", "--after", "1").returncode, 0)
        self.assertEqual(self.order(), ["1", "3", "2"])
        self.write("ROADMAP.md", THREE.replace("### [1] One\n- Done when: it works\n", "### [1] One\n- Done when: it works\n- Status: blocked\n- Notes: waits\n", 1))
        self.assertEqual(self.rm("move", "3", "--first").returncode, 0, "a blocked item with a branch is neither doing nor review")
        self.assertEqual(self.order(), ["3", "1", "2"])


class Refusals(Case):
    def unchanged(self):
        self.assertEqual(self.read("ROADMAP.md"), THREE)

    def test_usage_errors_exit_2(self):
        self.setup_roadmap()
        for argv in (["move"], ["move", "1"], ["move", "1", "--before"], ["move", "1", "--sideways", "2"], ["move", "9", "--first"],
                     ["move", "1", "--before", "9"]):
            p = self.rm(*argv)
            self.assertEqual(p.returncode, 2, "%s: %s%s" % (argv, p.stdout, p.stderr))
        self.unchanged()

    def test_a_part_cannot_move_on_its_own(self):
        self.setup_roadmap()
        self.rm("split", "2", "Two a", "a works", "Two b", "b works", check=True)
        text = self.read("ROADMAP.md")
        self.refused(self.rm("move", "2.2", "--first"), "[2.2] is a part of [2]")
        self.assertEqual(self.read("ROADMAP.md"), text)

    def test_the_target_cannot_be_the_item_its_parts_or_a_part_of_another_item(self):
        self.setup_roadmap()
        self.rm("split", "2", "Two a", "a works", "Two b", "b works", check=True)
        text = self.read("ROADMAP.md")
        self.refused(self.rm("move", "2", "--before", "2"), "itself")
        self.refused(self.rm("move", "2", "--after", "2.1"), "own part [2.1]")
        self.refused(self.rm("move", "1", "--after", "2.1"), "[2.1] is a part of [2]")
        self.assertEqual(self.read("ROADMAP.md"), text)

    def test_an_item_with_a_branch_a_pr_or_a_landed_commit_does_not_move(self):
        self.setup_roadmap()
        self.git("branch", "bstack/1-one")
        self.refused(self.rm("move", "1", "--after", "3"), "[1] is not unstarted", "bstack/1-one")
        self.git("branch", "bstack/2-two")
        self.git("push", "-q", "origin", "bstack/2-two")
        self.git("branch", "-D", "bstack/2-two")
        self.refused(self.rm("move", "2", "--after", "3"), "origin/bstack/2-two")
        self.git("branch", "bstack/3-three")
        self.set_gh({"prs": {"bstack/3-three": [dict(pr(7, "OPEN", "bstack/3-three"), title="[3] Three")]}})
        self.refused(self.rm("move", "3", "--first"), "[3] is not unstarted")
        self.unchanged()

    def test_an_item_with_a_landed_commit_does_not_move(self):
        self.setup_roadmap()
        self.commit_file("a.txt", "a\n", "[1] One (#2)")
        self.refused(self.rm("move", "1", "--after", "3"), "[1] is not unstarted", "[1] One")
        self.unchanged()

    def test_an_item_with_a_started_part_does_not_move(self):
        self.setup_roadmap()
        self.rm("split", "2", "Two a", "a works", "Two b", "b works", check=True)
        text = self.read("ROADMAP.md")
        self.git("branch", "bstack/2.1-two-a")
        self.refused(self.rm("move", "2", "--first"), "[2] is not unstarted", "bstack/2.1-two-a")
        self.assertEqual(self.read("ROADMAP.md"), text)

    def test_an_unstarted_item_cannot_go_above_one_that_is_doing_or_in_review(self):
        self.setup_roadmap()
        self.git("branch", "bstack/1-one")
        for argv in (["move", "3", "--first"], ["move", "3", "--before", "1"], ["move", "2", "--first", "--dry-run"]):
            self.refused(self.rm(*argv), "item [1] is doing but an item above it is still todo")
        self.unchanged()
        self.git("branch", "bstack/2-two")
        self.set_gh({"prs": {"bstack/2-two": [dict(pr(8, "OPEN", "bstack/2-two"), title="[2] Two")]}})
        self.write("ROADMAP.md", THREE.replace("### [1] One\n", "### [1] One\n- Status: blocked\n- Notes: x\n", 1))
        self.refused(self.rm("move", "3", "--before", "2"), "item [2] is review")

    def test_a_roadmap_that_already_fails_lint_is_not_touched(self):
        self.setup_roadmap(roadmap_text(items(("1", "One"), ("2", "Two"), ("3", "Three"), ("3", "Three again"))))
        text = self.read("ROADMAP.md")
        p = self.rm("move", "1", "--first")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("duplicate id [3]", p.stdout)
        self.assertEqual(self.read("ROADMAP.md"), text)

    def test_add_takes_no_position_flag_but_after(self):
        self.setup_roadmap()
        for flag in (["--first"], ["--before", "1"]):
            p = self.rm("add", "--title", "New", "--done-when", "it works", *flag)
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.unchanged()
        self.assertEqual(self.rm("add", "--title", "New", "--done-when", "it works", "--after", "1").returncode, 0)
        self.assertEqual(self.order(), ["1", "4", "2", "3"])


class OnlyAddItemReorders(unittest.TestCase):
    def test_add_item_names_move_and_asks_first_and_run_roadmap_never_mentions_it(self):
        with open(os.path.join(ROOT, "skills", "add-item", "SKILL.md")) as f:
            skill = f.read()
        self.assertIn("roadmap.py move", skill)
        self.assertRegex(skill, r"(?i)confirm[^.\n]*\bevery move\b|\bevery move\b[^.\n]*confirm")
        run_roadmap = os.path.join(ROOT, "skills", "run-roadmap")
        p = subprocess.run(["grep", "-rnE", "-e", r"roadmap\.py move", "-e", r"--before", "-e", r"--first", run_roadmap,
                            "--exclude-dir=__pycache__", "--exclude=roadmap.py"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1, "run-roadmap must not call or document move:\n" + p.stdout)
        self.assertTrue(os.path.exists(os.path.join(RUN, "roadmap.py")))


if __name__ == "__main__":
    unittest.main()
