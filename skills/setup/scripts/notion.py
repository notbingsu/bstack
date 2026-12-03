#!/usr/bin/env python3
"""The one way bstack talks to Notion: the official REST API, standard library only.

The token is read from NOTION_TOKEN (the environment, else .env in the project root, see envfile.py) and goes nowhere else: not into an argument, a file,
a message or an exception. NOTION_API_BASE replaces https://api.notion.com (tests point it at a local fake server).
A 429 is retried after the server's Retry-After, up to RETRIES times, then it fails closed. A Retry-After longer than MAX_WAIT
is not waited for: it fails at once and says how long Notion asked for.

usage: notion.py check token|database
  token     NOTION_TOKEN is set and Notion accepts it
  database  the database named by `- Notion database: <id>` in ROADMAP.md's Constraints can be read. Passes when no database is named yet.
exit: 0 ok, 1 not ok (one line on stderr says why and never holds the token), 2 bad usage
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import envfile

API_VERSION = "2025-09-03"
DEFAULT_BASE = "https://api.notion.com"
RETRIES = 3
MAX_WAIT = 30
TIMEOUT = 20


class NotionError(Exception):
    """The message is safe to print. `status` is the HTTP status, or None when Notion was never reached."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Client:
    def __init__(self, token=None, base=None, sleep=time.sleep):
        self.token = envfile.get("NOTION_TOKEN") if token is None else token
        if not self.token:
            raise NotionError("NOTION_TOKEN is not set")
        self.base = (base or os.environ.get("NOTION_API_BASE") or DEFAULT_BASE).rstrip("/")
        self.sleep = sleep

    def scrub(self, text):
        return text.replace(self.token, "<token>")

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": "Bearer " + self.token, "Notion-Version": API_VERSION, "Content-Type": "application/json"}
        for attempt in range(RETRIES + 1):
            req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                    return json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as e:
                if e.code != 429:
                    raise NotionError(self.scrub(describe(e)), e.code) from None
                wait = retry_after(e)
                if wait > MAX_WAIT or attempt == RETRIES:
                    raise NotionError("Notion is rate limiting this token (429)%s" % (
                        ": it asked for %gs, longer than the %ds this will wait" % (wait, MAX_WAIT) if wait > MAX_WAIT
                        else " and still did after %d retries" % RETRIES), 429) from None
                self.sleep(wait)
            except urllib.error.URLError as e:
                raise NotionError(self.scrub("cannot reach Notion at %s: %s" % (self.base, e.reason))) from None
            except (OSError, ValueError) as e:
                raise NotionError(self.scrub("bad answer from Notion at %s: %s" % (self.base, e))) from None

    def me(self):
        return self.request("GET", "/v1/users/me")

    def database(self, id_):
        return self.request("GET", "/v1/databases/" + urllib.parse.quote(id_, safe=""))


def retry_after(e):
    try:
        return max(0.0, float(e.headers.get("Retry-After", "1")))
    except ValueError:
        return 1.0


def describe(e):
    try:
        message = json.loads(e.read()).get("message", "")
    except (ValueError, AttributeError):
        message = ""
    return "Notion answered %d%s" % (e.code, ": " + message[:160] if message else "")


def database_id(roadmap="ROADMAP.md"):
    """The id on the `- Notion database: <id>` line in Constraints, or None."""
    try:
        with open(roadmap) as f:
            text = f.read()
    except OSError:
        return None
    m = re.search(r"^## Constraints[ \t]*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    d = re.search(r"^- Notion database:[ \t]*(\S+)", m.group(1), re.M) if m else None
    return d.group(1) if d else None


def main(argv):
    if len(argv) != 2 or argv[0] != "check" or argv[1] not in ("token", "database"):
        print(__doc__)
        return 2
    try:
        client = Client()
        if argv[1] == "token":
            client.me()
            print("ok: Notion accepts the token")
            return 0
        id_ = database_id()
        if not id_:
            print("ok: no database named in Constraints yet")
            return 0
        client.database(id_)
        print("ok: database %s is readable" % id_)
        return 0
    except NotionError as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
