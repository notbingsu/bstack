"""setup.py permissions: adds bstack's rules to a settings file without touching anything else."""
import json
import os
import unittest

from helpers import ROOT, RepoCase

SETUP = os.path.join(ROOT, "skills", "setup", "scripts", "setup.py")


class Permissions(RepoCase):
    def perms(self, *args):
        return self.run_cmd(["python3", SETUP, "permissions"] + list(args))

    def settings(self, name="settings.local.json"):
        return json.loads(self.read(".claude/" + name))

    def test_check_reports_missing_rules_and_writes_nothing(self):
        self.repo_setup()
        p = self.run_cmd(["python3", SETUP, "permissions", "check"], check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("would add allow: Edit", p.stdout)
        self.assertFalse(os.path.exists(self.path(".claude")))

    def test_apply_adds_to_the_local_file_and_a_second_run_changes_nothing(self):
        self.repo_setup()
        self.perms("apply")
        first = self.read(".claude/settings.local.json")
        data = json.loads(first)
        self.assertIn("Edit", data["permissions"]["allow"])
        self.assertIn("Bash(gh pr merge:*)", data["permissions"]["deny"])
        self.assertFalse(os.path.exists(self.path(".claude/settings.json")))
        again = self.perms("apply")
        self.assertIn("already has every bstack rule", again.stdout)
        self.assertEqual(self.read(".claude/settings.local.json"), first)
        self.assertEqual(self.perms("check").returncode, 0)

    def test_the_plugin_path_replaces_the_placeholder(self):
        self.repo_setup()
        self.perms("apply")
        allow = self.settings()["permissions"]["allow"]
        self.assertIn("Bash(python3 %s/skills/*)" % ROOT, allow)
        self.assertFalse([r for r in allow if "{plugin_root}" in r])

    def test_existing_rules_and_other_settings_are_kept(self):
        self.repo_setup()
        self.write(".claude/settings.local.json", json.dumps(
            {"model": "opus", "permissions": {"allow": ["Bash(npm test:*)", "Edit"], "ask": ["Bash(rm:*)"], "deny": ["Read(.env)"]}}))
        self.perms("apply")
        s = self.settings()
        self.assertEqual(s["model"], "opus")
        self.assertEqual(s["permissions"]["ask"], ["Bash(rm:*)"])
        self.assertEqual(s["permissions"]["allow"][:2], ["Bash(npm test:*)", "Edit"])
        self.assertEqual(s["permissions"]["allow"].count("Edit"), 1)
        self.assertEqual(s["permissions"]["deny"][0], "Read(.env)")
        self.assertIn("Bash(gh pr merge:*)", s["permissions"]["deny"])

    def test_project_scope_writes_the_shared_file(self):
        self.repo_setup()
        self.perms("apply", "--scope", "project")
        self.assertIn("Write", self.settings("settings.json")["permissions"]["allow"])
        self.assertFalse(os.path.exists(self.path(".claude/settings.local.json")))

    def test_a_file_it_cannot_read_is_left_alone(self):
        self.repo_setup()
        for text in ("{not json", "[]", '{"permissions": {"allow": "Edit"}}'):
            self.write(".claude/settings.local.json", text)
            p = self.run_cmd(["python3", SETUP, "permissions", "apply"], check=False)
            self.assertEqual(p.returncode, 2, text)
            self.assertIn("was not changed", p.stderr)
            self.assertEqual(self.read(".claude/settings.local.json"), text)

    def test_bad_usage_and_no_repo(self):
        self.repo_setup()
        for args in ([], ["fix"], ["apply", "--scope", "user"], ["apply", "--scope"]):
            self.assertEqual(self.run_cmd(["python3", SETUP, "permissions"] + args, check=False).returncode, 2, args)
        outside = os.path.join(self.tmp, "plain")
        os.makedirs(outside)
        p = self.run_cmd(["python3", SETUP, "permissions", "apply"], check=False, cwd=outside)
        self.assertEqual(p.returncode, 2)
        self.assertIn("not a git repo", p.stderr)

    def test_no_rule_can_push_or_merge(self):
        with open(os.path.join(ROOT, "skills", "setup", "permissions.json")) as f:
            rules = json.load(f)
        for r in rules["allow"]:
            self.assertNotRegex(r, r"git push|gh pr|git reset|rm ")


if __name__ == "__main__":
    unittest.main()
