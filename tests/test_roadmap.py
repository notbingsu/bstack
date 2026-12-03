"""roadmap.py: lint, the few edits it allows, split, init, and atomic writes."""
import os
import sys
import unittest

from helpers import RUN, ROOT, RepoCase, item, pr, roadmap_text

ONE = roadmap_text(item("1", "First", "- Why: because\n"))


class Lint(RepoCase):
    def lint(self, text):
        self.write("ROADMAP.md", text)
        return self.rm("lint")

    def test_an_item_needs_only_a_done_when(self):
        self.repo_setup()
        self.assertEqual(self.lint(ONE).returncode, 0)

    def test_errors_name_the_problem(self):
        self.repo_setup()
        cases = [
            (roadmap_text("### [1] A\n- Status: doing-ish\n- Done when: x\n"), "bad Status"),
            (roadmap_text("### [1] A\n- Status: blocked\n- Done when: x\n"), "blocked but Notes does not say why"),
            (roadmap_text("### [1] A\n- Why: x\n"), "no 'Done when'"),
            (roadmap_text(item("1", "A") + "\n" + item("1", "B")), "duplicate id"),
            (roadmap_text(item("1.1", "Part")), "no parent item"),
            (ONE.replace("## Inbox\n\n", ""), "sections must be exactly"),
            (ONE.replace("- Review: human", "- Stack: x"), "Review: human"),
        ]
        for text, expect in cases:
            p = self.lint(text)
            self.assertEqual(p.returncode, 1, expect)
            self.assertIn(expect, p.stdout)

    def test_a_roadmap_written_by_the_old_bstack_still_lints(self):
        # Before: a done item without a PR, or a later item ahead of an earlier one, was an error. Git decides now.
        self.repo_setup()
        old = "- Status: review\n- Base: main @ 835d927\n- PR: https://github.com/a/b/pull/1\n"
        text = roadmap_text(item("1", "A", old) + "\n" + item("2", "B", "- Status: done\n"))
        self.assertEqual(self.lint(text).returncode, 0)

    def test_comments_are_never_parsed(self):
        self.repo_setup()
        text = ONE.replace("## Items\n\n", "## Items\n\n<!--\n### [9] Example\n- Status: bogus\n-->\n")
        self.assertEqual(self.lint(text).returncode, 0)


class Edits(RepoCase):
    def test_blocked_needs_a_reason_and_todo_unblocks(self):
        self.repo_setup(roadmap=ONE)
        p = self.rm("set", "1", "status", "blocked")
        self.assertEqual(p.returncode, 1)
        self.assertIn("would leave the roadmap invalid", p.stdout)
        self.assertEqual(self.read("ROADMAP.md"), ONE, "a refused edit changes nothing")
        self.assertEqual(self.rm("note", "1", "needs a design call").returncode, 0)
        self.assertEqual(self.rm("set", "1", "status", "blocked").returncode, 0)
        self.assertEqual(self.rm("get", "1", "status").stdout.strip(), "blocked")
        self.assertEqual(self.rm("set", "1", "status", "todo").returncode, 0)
        self.assertEqual(self.rm("get", "1", "status").stdout.strip(), "todo")

    def test_note_appends_a_line_and_keeps_the_file_valid(self):
        self.repo_setup(roadmap=ONE)
        self.rm("note", "1", "first")
        self.rm("note", "1", "second")
        self.assertEqual(self.rm("get", "1", "notes").stdout.strip(), "first - second")
        self.assertEqual(self.rm("lint").returncode, 0)

    def test_set_single_line_fields_only(self):
        self.repo_setup(roadmap=ONE)
        self.assertEqual(self.rm("set", "1", "why", "new why").returncode, 0)
        self.assertEqual(self.rm("get", "1", "why").stdout.strip(), "new why")
        self.assertEqual(self.rm("set", "1", "why", "two\nlines").returncode, 2)
        self.assertEqual(self.rm("set", "1", "colour", "red").returncode, 2)
        self.assertEqual(self.rm("get", "9", "why").returncode, 2)

    def test_a_failed_write_leaves_the_file_whole_and_no_temp_file(self):
        self.repo_setup(roadmap=ONE)
        sys.path.insert(0, RUN)
        try:
            import roadmap
        finally:
            sys.path.remove(RUN)
        stray = lambda: [f for f in os.listdir(self.dir) if f.startswith(".roadmap-")]
        real = os.replace

        def boom(*a):
            raise OSError("disk full")

        os.replace = boom
        try:
            with self.assertRaises(OSError):
                roadmap.write_atomic(self.path("ROADMAP.md"), "partial")
        finally:
            os.replace = real
        self.assertEqual(self.read("ROADMAP.md"), ONE)
        self.assertEqual(stray(), [])
        roadmap.write_atomic(self.path("ROADMAP.md"), "whole")
        self.assertEqual(self.read("ROADMAP.md"), "whole")
        self.assertEqual(stray(), [])


