"""Shared fixtures: scratch git repos with a local bare `origin`, and a stub `gh` driven by a JSON file.

Run all tests from the plugin root:  python3 -m unittest discover -s tests
Nothing here touches the network, your git config, or any repo but the temp ones it makes.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = os.path.join(ROOT, "skills", "run-roadmap", "scripts")
VERIFY = os.path.join(ROOT, "skills", "verify", "scripts")
ROADMAP_PY = os.path.join(RUN, "roadmap.py")
FAKE_URL = "https://github.com/acme/widgets.git"

GH_STUB = r'''#!/usr/bin/env python3
"""Stub gh. State is in $GH_STUB_STATE (JSON): {"prs": {branch: [pr, ...]}, "inline": [...], "fail": bool}. Every call is logged."""
import json, os, sys
path = os.environ["GH_STUB_STATE"]
state = json.load(open(path))
args = sys.argv[1:]
with open(path + ".calls", "a") as f:
    f.write(json.dumps(args) + "\n")
def val(flag):
    return args[args.index(flag) + 1] if flag in args else ""
if state.get("fail"):
    print("HTTP 401: bad credentials", file=sys.stderr); sys.exit(1)
def save(): json.dump(state, open(path, "w"))
if args[:2] == ["pr", "list"]:
    prs = state["prs"].get(val("--head"), [])
    if val("--state") == "open":
        prs = [p for p in prs if p["state"] == "OPEN"]
    if "-q" in args:
        print(prs[0]["url"] if prs else "")
    else:
        print(json.dumps(prs))
elif args[:2] == ["pr", "create"]:
    head = val("--head"); n = 1 + sum(len(v) for v in state["prs"].values())
    state["prs"].setdefault(head, []).append({"number": n, "url": "https://github.com/acme/widgets/pull/%d" % n, "state": "OPEN",
        "baseRefName": val("--base") or "main", "headRefName": head, "reviewDecision": "", "reviews": [], "commits": []})
    save()
elif args[:2] == ["pr", "edit"]:
    pass
elif args[:2] == ["pr", "view"]:
    for prs in state["prs"].values():
        for p in prs:
            if p["url"] == args[2]:
                print(json.dumps(p)); sys.exit(0)
    sys.exit(1)
elif args[:1] == ["api"]:
    for c in state.get("inline", []):
        print(json.dumps(c))
elif args[:2] == ["auth", "status"]:
    pass
else:
    print("stub gh: unhandled %r" % args, file=sys.stderr); sys.exit(1)
'''


def pr(number, state="OPEN", branch="", base="main", decision="", reviews=None, commits=None):
    return {"number": number, "url": "https://github.com/acme/widgets/pull/%d" % number, "state": state, "baseRefName": base,
            "headRefName": branch, "reviewDecision": decision, "reviews": reviews or [], "commits": commits or []}


def roadmap_text(items="", constraints=""):
    return ("# Roadmap\n\n## Goal\n\nA test project.\n\n## Constraints\n\n- Review: human\n%s\n## Items\n\n%s\n## Inbox\n\n## Parked\n"
            % (constraints + ("\n" if constraints else ""), items))


def item(id_, title, extra=""):
    return "### [%s] %s\n- Done when: it works\n%s\n" % (id_, title, extra)


class RepoCase(unittest.TestCase):
    """A scratch repo on `main` with a commit, a bare origin that has main, and a stub gh. Subclasses call self.repo_setup()."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bstack-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.dir = os.path.join(self.tmp, "repo")
        self.bare = os.path.join(self.tmp, "origin.git")
        self.state = os.path.join(self.tmp, "gh-state.json")
        self.gh = os.path.join(self.tmp, "gh")
        with open(self.gh, "w") as f:
            f.write(GH_STUB)
        os.chmod(self.gh, 0o755)
        self.set_gh({"prs": {}})
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", ROADMAP_GH=self.gh, GH_STUB_STATE=self.state,
                        PATH=self.tmp + os.pathsep + os.environ["PATH"])
        self.env.pop("BASE_BRANCH", None)

    # -- setup --
    def repo_setup(self, with_origin=True, roadmap=None):
        os.makedirs(self.dir)
        self.git("init", "-q", "-b", "main")
        self.write("README.txt", "hi\n")
        if roadmap is not None:
            self.write("ROADMAP.md", roadmap)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")
        if with_origin:
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.bare], check=True, env=self.env)
            self.git("remote", "add", "origin", FAKE_URL)
            self.git("remote", "set-url", "--push", "origin", self.bare)  # the fetch URL stays the fake GitHub one, pushes go to the bare repo
            self.git("push", "-q", "-u", "origin", "main")
            self.git("remote", "set-head", "origin", "main")

    def set_gh(self, state):
        with open(self.state, "w") as f:
            json.dump(state, f)

    def gh_state(self):
        with open(self.state) as f:
            return json.load(f)

    def gh_calls(self):
        p = self.state + ".calls"
        if not os.path.exists(p):
            return []
        with open(p) as f:
            return [json.loads(l) for l in f]

    # -- actions --
    def path(self, name):
        return os.path.join(self.dir, name)

    def write(self, name, text):
        os.makedirs(os.path.dirname(self.path(name)), exist_ok=True)
        with open(self.path(name), "w") as f:
            f.write(text)

    def read(self, name):
        with open(self.path(name)) as f:
            return f.read()

    def run_cmd(self, argv, check=True, env=None, cwd=None):
        p = subprocess.run(argv, cwd=cwd or self.dir, capture_output=True, text=True, env=env or self.env)
        if check and p.returncode != 0:
            raise AssertionError("%s failed (%d):\n%s%s" % (argv, p.returncode, p.stdout, p.stderr))
        return p

    def git(self, *args, check=True):
        return self.run_cmd(["git"] + list(args), check=check)

    def head(self, ref="HEAD"):
        return self.git("rev-parse", ref).stdout.strip()

    def commit_file(self, name, text, msg):
        self.write(name, text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def rm(self, *args, check=False, roadmap_gh=None, cwd=None):
        env = dict(self.env)
        if roadmap_gh is not None:
            env["ROADMAP_GH"] = roadmap_gh
        return self.run_cmd(["python3", ROADMAP_PY] + list(args), check=check, env=env, cwd=cwd)

    def status(self, **kw):
        """{id: row} from `roadmap.py status`."""
        p = self.rm("status", check=True, **kw)
        return {r["id"]: r for r in (json.loads(l) for l in p.stdout.splitlines() if l.strip())}

    def script(self, name, *args, check=False, cwd=None):
        d = VERIFY if name.startswith("check-") else RUN
        return self.run_cmd(["bash", os.path.join(d, name)] + list(args), check=check, cwd=cwd)
