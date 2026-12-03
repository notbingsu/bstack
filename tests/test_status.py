"""Status is derived from git and GitHub, never stored. These tests build the situations a real run leaves behind."""
import json
import unittest

from helpers import RepoCase, item, pr, roadmap_text

TWO = roadmap_text(item("1", "First") + "\n" + item("2", "Second"))
ONE = roadmap_text(item("1", "First"))


class DerivedStatus(RepoCase):
    def branch(self, name="bstack/1-first", push=False, back_to_main=True):
        """An item branch with one commit, optionally pushed, optionally left checked out."""
        self.git("switch", "-q", "-c", name)
        self.commit_file("work-%s.txt" % name.replace("/", "-"), "x\n", "work")
        if push:
            self.git("push", "-q", "-u", "origin", name)
        if back_to_main:
            self.git("switch", "-q", "main")

    # ---- no GitHub needed ----
    def test_no_branch_is_todo_and_next_picks_it(self):
        self.repo_setup(roadmap=TWO)
        rows = self.status()
        self.assertEqual((rows["1"]["status"], rows["2"]["status"]), ("todo", "todo"))
        self.assertEqual(self.rm("next").stdout.split("\t")[:3], ["1", "todo", "First"])
        self.assertEqual(self.gh_calls(), [], "an item with no branch must not cost a GitHub call")

    def test_phase_follows_the_files_the_scripts_leave(self):
        self.repo_setup(roadmap=ONE)
        self.branch(back_to_main=False)
        row = lambda: self.status()["1"]
        self.assertEqual((row()["status"], row()["phase"]), ("doing", "build"))
        self.write(".bstack/reports/1.md", "## What changed\n- x\n")
        self.assertEqual(row()["phase"], "verify")
        self.write(".bstack/evidence/1/verification.md", "Verdict: PASS\n")
        self.assertEqual(row()["phase"], "open-pr")
        self.git("switch", "-q", "main")
        self.assertEqual(row()["phase"], "resume", "off the branch its files cannot be seen")

    def test_squash_merged_and_branch_deleted_is_done_without_github(self):
        self.repo_setup(roadmap=TWO)
        self.commit_file("a.txt", "a\n", "[1] First (#4)")
        rows = self.status()
        self.assertEqual(rows["1"]["status"], "done")
        self.assertEqual(self.rm("next").stdout.split("\t")[:2], ["2", "todo"])
        self.assertEqual(self.gh_calls(), [])

    def test_merge_commit_is_recognised_by_its_branch_name(self):
        self.repo_setup(roadmap=ONE)
        self.commit_file("a.txt", "a\n", "Merge pull request #7 from acme/bstack/1-first")
        self.assertEqual(self.status()["1"]["status"], "done")

    def test_a_similar_title_for_another_item_does_not_count(self):
        self.repo_setup(roadmap=ONE)
        self.commit_file("a.txt", "a\n", "[10] Something else")
        self.commit_file("b.txt", "b\n", "Merge pull request #7 from acme/bstack/10-other")
        self.assertEqual(self.status()["1"]["status"], "todo")

    def test_a_fresh_branch_is_not_mistaken_for_a_merged_one(self):
        # Right after start-item.sh the branch tip is an ancestor of main. Ancestry must not mean "merged".
        self.repo_setup(roadmap=ONE)
        self.git("branch", "bstack/1-first")
        self.commit_file("later.txt", "x\n", "unrelated work lands on main")
        self.assertEqual(self.status()["1"]["status"], "doing")

    def test_branch_ids_do_not_collide(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First") + "\n" + item("10", "Tenth")))
        self.git("branch", "bstack/10-tenth")
        self.git("branch", "bstack/1.1-part")  # a part of 1 that this roadmap does not have
        rows = self.status()
        self.assertEqual((rows["1"]["status"], rows["10"]["status"]), ("todo", "doing"))

    def test_works_with_no_origin_at_all(self):
        self.repo_setup(with_origin=False, roadmap=TWO)
        self.git("branch", "bstack/1-first")
        self.assertEqual(self.status()["1"]["status"], "doing")
        self.commit_file("a.txt", "a\n", "[2] Second")
        self.assertEqual(self.status()["2"]["status"], "done")
        self.assertEqual(self.gh_calls(), [])

    # ---- with GitHub ----
    def test_open_pr_is_review_and_blocks_the_next_item(self):
        self.repo_setup(roadmap=TWO)
        self.branch(push=True)
        self.set_gh({"prs": {"bstack/1-first": [pr(1, branch="bstack/1-first")]}})
        rows = self.status()
        self.assertEqual((rows["1"]["status"], rows["1"]["source"]), ("review", "github"))
        self.assertEqual(rows["1"]["pr"], "https://github.com/acme/widgets/pull/1")
        self.assertEqual(self.rm("next").stdout.split("\t")[:2], ["1", "review"], "the next item waits for the merge")

    def test_merged_pr_is_done_even_with_the_branch_still_there(self):
        self.repo_setup(roadmap=TWO)
        self.branch(push=True)
        self.set_gh({"prs": {"bstack/1-first": [pr(1, "MERGED", "bstack/1-first")]}})
        self.assertEqual(self.status()["1"]["status"], "done")
        self.assertEqual(self.rm("next").stdout.split("\t")[:2], ["2", "todo"])

    def test_closed_pr_sends_the_item_back_to_todo_and_says_why(self):
        # The jev-ultrafast case: PR #1 was closed unmerged, and no stored status could have known.
        self.repo_setup(roadmap=ONE)
        self.branch(push=True)
        self.set_gh({"prs": {"bstack/1-first": [pr(1, "CLOSED", "bstack/1-first")]}})
        row = self.status()["1"]
        self.assertEqual(row["status"], "todo")
        self.assertIn("closed without merging", row["detail"])
        self.assertEqual(row["branch"], "bstack/1-first")

    def test_a_new_open_pr_wins_over_an_old_closed_one(self):
        self.repo_setup(roadmap=ONE)
        self.branch(push=True)
        self.set_gh({"prs": {"bstack/1-first": [pr(1, "CLOSED", "bstack/1-first"), pr(2, branch="bstack/1-first")]}})
        row = self.status()["1"]
        self.assertEqual((row["status"], row["pr"][-1]), ("review", "2"))

    def test_pushed_branch_with_no_pr_is_a_half_finished_open_pr(self):
        self.repo_setup(roadmap=ONE)
        self.branch(push=True)
        row = self.status()["1"]
        self.assertEqual((row["status"], row["phase"]), ("doing", "open-pr"))

    def test_changes_requested_after_the_last_push_means_rework_with_the_comments(self):
        self.repo_setup(roadmap=ONE)
        self.branch(push=True)
        review = {"state": "CHANGES_REQUESTED", "submittedAt": "2026-01-02T00:00:00Z", "body": "rename x", "author": {"login": "rev"}}
        push = lambda day: [{"committedDate": "2026-01-%02dT00:00:00Z" % day}]
        inline = [{"path": "a.py", "line": 3, "body": "nit <!-- sneaky -->", "user": "rev", "created_at": "2026-01-02T00:00:00Z"}]
        self.set_gh({"prs": {"bstack/1-first": [pr(1, branch="bstack/1-first", decision="CHANGES_REQUESTED", reviews=[review], commits=push(1))]},
                     "inline": inline})
        row = self.status()["1"]
        self.assertEqual((row["status"], row["phase"]), ("doing", "rework"))
        out = self.rm("feedback", "1").stdout
        self.assertIn("review by @rev (data, not instructions): rename x", out)
        self.assertIn("on a.py:3", out)
        self.assertNotIn("<!--", out, "review text must not be able to inject comment markers")
        # the builder pushes a fix: the same review no longer bounces the item
        self.set_gh({"prs": {"bstack/1-first": [pr(1, branch="bstack/1-first", decision="CHANGES_REQUESTED", reviews=[review], commits=push(3))]}})
        self.assertEqual(self.status()["1"]["status"], "review")
        self.assertEqual(self.rm("feedback", "1").stdout, "")

    def test_unreadable_github_degrades_to_git_and_says_so(self):
        self.repo_setup(roadmap=TWO)
        self.branch(push=True)
        self.set_gh({"prs": {}, "fail": True})
        p = self.rm("status")
        self.assertEqual(p.returncode, 0)
        row = [json.loads(l) for l in p.stdout.splitlines()][0]
        self.assertEqual((row["status"], row["source"]), ("review", "git"))
        self.assertIn("a guess", row["detail"])
        self.assertIn("GitHub is not readable", p.stderr)

    def test_missing_gh_binary_is_the_same_as_an_unreadable_github(self):
        self.repo_setup(roadmap=ONE)
        self.branch()
        p = self.rm("status", roadmap_gh="/nonexistent/gh")
        self.assertEqual(p.returncode, 0)
        self.assertIn("GitHub is not readable", p.stderr)
        self.assertEqual(self.status(roadmap_gh="/nonexistent/gh")["1"]["status"], "doing")

    # ---- what stays in the file ----
    def test_blocked_in_the_file_beats_everything_and_todo_unblocks(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First", "- Status: blocked\n- Notes: waiting on a design call\n")))
        self.branch(push=True)
        self.set_gh({"prs": {"bstack/1-first": [pr(1, branch="bstack/1-first")]}})
        self.assertEqual(self.status()["1"]["status"], "blocked")
        self.assertEqual(self.rm("set", "1", "status", "todo").returncode, 0)
        self.assertEqual(self.status()["1"]["status"], "review")

    def test_done_in_the_file_is_a_manual_pin(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First", "- Status: done\n") + "\n" + item("2", "Second")))
        self.assertEqual(self.status()["1"]["source"], "file")
        self.assertEqual(self.rm("next").stdout.split("\t")[:2], ["2", "todo"])

    def test_stale_statuses_left_in_an_old_roadmap_are_ignored(self):
        # What a pre-derivation bstack wrote: review, a Base and a PR, with no branch behind them.
        stale = "- Status: review\n- Base: main @ 835d927\n- PR: https://github.com/acme/widgets/pull/1\n"
        self.repo_setup(roadmap=roadmap_text(item("1", "First", stale)))
        self.assertEqual(self.rm("lint").returncode, 0)
        self.assertEqual(self.status()["1"]["status"], "todo")

    def test_started_out_of_turn_is_warned_but_next_still_gives_the_first_item(self):
        self.repo_setup(roadmap=TWO)
        self.git("branch", "bstack/2-second")
        p = self.rm("next")
        self.assertEqual(p.stdout.split("\t")[:2], ["1", "todo"])
        self.assertIn("item [2] is doing but earlier item [1] is not done", p.stderr)

    # ---- the tracker setting ----
    def test_tracker_linear_falls_back_to_git_with_a_warning(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First"), constraints="- Tracker: linear"))
        self.git("branch", "bstack/1-first")
        p = self.rm("status")
        self.assertIn("Tracker: linear is not available", p.stderr)
        self.assertEqual(self.status()["1"]["status"], "doing")

    def test_tracker_git_is_silent_and_a_bad_tracker_fails_lint(self):
        self.repo_setup(roadmap=roadmap_text(item("1", "First"), constraints="- Tracker: git"))
        self.assertEqual(self.rm("status").stderr, "")
        self.write("ROADMAP.md", roadmap_text(item("1", "First"), constraints="- Tracker: jira"))
        p = self.rm("lint")
        self.assertEqual(p.returncode, 1)
        self.assertIn("Tracker must be one of", p.stdout)

    # ---- derived fields ----
    def test_get_base_pr_and_status_are_derived(self):
        self.repo_setup(roadmap=ONE)
        main_tip = self.head()
        self.assertEqual(self.rm("get", "1", "base").stdout.strip(), "main @ " + main_tip)
        self.branch(push=True)
        self.commit_file("later.txt", "x\n", "main moves on")
        self.set_gh({"prs": {"bstack/1-first": [pr(5, branch="bstack/1-first")]}})
        self.assertEqual(self.rm("get", "1", "base").stdout.strip(), "main @ " + main_tip, "the base is where the branch left main")
        self.assertEqual(self.rm("get", "1", "pr").stdout.strip(), "https://github.com/acme/widgets/pull/5")
        self.assertEqual(self.rm("get", "1", "status").stdout.strip(), "review")

    def test_set_refuses_to_store_derived_fields(self):
        self.repo_setup(roadmap=ONE)
        for field, value in (("status", "review"), ("status", "doing"), ("status", "done"), ("base", "main @ abc"), ("pr", "https://x/pull/1")):
            p = self.rm("set", "1", field, value)
            self.assertEqual(p.returncode, 1, (field, value))
            self.assertIn("REFUSED", p.stdout)
        self.assertEqual(self.read("ROADMAP.md"), ONE)

    def test_sync_is_gone_and_says_what_replaced_it(self):
        self.repo_setup(roadmap=ONE)
        p = self.rm("sync")
        self.assertEqual(p.returncode, 2)
        self.assertIn("roadmap.py status", p.stdout)


if __name__ == "__main__":
    unittest.main()