class Split(RepoCase):
    def split(self, id_="1"):
        return self.rm("split", id_, "Part a", "does a", "Part b", "does b")

    def test_split_makes_a_container_and_next_takes_the_first_part(self):
        self.repo_setup(roadmap=ONE)
        p = self.split()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(self.rm("lint").returncode, 0)
        text = self.read("ROADMAP.md")
        self.assertIn("### [1.1] Part a\n- Done when: does a", text)
        self.assertNotIn("Status: todo", text, "parts carry no stored status")
        self.assertIn("split into [1.1], [1.2]", self.rm("get", "1", "notes").stdout)
        self.assertEqual(self.rm("next").stdout.split("\t")[:3], ["1.1", "todo", "Part a"])
        self.assertEqual(self.rm("get", "1", "status").stdout.strip(), "", "a container has no state of its own")

    def test_split_refuses_a_done_or_already_split_or_in_review_item(self):
        text = roadmap_text(item("1", "A") + "\n" + item("2", "B", "- Status: done\n") + "\n" + item("3", "C"))
        self.repo_setup(roadmap=text)
        self.assertIn("only a todo or doing item", self.split("2").stdout)
        self.assertEqual(self.split("3").returncode, 0)
        self.assertIn("already has parts", self.split("3").stdout)
        self.git("branch", "bstack/1-a")
        self.set_gh({"prs": {"bstack/1-a": [pr(1, branch="bstack/1-a")]}})
        self.assertIn("only a todo or doing item", self.split("1").stdout)

    def test_split_needs_two_parts(self):
        self.repo_setup(roadmap=ONE)
        self.assertEqual(self.rm("split", "1", "only", "one").returncode, 2)


