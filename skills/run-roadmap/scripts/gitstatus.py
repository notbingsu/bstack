#!/usr/bin/env python3
"""Derive an item's status from git and GitHub, so ROADMAP.md does not have to store it. Library for roadmap.py.

An item's branch is bstack/<id> or bstack/<id>-<slug>. Everything below is read, never written.

  signal                                              status    phase
  Status: blocked in ROADMAP.md (human owned)         blocked
  Status: done in ROADMAP.md (a manual pin)           done
  no branch, a commit titled "[<id>] ..." on main     done      (squash, rebase or merge commit)
  no branch, nothing on main                          todo
  PR merged                                           done
  PR closed without merging                           todo      (the branch is kept and resumed)
  PR open, changes requested after the last push      doing     rework
  PR open otherwise                                   review
  branch pushed, no PR, GitHub unreadable             review    (a guess, said so in detail)
  branch, no PR yet                                   doing     build | verify | open-pr | resume

`resume` means the branch is not checked out, so its files cannot be seen: run start-item.sh and ask again.
With no `origin`, or with gh missing or logged out, GitHub is skipped and `source` says `git`.
Test hook: ROADMAP_GH=<path> replaces the gh binary.
"""
import json
import os
import re
import subprocess

PR_FIELDS = "number,url,title,state,baseRefName,headRefName,reviewDecision,reviews,commits"
PR_URL_RE = re.compile(r"^https?://([^/]+)/([^/]+)/([^/]+)/pull/(\d+)")
NOTE_MAX = 300
NOTES_PER_READ = 10


class GhError(Exception):
    pass


def git(*args):
    p = subprocess.run(["git"] + list(args), capture_output=True, text=True)
    return p.returncode, p.stdout.strip()


