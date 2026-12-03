"""bstack reads its secrets from a project .env, checks the file is safe, and never prints a value."""
import json
import os
import stat
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # so `python3 -m unittest tests.test_envfile` finds helpers
from fake_notion import FakeNotion  # noqa: E402
from helpers import ROOT, RepoCase, roadmap_text  # noqa: E402

SCRIPTS = os.path.join(ROOT, "skills", "setup", "scripts")
SETUP = os.path.join(SCRIPTS, "setup.py")
ENVFILE = os.path.join(SCRIPTS, "envfile.py")
sys.path.insert(0, SCRIPTS)
import envfile  # noqa: E402

TOKEN = "ntn_FROMDOTENV0123456789"
WITH_DB = roadmap_text(constraints="- Notion database: db-1\n")


class Parse(unittest.TestCase):
    def test_the_forms_a_dotenv_file_has(self):
        got = envfile.parse('# a comment\n\nA=1\nexport B=2\nC = three  # trailing\nD="quoted # not a comment"\nE=\'single $HOME\'\n'
                            'F="say \\"hi\\" \\\\ done"\nG=\nnot a pair\n=novalue\n1BAD=x\n  H=indented\n')
        self.assertEqual(got, {"A": "1", "B": "2", "C": "three", "D": "quoted # not a comment", "E": "single $HOME",
                               "F": 'say "hi" \\ done', "G": "", "H": "indented"})

    def test_nothing_in_a_value_is_expanded_or_run(self):
        os.environ["BSTACK_PROBE"] = "expanded"
        self.addCleanup(os.environ.pop, "BSTACK_PROBE", None)
        got = envfile.parse('A=$BSTACK_PROBE\nB=${BSTACK_PROBE}\nC=$(touch /nonexistent/pwned)\nD=`id`\n')
        self.assertEqual(got, {"A": "$BSTACK_PROBE", "B": "${BSTACK_PROBE}", "C": "$(touch /nonexistent/pwned)", "D": "`id`"})

    def test_an_unterminated_quote_takes_the_rest_literally(self):
        self.assertEqual(envfile.parse('A="oops\n'), {"A": "oops"})


class Case(RepoCase):
    def setUp(self):
        super().setUp()
        self.repo_setup(roadmap=WITH_DB)
        self.env.pop("NOTION_TOKEN", None)

    def dotenv(self, text="NOTION_TOKEN=%s\n" % TOKEN, mode=0o600, ignore=True):
        self.write(".env", text)
        os.chmod(self.path(".env"), mode)
        if ignore:
            self.write(".gitignore", ".env\n")

    def setup(self, *args, env=None):
        return self.run_cmd(["python3", SETUP] + list(args), check=False, env=env or self.env)

    def envfile(self, *args):
        return self.run_cmd(["python3", ENVFILE] + list(args), check=False)


class Get(Case):
    def test_a_real_variable_wins_and_an_empty_value_counts_as_unset(self):
        self.dotenv("NOTION_TOKEN=from-file\nOTHER=\n")
        p = self.path(".env")
        self.assertEqual(envfile.get("NOTION_TOKEN", p), "from-file")
        os.environ["NOTION_TOKEN"] = "from-env"
        self.addCleanup(os.environ.pop, "NOTION_TOKEN", None)
        self.assertEqual(envfile.get("NOTION_TOKEN", p), "from-env")
        self.assertEqual(envfile.get("OTHER", p), "")
        self.assertEqual(envfile.get("MISSING", self.path("nope.env")), "")


class Check(Case):
    def test_no_env_file_passes(self):
        p = self.envfile("check")
        self.assertEqual((p.returncode, p.stdout.strip()), (0, "ok: no .env"))

    def test_an_ignored_untracked_private_env_passes(self):
        self.dotenv()
        p = self.envfile("check")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_a_tracked_env_fails(self):
        self.dotenv(ignore=False)
        self.git("add", "-f", ".env")
        self.git("commit", "-q", "-m", "oops")
        p = self.envfile("check")
        self.assertEqual(p.returncode, 1)
        self.assertIn("tracked by git", p.stderr)
        self.assertIn("rotate", p.stderr)

    def test_an_env_that_git_does_not_ignore_fails(self):
        self.dotenv(ignore=False)
        p = self.envfile("check")
        self.assertEqual(p.returncode, 1)
        self.assertIn("not ignored by git", p.stderr)

    def test_an_env_readable_by_others_fails(self):
        self.dotenv(mode=0o644)
        p = self.envfile("check")
        self.assertEqual(p.returncode, 1)
        self.assertIn("readable by other users (mode 644)", p.stderr)

    def test_every_problem_is_listed_and_no_value_is_printed(self):
        self.dotenv(mode=0o640, ignore=False)
        p = self.envfile("check")
        self.assertEqual(len(p.stderr.strip().splitlines()), 2, p.stderr)
        self.assertNotIn(TOKEN, p.stdout + p.stderr)

    def test_the_env_connector_is_required_and_fails_setup_check(self):
        self.dotenv(mode=0o644)
        p = self.setup("check", "--required")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("FAIL env", p.stdout)
        self.assertIn("chmod 600", p.stdout + p.stderr)
        self.assertIn("envfile.py init", p.stdout.split("fix:")[1], "the fix line itself says to run init, which sets the mode")
        self.assertIn("envfile.py init", p.stdout, "the fix line names the real folder, not {scripts}")
        self.assertNotIn("{scripts}", p.stdout)
        self.assertEqual(self.setup("check", "--only", "env").returncode, 1)
        os.chmod(self.path(".env"), 0o600)
        self.write(".gitignore", ".env\n")
        self.assertEqual(self.setup("check", "--only", "env").returncode, 0)