class Add(RepoCase):
    def fresh(self):
        self.repo_setup()
        self.rm("init", "--goal", "Ship it", "--inbox", "no CI found", check=True)

    def add(self, *args):
        return self.rm("add", *args)

    def test_the_first_item_goes_into_a_new_roadmap_and_leaves_everything_else_alone(self):
        self.fresh()
        before = self.read("ROADMAP.md")
        p = self.add("--title", "Add a health check", "--done-when", "GET /health returns 200")
        self.assertEqual((p.returncode, p.stdout.strip()), (0, "added [1] Add a health check"), p.stderr)
        after = self.read("ROADMAP.md")
        self.assertEqual(self.rm("lint").returncode, 0)
        self.assertIn("### [1] Add a health check\n- Done when: GET /health returns 200\n", after)
        self.assertEqual(after.split("## Inbox")[1], before.split("## Inbox")[1], "Inbox and Parked are never touched")
        self.assertEqual(after.split("\n### [1] Add a health check")[0] + "\n", before.split("## Inbox")[0].rstrip("\n") + "\n\n", "the template comment and Constraints are kept")
        self.assertEqual(self.status()["1"]["status"], "todo")

    def test_ids_count_up_and_every_field_is_written(self):
        self.fresh()
        self.add("--title", "One", "--done-when", "a")
        p = self.add("--title", "Two", "--done-when", "b", "--why", "unlocks three", "--verify", "pytest -q", "--notes", "no new deps")
        self.assertEqual(p.stdout.strip(), "added [2] Two")
        text = self.read("ROADMAP.md")
        self.assertIn("### [2] Two\n- Why: unlocks three\n- Done when: b\n- Verify: `pytest -q`\n- Notes: no new deps\n", text)
        self.assertLess(text.index("### [1]"), text.index("### [2]"))
        self.add("--title", "Three", "--done-when", "c", "--verify", "`make check`")
        self.assertIn("- Verify: `make check`\n", self.read("ROADMAP.md"), "a command already in backticks is not wrapped twice")
        self.assertEqual(self.rm("get", "2", "verify").stdout.strip(), "`pytest -q`")

    def test_after_puts_the_item_in_the_run_order_you_want_with_the_next_free_id(self):
        self.fresh()
        for t in ("One", "Two"):
            self.add("--title", t, "--done-when", "x")
        p = self.add("--title", "Urgent", "--done-when", "y", "--after", "1")
        self.assertEqual(p.stdout.strip(), "added [3] Urgent")
        text = self.read("ROADMAP.md")
        self.assertEqual([text.index("### [%s]" % i) for i in (1, 3, 2)], sorted(text.index("### [%s]" % i) for i in (1, 2, 3)))
        self.assertEqual(self.rm("lint").returncode, 0)

    def test_after_a_split_item_lands_after_its_last_part_and_ids_ignore_parts(self):
        self.fresh()
        self.add("--title", "Big", "--done-when", "x")
        self.add("--title", "Tail", "--done-when", "z")
        self.rm("split", "1", "Part a", "does a", "Part b", "does b", check=True)
        p = self.add("--title", "Extra", "--done-when", "y", "--after", "1")
        self.assertEqual(p.stdout.strip(), "added [3] Extra", "[1.1] and [1.2] do not count as ids of their own")
        text = self.read("ROADMAP.md")
        self.assertLess(text.index("### [1.2]"), text.index("### [3]"))
        self.assertLess(text.index("### [3]"), text.index("### [2]"))
        self.assertEqual(self.rm("lint").returncode, 0)

    def test_bad_input_changes_nothing(self):
        self.fresh()
        before = self.read("ROADMAP.md")
        cases = [
            (("--title", "x"), 2), (("--done-when", "x"), 2), (("--title", " ", "--done-when", "x"), 2),
            (("--title", "a\nb", "--done-when", "x"), 2), (("--title", "a", "--done-when", "x", "--colour", "red"), 2),
            (("--title", "a", "--title", "b", "--done-when", "x"), 2), (("--title", "a", "--done-when", "x", "--after", "9"), 2),
        ]
        for args, rc in cases:
            self.assertEqual(self.add(*args).returncode, rc, args)
        self.assertEqual(self.read("ROADMAP.md"), before)

    def test_a_roadmap_that_does_not_lint_is_not_written_to(self):
        self.repo_setup(roadmap=roadmap_text("### [1] A\n- Why: no predicate\n"))
        before = self.read("ROADMAP.md")
        p = self.add("--title", "B", "--done-when", "x")
        self.assertEqual(p.returncode, 1)
        self.assertIn("no 'Done when'", p.stdout)
        self.assertEqual(self.read("ROADMAP.md"), before)

    def test_dry_run_shows_the_exact_text_and_writes_nothing(self):
        self.fresh()
        self.add("--title", "One", "--done-when", "a")
        before = self.read("ROADMAP.md")
        p = self.add("--dry-run", "--title", "Two", "--done-when", "b", "--why", "because", "--verify", "pytest", "--after", "1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("would add [2] Two, right after [1]. Nothing was written", p.stdout)
        self.assertIn("### [2] Two\n- Why: because\n- Done when: b\n- Verify: `pytest`", p.stdout)
        self.assertEqual(self.read("ROADMAP.md"), before)
        real = self.add("--title", "Two", "--done-when", "b", "--why", "because", "--verify", "pytest", "--after", "1")
        self.assertEqual(real.stdout.strip(), "added [2] Two", "the dry run predicted the id the real add used")
        self.assertIn(p.stdout.split("Nothing was written:\n")[1].strip(), self.read("ROADMAP.md"), "and the text it showed is the text written")

    def test_dry_run_still_refuses_what_a_real_add_would_refuse(self):
        self.fresh()
        for args in (("--title", "x"), ("--title", "a\nb", "--done-when", "x"), ("--title", "a", "--done-when", "x", "--after", "9")):
            self.assertEqual(self.add("--dry-run", *args).returncode, 2, args)
        self.write("ROADMAP.md", roadmap_text("### [1] A\n- Why: no predicate\n"))
        self.assertEqual(self.add("--dry-run", "--title", "B", "--done-when", "x").returncode, 1)

    def test_a_title_that_would_open_a_comment_is_refused_by_both_dry_run_and_add(self):
        self.fresh()
        before = self.read("ROADMAP.md")
        for args in (("--dry-run",), ()):
            p = self.add(*args, "--title", "Oops <!-- hide the rest", "--done-when", "x")
            self.assertEqual(p.returncode, 1, args)
            self.assertIn("REFUSED", p.stdout)
        self.assertEqual(self.read("ROADMAP.md"), before)

    def test_the_skill_cannot_lose_its_confirmation_step_unnoticed(self):
        with open(os.path.join(ROOT, "skills", "add-item", "SKILL.md")) as f:
            text = f.read()
        draft, ask, add = text.index("add --dry-run"), text.index("AskUserQuestion"), text.index("Add, once confirmed")
        self.assertLess(draft, ask)
        self.assertLess(ask, add, "the question comes after the draft and before the write")
        for must in ("Add nothing before the answer", "needs input: confirm these items", "ask again, even for a repeat"):
            self.assertIn(must, text)
        with open(os.path.join(ROOT, "skills", "run-roadmap", "SKILL.md")) as f:
            self.assertIn("never add an item yourself", f.read(), "the orchestrator must not add items")

    def test_it_works_on_a_roadmap_with_items_and_no_blank_line_before_inbox(self):
        self.repo_setup(roadmap=ONE)
        self.assertEqual(self.add("--title", "Next", "--done-when", "x").returncode, 0)
        self.assertEqual(self.rm("lint").returncode, 0)
        self.assertEqual(self.rm("next").stdout.split("\t")[:3], ["1", "todo", "First"])


class Init(RepoCase):
    def test_init_writes_a_roadmap_that_lints_and_never_overwrites(self):
        self.repo_setup()
        p = self.rm("init", "--goal", "Ship it", "--stack", "python", "--check", "pytest", "--size-ignore", "uv.lock", "--inbox", "no CI found")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        text = self.read("ROADMAP.md")
        for want in ("Ship it", "- Stack: python", "- Check: pytest", "- Size ignore: uv.lock", "- no CI found"):
            self.assertIn(want, text)
        self.assertEqual(self.rm("lint").returncode, 0)
        self.assertEqual(self.rm("size-ignore").stdout.strip(), "uv.lock")
        again = self.rm("init", "--goal", "Other")
        self.assertEqual(again.returncode, 1)
        self.assertIn("already exists", again.stdout)
        self.assertIn("Ship it", self.read("ROADMAP.md"))

    def test_init_needs_a_goal_and_rejects_a_comma_in_size_ignore(self):
        self.repo_setup()
        self.assertEqual(self.rm("init").returncode, 2)
        self.assertEqual(self.rm("init", "--goal", "g", "--size-ignore", "a,b").returncode, 2)
        self.assertFalse(os.path.exists(self.path("ROADMAP.md")))

    def test_the_template_in_the_plugin_lints(self):
        self.repo_setup()
        with open(os.path.join(ROOT, "templates", "ROADMAP.md")) as f:
            self.write("ROADMAP.md", f.read().replace("One or two sentences: what this project is and what \"finished\" looks like.", "A goal."))
        self.assertEqual(self.rm("lint").returncode, 0)


if __name__ == "__main__":
    unittest.main()