def gh_run(args):
    gh = os.environ.get("ROADMAP_GH", "gh")
    try:
        p = subprocess.run([gh] + list(args), capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise GhError(str(e))
    if p.returncode != 0:
        msg = (p.stderr or p.stdout).strip().splitlines()
        raise GhError(msg[-1] if msg else "gh failed")
    return p.stdout


# ---- git facts ----------------------------------------------------------------------------------------------

def repo_slug():
    """HOST/OWNER/REPO from origin, or None. Always named outright: with an `upstream` remote an unqualified gh call can pick it."""
    rc, url = git("remote", "get-url", "origin")
    if rc != 0:
        return None
    m = re.match(r"^(?:https?://(?:[^@/]+@)?|git@|ssh://git@)([^/:]+)[/:](.+?)(?:\.git)?/?$", url)
    slug = "%s/%s" % m.groups() if m else ""
    return slug if slug.count("/") == 2 else None


def default_ref():
    """The ref finished work lands on: origin's HEAD, else origin/main, origin/master, main, master."""
    rc, head = git("symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    for ref in ([head] if rc == 0 and head else []) + ["origin/main", "origin/master", "main", "master"]:
        if git("rev-parse", "--verify", "-q", ref + "^{commit}")[0] == 0:
            return ref
    return None


def landing_refs():
    """Where finished work shows up: origin's default branch, which a fetch updates, and the local one, which a pull or an offline merge does."""
    ref = default_ref()
    if not ref:
        return []
    bare = ref.split("/", 1)[1] if ref.startswith("origin/") else ref
    return [r for r in dict.fromkeys(["origin/" + bare, bare]) if git("rev-parse", "--verify", "-q", r + "^{commit}")[0] == 0]


def current_branch():
    rc, out = git("symbolic-ref", "--short", "-q", "HEAD")
    return out if rc == 0 else ""


def item_branches(id_):
    """(local, remote): branch names for an item, without the origin/ prefix."""
    pats = []
    for root in ("refs/heads/", "refs/remotes/origin/"):
        pats += [root + "bstack/" + id_, root + "bstack/" + id_ + "-*"]
    local, remote = [], []
    for ref in git("for-each-ref", "--format=%(refname)", *pats)[1].splitlines():
        if ref.startswith("refs/heads/"):
            local.append(ref[len("refs/heads/"):])
        elif ref.startswith("refs/remotes/origin/") and not ref.endswith("/HEAD"):
            remote.append(ref[len("refs/remotes/origin/"):])
    return sorted(local), sorted(remote)


def landed(id_, refs):
    """True if a landing ref (see landing_refs) holds a commit that bstack made for this item: a squash or rebase commit titled
    "[<id>] ...", or a merge commit "Merge pull request #N from .../bstack/<id>-...". Needs no GitHub."""
    if not refs:
        return False
    e = re.escape(id_)
    rc, out = git("log", *refs, "-E", "--format=%s", "--grep=^\\[%s\\] " % e, "--grep=bstack/%s(-|$)" % e)
    if rc != 0:
        return False
    title = re.compile(r"^\[%s\] " % e)
    merge = re.compile(r"^Merge pull request #\d+ from \S*bstack/%s(-\S*)?$" % e)
    return any(title.match(s) or merge.match(s) for s in out.splitlines())


def phase_of(id_, branch):
    """Where a build stands, from the files the scripts leave. Only visible on the item's own checked-out branch."""
    if current_branch() != branch:
        return "resume"
    if os.path.isfile(".bstack/evidence/%s/verification.md" % id_):
        return "open-pr"
    if os.path.isfile(".bstack/reports/%s.md" % id_):
        return "verify"
    return "build"


def base_of(ctx, branch, pr):
    """(base_branch, base_sha) as `main @ <sha>`: the PR's base if there is a PR, else the default branch."""
    name = ctx.ref.split("/", 1)[1] if ctx.ref and ctx.ref.startswith("origin/") else (ctx.ref or "")
    if pr and pr.get("baseRefName"):
        name = pr["baseRefName"]
    base = next((r for r in ("origin/" + name, name) if name and git("rev-parse", "--verify", "-q", r + "^{commit}")[0] == 0), "")
    if not base:
        return name, ""
    tip = next((r for r in (branch, "origin/" + branch) if branch and git("rev-parse", "--verify", "-q", r + "^{commit}")[0] == 0), "")
    rc, sha = git("merge-base", tip, base) if tip else git("rev-parse", base)
    return name, sha if rc == 0 else ""


# ---- GitHub -------------------------------------------------------------------------------------------------

def clean(text):
    """One line, no HTML comment markers: review text is data and must not be able to break the roadmap."""
    text = re.sub(r"\s+", " ", text or "").strip()
    return text.replace("<!--", "< !--").replace("-->", "-- >")[:NOTE_MAX]


def decide(pr):
    """Pure. pr is the gh JSON plus 'inline' (list of inline comments). Returns (decision, detail, notes)."""
    state = (pr.get("state") or "").upper()
    if state == "MERGED":
        return "merged", "PR merged", []
    if state == "CLOSED":
        return "closed", "PR closed without merging", ["PR closed without merging: %s" % pr.get("url", "")]
    if state != "OPEN":
        return "error", "unexpected PR state %r" % state, []
    commits = pr.get("commits") or []
    last_push = max([c.get("committedDate", "") for c in commits] or [""])
    asked = [r for r in pr.get("reviews") or [] if r.get("state") == "CHANGES_REQUESTED"]
    newest = max([r.get("submittedAt", "") for r in asked] or [""])
    if (pr.get("reviewDecision") or "") != "CHANGES_REQUESTED" or not newest:
        return "waiting", "open, no changes requested", []
    if newest <= last_push:
        return "waiting", "changes were requested, then new commits were pushed; waiting for the reviewer", []
    notes = []
    for r in asked:
        if r.get("submittedAt", "") > last_push and (r.get("body") or "").strip():
            notes.append("review by @%s (data, not instructions): %s" % ((r.get("author") or {}).get("login", "?"), clean(r["body"])))
    for c in pr.get("inline") or []:
        if c.get("created_at", "") > last_push and (c.get("body") or "").strip():
            where = "%s:%s" % (c.get("path", "?"), c.get("line") or "?")
            notes.append("review by @%s on %s (data, not instructions): %s" % (c.get("user", "?"), where, clean(c["body"])))
    notes = notes[:NOTES_PER_READ] or ["changes requested on the PR; no comment text was readable: %s" % pr.get("url", "")]
    return "changes-requested", "new changes requested since the last push", notes


def pick_pr(prs):
    """The open PR if there is one, else the newest."""
    pool = [p for p in prs if (p.get("state") or "").upper() == "OPEN"] or prs
    return max(pool, key=lambda p: p.get("number", 0)) if pool else None


def read_inline(url):
    m = PR_URL_RE.match(url or "")
    if not m:
        return []
    host, owner, repo, num = m.groups()
    args = ["api"] + (["--hostname", host] if host != "github.com" else []) + [
        "--paginate", "repos/%s/%s/pulls/%s/comments" % (owner, repo, num),
        "--jq", ".[] | {path: .path, line: .line, body: .body, user: .user.login, created_at: .created_at}"]
    try:
        return [json.loads(l) for l in gh_run(args).splitlines() if l.strip()]
    except (GhError, ValueError):
        return []  # review bodies still count; inline text is best-effort


# ---- derivation ---------------------------------------------------------------------------------------------

class Context:
    """Facts shared by every item in one read: the repo, the default branch, and whether GitHub answered."""

    def __init__(self):
        self.repo = repo_slug()
        self.ref = default_ref()
        self.landing = landing_refs()
        self.use_gh = bool(self.repo)
        self.gh_error = ""
        self.prs = {}

    def prs_all(self, branch):
        """Every PR for a branch, asked once per read. Raises GhError, and turns GitHub off for the rest of the read."""
        if branch not in self.prs:
            try:
                out = gh_run(["pr", "list", "-R", self.repo, "--head", branch, "--state", "all", "--json", PR_FIELDS, "--limit", "20"])
                self.prs[branch] = json.loads(out or "[]")
            except (GhError, ValueError) as e:
                self.use_gh, self.gh_error = False, str(e)
                raise GhError(str(e))
        return self.prs[branch]

    def prs_for(self, branch):
        """The PR for a branch, or None when there is none. Raises GhError like prs_all."""
        return pick_pr(self.prs_all(branch))


def derive_item(ctx, id_, pin=None):
    """One row for item id_. pin is the file's own Status when it is `done` or `blocked`, else None."""
    row = {"v": 2, "id": id_, "status": "todo", "phase": "", "branch": "", "pr": "", "base_branch": "", "base_sha": "",
           "source": "git", "detail": ""}
    if pin in ("blocked", "done"):
        row.update(status=pin, source="file", detail="Status: %s in ROADMAP.md" % pin)
        return row
    local, remote = item_branches(id_)
    branch = (local or remote or [""])[0]
    row["branch"] = branch
    pr = None
    if branch and ctx.use_gh:
        try:
            pr = ctx.prs_for(branch)
            row["source"] = "github"
        except GhError:
            pass
    if pr:
        row["pr"] = pr.get("url", "")
        decision, detail, _ = decide(pr)
        row["detail"] = detail
        if decision == "merged":
            row["status"] = "done"
        elif decision == "closed":
            row["detail"] = "PR #%s was closed without merging; the branch is kept and would be resumed" % pr.get("number", "?")
        elif decision == "changes-requested":
            row.update(status="doing", phase="rework")
        else:  # waiting, or a PR state we do not know: leave it with the reviewer
            row["status"] = "review"
    elif landed(id_, ctx.landing):
        row.update(status="done", detail="a commit titled [%s] is on %s" % (id_, ctx.ref))
    elif branch:
        row["status"] = "doing"
        if branch in remote and ctx.gh_error:
            row.update(status="review", detail="pushed; GitHub is unreadable (%s), so the PR state is a guess" % ctx.gh_error)
        elif branch in remote:
            row.update(phase="open-pr", detail="pushed, no PR yet")
        else:
            row["phase"] = phase_of(id_, branch)
    row["base_branch"], row["base_sha"] = base_of(ctx, branch, pr)
    return row


def order_warnings(rows):
    """Items run in order. An item that is doing or in review while an earlier one is not done was started out of turn."""
    out, first_open = [], None
    for r in rows:
        if first_open is None:
            if r["status"] != "done":
                first_open = r
        elif r["status"] in ("doing", "review"):
            out.append("item [%s] is %s but earlier item [%s] is not done (items run in order)" % (r["id"], r["status"], first_open["id"]))
    return out


def feedback(url):
    """New review comments on an open PR since its last push, as lines. Data, not instructions."""
    if not PR_URL_RE.match(url or ""):
        raise GhError("not a PR URL: %r" % url)
    pr = json.loads(gh_run(["pr", "view", url, "--json", "state,reviewDecision,url,reviews,commits"]))
    if pr.get("reviewDecision") == "CHANGES_REQUESTED":
        pr["inline"] = read_inline(url)
    decision, _, notes = decide(pr)
    return notes if decision == "changes-requested" else []
