"""The Notion client and `setup.py check --only notion`, against a local fake server. The token must never leak."""
import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # so `python3 -m unittest tests.test_notion_client` finds helpers
from fake_notion import FakeNotion  # noqa: E402
from helpers import ROOT, RepoCase, roadmap_text  # noqa: E402

SCRIPTS = os.path.join(ROOT, "skills", "setup", "scripts")
SETUP = os.path.join(SCRIPTS, "setup.py")
sys.path.insert(0, SCRIPTS)
import notion  # noqa: E402

TOKEN = "ntn_FAKETOKEN0123456789"
WITH_DB = roadmap_text(constraints="- Notion database: db-1\n")


class Case(RepoCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeNotion(TOKEN)
        self.addCleanup(self.fake.close)

    def check(self, *flags, token=TOKEN, base=None, roadmap=WITH_DB):
        if not os.path.isdir(self.dir):
            self.repo_setup(roadmap=roadmap)
        env = dict(self.env, NOTION_API_BASE=base or self.fake.url)
        env.pop("NOTION_TOKEN", None)
        if token is not None:
            env["NOTION_TOKEN"] = token
        return self.run_cmd(["python3", SETUP, "check", "--only", "notion"] + list(flags), env=env, check=False)

    def failed(self, p, *words):
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("FAIL notion", p.stdout)
        self.assertIn("fix:", p.stdout)
        for w in words:
            self.assertIn(w, p.stdout)


class Check(Case):
    def test_without_a_token_it_fails_naming_the_variable_and_never_calls_notion(self):
        p = self.check(token=None)
        self.failed(p, "NOTION_TOKEN is set: not set", "NOTION_TOKEN=<value> in .env")
        self.assertEqual(self.fake.requests, [])

    def test_an_accepted_token_and_a_readable_database_is_ok(self):
        p = self.check()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("ok   notion", p.stdout)
        self.assertNotIn("FAIL", p.stdout)
        self.assertEqual([r[2] for r in self.fake.requests], ["/v1/users/me", "/v1/databases/db-1"])

    def test_a_401_fails_with_a_fix_line(self):
        self.failed(self.check(token="ntn_WRONGTOKEN0123456789"), "Notion accepts the token", "401")

    def test_a_missing_database_fails_with_a_fix_line(self):
        self.fake.databases = set()
        self.failed(self.check(), "the roadmap database is readable", "404", "Notion database:")

    def test_with_no_database_named_only_the_token_is_checked(self):
        p = self.check(roadmap=roadmap_text())
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual([r[2] for r in self.fake.requests], ["/v1/users/me"])

    def test_a_server_that_cannot_be_reached_fails(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        self.failed(self.check(base="http://127.0.0.1:%d" % port), "cannot reach Notion")

    def test_a_429_that_never_clears_fails_closed_after_the_retries(self):
        self.fake.rate_limits = 99
        self.failed(self.check(), "429", "still did after %d retries" % notion.RETRIES)
        self.assertEqual(len(self.fake.requests), notion.RETRIES + 1)

    def test_other_connectors_still_exit_0_when_notion_is_not_set_up(self):
        self.repo_setup(roadmap=WITH_DB)
        env = dict(self.env)
        env.pop("NOTION_TOKEN", None)
        p = self.run_cmd(["python3", SETUP, "check", "--only", "python"], env=env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class TokenNeverLeaks(Case):
    def scenarios(self):
        yield "ok", lambda: None
        yield "401", lambda: setattr(self.fake, "token", "ntn_SOMEOTHERTOKEN012345")
        yield "401 that echoes the token", lambda: (setattr(self.fake, "token", "ntn_SOMEOTHERTOKEN012345"), setattr(self.fake, "echo_token", True))
        yield "429", lambda: setattr(self.fake, "rate_limits", 99)
        yield "missing database", lambda: setattr(self.fake, "databases", set())

    def test_it_is_in_no_output_json_or_saved_file(self):
        self.repo_setup(roadmap=WITH_DB)
        for name, arrange in self.scenarios():
            self.fake.token, self.fake.echo_token, self.fake.rate_limits, self.fake.databases = TOKEN, False, 0, {"db-1"}
            arrange()
            for flags in ((), ("--json", "--save")):
                p = self.check(*flags)
                self.assertNotIn(TOKEN, p.stdout + p.stderr, "%s %s leaked the token" % (name, flags))
        saved = self.git("rev-parse", "--git-dir").stdout.strip()
        with open(os.path.join(self.dir, saved, "bstack", "setup.json")) as f:
            self.assertNotIn(TOKEN, f.read())

    def test_the_client_scrubs_the_token_from_error_text(self):
        self.fake.token, self.fake.echo_token = "ntn_SOMEOTHERTOKEN012345", True
        with self.assertRaises(notion.NotionError) as cm:
            notion.Client(TOKEN, self.fake.url).me()
        self.assertNotIn(TOKEN, str(cm.exception))
        self.assertIn("<token>", str(cm.exception))


class ClientRequests(Case):
    def test_every_request_is_versioned_and_authenticated(self):
        notion.Client(TOKEN, self.fake.url).me()
        _, method, path, headers = self.fake.requests[0]
        self.assertEqual((method, path), ("GET", "/v1/users/me"))
        self.assertEqual(headers["Notion-Version"], notion.API_VERSION)
        self.assertEqual(headers["Authorization"], "Bearer " + TOKEN)

    def test_a_database_id_cannot_change_the_path(self):
        with self.assertRaises(notion.NotionError):
            notion.Client(TOKEN, self.fake.url).database("a/b?x=1")
        self.assertEqual(self.fake.requests[0][2], "/v1/databases/a%2Fb%3Fx%3D1")

    def test_a_429_is_retried_after_the_servers_retry_after_then_succeeds(self):
        self.fake.rate_limits, self.fake.retry_after = 2, "2"
        slept = []
        self.assertEqual(notion.Client(TOKEN, self.fake.url, sleep=slept.append).me()["object"], "user")
        self.assertEqual(slept, [2.0, 2.0])
        self.assertEqual(len(self.fake.requests), 3)

    def test_it_waits_for_real_between_retries(self):
        self.fake.rate_limits, self.fake.retry_after = 1, "1"
        notion.Client(TOKEN, self.fake.url).me()
        t = [r[0] for r in self.fake.requests]
        self.assertGreaterEqual(t[1] - t[0], 0.9)

    def test_a_429_that_never_clears_raises_after_the_retries(self):
        self.fake.rate_limits = 99
        slept = []
        with self.assertRaises(notion.NotionError) as cm:
            notion.Client(TOKEN, self.fake.url, sleep=slept.append).me()
        self.assertEqual(cm.exception.status, 429)
        self.assertEqual(len(slept), notion.RETRIES)
        self.assertEqual(len(self.fake.requests), notion.RETRIES + 1)

    def test_a_retry_after_longer_than_the_cap_fails_at_once(self):
        self.fake.rate_limits, self.fake.retry_after = 99, "3600"
        slept = []
        with self.assertRaises(notion.NotionError) as cm:
            notion.Client(TOKEN, self.fake.url, sleep=slept.append).me()
        self.assertIn("3600", str(cm.exception))
        self.assertEqual((slept, len(self.fake.requests)), ([], 1))

    def test_no_token_is_an_error_before_any_request(self):
        with self.assertRaises(notion.NotionError):
            notion.Client("", self.fake.url)
        self.assertEqual(self.fake.requests, [])

    def test_the_database_line_is_read_from_constraints_only(self):
        self.repo_setup(roadmap=roadmap_text(constraints="- Notion database: abc-123\n").replace(
            "## Parked\n", "## Parked\n- Notion database: not-this-one\n"))
        self.assertEqual(notion.database_id(self.path("ROADMAP.md")), "abc-123")
        self.assertIsNone(notion.database_id(self.path("missing.md")))
        self.assertIsNone(notion.database_id(self.path("README.txt")))


if __name__ == "__main__":
    unittest.main()