class Init(Case):
    def test_it_creates_a_private_env_from_the_example_and_ignores_it(self):
        p = self.setup("env", "init")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(stat.S_IMODE(os.stat(self.path(".env")).st_mode), 0o600)
        with open(os.path.join(ROOT, "skills", "setup", "env.example")) as f:
            self.assertEqual(self.read(".env"), f.read())
        self.assertEqual(self.read(".gitignore"), ".env\n")
        self.assertEqual(self.envfile("check").returncode, 0)

    def test_run_twice_it_changes_nothing(self):
        self.setup("env", "init")
        self.write(".env", "NOTION_TOKEN=%s\n" % TOKEN)
        before = (self.read(".env"), self.read(".gitignore"))
        p = self.setup("env", "init")
        self.assertEqual(p.returncode, 0)
        self.assertIn("already exists", p.stdout)
        self.assertEqual((self.read(".env"), self.read(".gitignore")), before)

    def test_it_tightens_a_loose_env_without_touching_its_contents_so_nobody_runs_chmod(self):
        self.dotenv(mode=0o644, ignore=False)
        before = self.read(".env")
        self.assertEqual(self.setup("check", "--only", "env").returncode, 1)
        p = self.setup("env", "init")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("was mode 644 and is now 600", p.stdout)
        self.assertEqual(stat.S_IMODE(os.stat(self.path(".env")).st_mode), 0o600)
        self.assertEqual(self.read(".env"), before)
        self.assertEqual(self.setup("check", "--only", "env").returncode, 0)
        self.assertIn("left as it is", self.setup("env", "init").stdout)
        self.assertNotIn(TOKEN, p.stdout + p.stderr)

    def test_it_appends_to_an_existing_gitignore_that_has_no_final_newline(self):
        self.write(".gitignore", "node_modules")
        self.setup("env", "init")
        self.assertEqual(self.read(".gitignore"), "node_modules\n.env\n")

    def test_the_example_has_an_empty_token_and_no_real_value(self):
        with open(os.path.join(ROOT, "skills", "setup", "env.example")) as f:
            self.assertEqual(envfile.parse(f.read()), {"NOTION_TOKEN": ""})


class NotionReadsDotenv(Case):
    def setUp(self):
        super().setUp()
        self.fake = FakeNotion(TOKEN)
        self.addCleanup(self.fake.close)
        self.env["NOTION_API_BASE"] = self.fake.url

    def test_with_the_token_only_in_dotenv_the_check_is_ok(self):
        self.dotenv()
        p = self.setup("check", "--only", "notion")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("ok   notion", p.stdout)
        self.assertEqual(self.fake.requests[0][3]["Authorization"], "Bearer " + TOKEN)

    def test_with_the_token_nowhere_the_fail_names_the_variable_and_dotenv(self):
        p = self.setup("check", "--only", "notion")
        self.assertEqual(p.returncode, 1)
        self.assertIn("FAIL notion", p.stdout)
        self.assertIn("NOTION_TOKEN", p.stdout)
        self.assertIn(".env", p.stdout)
        self.assertEqual(self.fake.requests, [])

    def test_a_real_variable_wins_over_dotenv(self):
        self.dotenv("NOTION_TOKEN=ntn_WRONGFROMFILE0123456\n")
        p = self.setup("check", "--only", "notion", env=dict(self.env, NOTION_TOKEN=TOKEN))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_reading_dotenv_never_puts_the_value_in_the_environment(self):
        self.dotenv()
        self.assertEqual(envfile.get("NOTION_TOKEN", self.path(".env")), TOKEN)
        envfile.load(self.path(".env"))
        self.assertNotIn("NOTION_TOKEN", os.environ)

    def test_the_value_is_in_no_output_json_or_saved_file_even_when_checks_fail(self):
        self.dotenv(mode=0o644)  # the env connector fails too
        self.fake.token = "ntn_SOMEOTHERTOKEN012345"
        self.fake.echo_token = True
        for args in (("check",), ("check", "--json", "--save"), ("check", "--only", "notion"), ("env", "init")):
            p = self.setup(*args)
            self.assertNotIn(TOKEN, p.stdout + p.stderr, args)
        git_dir = self.git("rev-parse", "--git-dir").stdout.strip()
        with open(os.path.join(self.dir, git_dir, "bstack", "setup.json")) as f:
            self.assertNotIn(TOKEN, f.read())


class SetupSkill(unittest.TestCase):
    def test_the_setup_skill_asks_first_then_runs_env_init(self):
        with open(os.path.join(ROOT, "skills", "setup", "SKILL.md")) as f:
            skill = f.read()
        self.assertIn("python3 scripts/setup.py env init", skill)
        self.assertRegex(skill, r"ask first with `AskUserQuestion`: \*\*Create or lock down .env\*\*")
        self.assertIn("Nobody has to run `chmod` by hand", skill)


class Permissions(Case):
    def test_the_agent_may_not_read_dotenv_and_apply_adds_the_rule(self):
        with open(os.path.join(ROOT, "skills", "setup", "permissions.json")) as f:
            self.assertIn("Read(./.env)", json.load(f)["deny"])
        p = self.setup("permissions", "apply")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        with open(self.path(".claude/settings.local.json")) as f:
            self.assertIn("Read(./.env)", json.load(f)["permissions"]["deny"])


if __name__ == "__main__":
    unittest.main()
