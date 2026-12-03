"""lint checks the roadmap against git and GitHub: a rename, a delete or a reorder that would orphan a branch or a PR is an error."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # so `python3 -m unittest tests.test_lint_flight` finds helpers
from helpers import RepoCase, item, pr, roadmap_text  # noqa: E402

TWO = roadmap_text(item("1", "First") + "\n" + item("2", "Second"))


def titled(number, title, state="OPEN", branch=""):
    return dict(pr(number, state, branch), title=title)


class Case(RepoCase):
    def fails(self, p, *names, rc=1, msg=""):
        self.assertEqual(p.returncode, rc, msg + "\n" + p.stdout + p.stderr)
        for name in names:
            self.assertIn(name, p.stdout, msg)
        return p


class Lint(Case):
    def test_a_clean_roadmap_with_work_in_flight_exits_0(self):
        self.repo_setup(roadmap=TWO)
        self.commit_file("a.txt", "a\n", "[1] First (#3)")
        self.git("branch", "bstack/2-second")
        self.set_gh({"prs": {"bstack/2-second": [titled(3, "[2] Second", "CLOSED", "bstack/2-second"),
                                                 titled(4, "[2] Second", branch="bstack/2-second")]}})
        p = self.rm("lint")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("OK", p.stdout)

    def test_a_branch_with_no_item_fails_local_or_on_origin(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/1.1-part")
        self.fails(self.rm("lint"), "branch bstack/1.1-part has no item [1.1]")
        self.git("branch", "-D", "bstack/1.1-part")
        self.git("branch", "bstack/3")
        self.git("push", "-q", "origin", "bstack/3")
        self.git("branch", "-D", "bstack/3")
        self.fails(self.rm("lint"), "branch origin/bstack/3 has no item [3]")

    def test_deleting_an_item_that_has_a_branch_fails(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/2-second")
        self.write("ROADMAP.md", roadmap_text(item("1", "First")))
        self.fails(self.rm("lint"), "bstack/2-second", "[2]")

    def test_an_open_or_merged_pr_with_another_title_fails_and_a_closed_one_does_not(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/1-first")
        for state in ("OPEN", "MERGED"):
            self.set_gh({"prs": {"bstack/1-first": [titled(5, "[1] Old name", state, "bstack/1-first")]}})
            self.fails(self.rm("lint"), "item [1]", "'[1] Old name'", "PR #5")
        self.set_gh({"prs": {"bstack/1-first": [titled(5, "[1] Old name", "CLOSED", "bstack/1-first")]}})
        self.assertEqual(self.rm("lint").returncode, 0)

    def test_a_commit_on_main_with_another_title_fails(self):
        self.repo_setup(roadmap=TWO)
        self.commit_file("x.txt", "x\n", "[7] Some item that was deleted (#9)")
        self.assertEqual(self.rm("lint").returncode, 0, "a commit for an item no longer listed is not an error")
        self.commit_file("a.txt", "a\n", "[1] Old name (#2)")
        self.fails(self.rm("lint"), "item [1]", "'Old name'")

    def test_a_reused_id_fails_from_git_alone(self):
        self.repo_setup(roadmap=TWO)
        self.set_gh({"prs": {}, "fail": True})
        self.write("ROADMAP.md", roadmap_text(item("1", "First") + "\n" + item("2", "Something new")))
        self.fails(self.rm("lint"), "id [2] is reused", "'Second'")
        self.git("commit", "-q", "-am", "rename by hand")
        self.fails(self.rm("lint"), "id [2] is reused", msg="committing the rename does not make it right")
        self.assertEqual(self.gh_calls(), [], "the id-reuse check reads only git")

    def test_an_id_given_back_after_a_delete_fails(self):
        self.repo_setup(roadmap=TWO)
        self.commit_file("ROADMAP.md", roadmap_text(item("1", "First")), "drop [2]")
        self.write("ROADMAP.md", roadmap_text(item("1", "First") + "\n" + item("2", "Another")))
        self.fails(self.rm("lint"), "id [2] is reused")

    def test_a_todo_item_above_one_in_flight_fails_unless_that_one_is_blocked(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/2-second")
        self.fails(self.rm("lint"), "item [2] is doing", "/bstack:add-item")
        self.set_gh({"prs": {"bstack/2-second": [titled(4, "[2] Second", branch="bstack/2-second")]}})
        self.fails(self.rm("lint"), "item [2] is review")
        self.write("ROADMAP.md", roadmap_text(item("1", "First") + "\n" + item("2", "Second", "- Status: blocked\n- Notes: paused\n")))
        self.assertEqual(self.rm("lint").returncode, 0)

    def test_unreadable_github_exits_3_and_names_the_checks(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/1-first")
        self.set_gh({"prs": {}, "fail": True})
        self.fails(self.rm("lint"), "GitHub is not readable", "PR title check", "order check", rc=3)
        self.git("branch", "bstack/9-orphan")
        self.fails(self.rm("lint"), "bstack/9-orphan", "PR title check", msg="an error git alone can see still fails the lint")

    def test_with_no_origin_the_pr_checks_are_skipped(self):
        self.repo_setup(with_origin=False, roadmap=TWO)
        self.git("branch", "bstack/1-first")
        self.set_gh({"prs": {"bstack/1-first": [titled(5, "[1] Old name", branch="bstack/1-first")]}})
        self.assertEqual(self.rm("lint").returncode, 0)
        self.assertEqual(self.gh_calls(), [])


class NextAction(Case):
    def test_next_action_stops_with_the_errors_lint_gives(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/9-orphan")
        lint = self.rm("lint")
        p = self.rm("next-action")
        self.assertEqual(p.returncode, 1)
        a = json.loads(p.stdout)
        self.assertEqual((a["action"], a["stop"]), ("fix-roadmap", True))
        self.assertEqual(a["errors"], lint.stdout.splitlines())
        self.assertNotIn("add-item", a["why"])

    def test_an_order_error_tells_the_human_to_run_add_item(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/2-second")
        a = json.loads(self.rm("next-action").stdout)
        self.assertEqual(a["action"], "fix-roadmap")
        self.assertIn("/bstack:add-item", a["why"])
        self.assertIn("never reorders", a["why"])
        self.assertTrue(any("item [2] is doing" in e for e in a["errors"]))


class Writes(Case):
    def added(self, *extra):
        p = self.rm("add", "--title", "New", "--done-when", "x", *extra)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def test_add_never_hands_out_an_id_git_has_seen(self):
        self.repo_setup(roadmap=TWO)
        self.write("ROADMAP.md", roadmap_text(item("1", "First")))
        self.assertIn("would add [3] New", self.added("--dry-run"))
        self.assertIn("added [3] New", self.added(), "[2] is in a committed roadmap, though deleted here")
        self.git("checkout", "-q", "--", "ROADMAP.md")
        self.commit_file("ROADMAP.md", roadmap_text(item("1", "First")), "drop [2]")
        self.assertIn("added [3] New", self.added(), "and still after the delete is committed")

    def test_add_skips_ids_held_by_a_branch_or_a_commit_on_main(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/5-gone")
        self.assertIn("added [6] New", self.added())
        self.commit_file("a.txt", "a\n", "[8] Landed and since deleted (#1)")
        self.assertIn("added [9] New", self.added())

    def test_add_refuses_to_put_an_unstarted_item_above_one_in_flight(self):
        self.repo_setup(roadmap=TWO)
        self.commit_file("a.txt", "a\n", "[1] First (#1)")
        self.git("branch", "bstack/2-second")
        before = self.read("ROADMAP.md")
        for dry in (("--dry-run",), ()):
            p = self.rm("add", "--title", "New", "--done-when", "x", "--after", "1", *dry)
            self.fails(p, "REFUSED", "item [2] is doing")
        self.assertEqual(self.read("ROADMAP.md"), before)
        self.assertIn("added [3] New", self.added(), "at the end it is fine")

    def test_set_refuses_to_unblock_an_item_into_an_order_error(self):
        blocked = item("2", "Second", "- Status: blocked\n- Notes: paused\n")
        self.repo_setup(roadmap=roadmap_text(item("1", "First") + "\n" + blocked))
        self.git("branch", "bstack/2-second")
        before = self.read("ROADMAP.md")
        self.fails(self.rm("set", "2", "status", "todo"), "REFUSED", "item [2] is doing")
        self.assertEqual(self.read("ROADMAP.md"), before)

    def test_note_refuses_to_hide_an_item_that_has_a_branch(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First") + "\n### [2] Second\n- Done when: a --> b\n"))
        self.commit_file("a.txt", "a\n", "[1] First (#1)")
        self.git("branch", "bstack/2-second")
        before = self.read("ROADMAP.md")
        self.fails(self.rm("note", "1", "<!-- hide what follows"), "REFUSED", "bstack/2-second")
        self.assertEqual(self.read("ROADMAP.md"), before)

    def test_split_refuses_to_put_new_parts_above_an_item_in_flight(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/1-first")
        self.git("branch", "bstack/2-second")
        before = self.read("ROADMAP.md")
        self.fails(self.rm("split", "1", "Part a", "does a", "Part b", "does b"), "REFUSED", "item [2] is doing")
        self.assertEqual(self.read("ROADMAP.md"), before)

    def test_an_error_that_was_already_there_does_not_block_other_edits(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/9-orphan")
        self.assertEqual(self.rm("note", "1", "still fine").returncode, 0)
        self.assertEqual(self.rm("get", "1", "notes").stdout.strip(), "still fine")


if __name__ == "__main__":
    unittest.main()
