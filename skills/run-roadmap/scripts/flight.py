#!/usr/bin/env python3
"""Checks that keep ROADMAP.md tied to the branches, pull requests and commits that carry its ids. Library for roadmap.py.

An item's id is how its status is found (see gitstatus.py), so a rename, a delete or a reorder can orphan work. An error when:
  a branch bstack/<id> or bstack/<id>-<slug>, local or on origin, has no item [<id>]
  an open or merged PR on an item's branch, or a "[<id>] ..." commit on the default branch, has another title than the item
  an id is reused: its title differs from the one it first had in a committed ROADMAP.md (reads git only)
  a todo item sits above one that is doing or review (a blocked item is neither)
`add` takes its next id past every id seen in those places, so the id of a deleted item is never handed out again.
"""
import os
import re
import subprocess

import gitstatus as gs

BRANCH_RE = re.compile(r"^bstack/([0-9]+(?:\.[0-9]+)*)(?:-.*)?$")
TITLE_RE = re.compile(r"^\[([0-9]+(?:\.[0-9]+)*)\] (.*?)(?: \(#\d+\))?$")
REORDER = "run /bstack:add-item to change the order (run-roadmap never reorders)"
GH_CHECKS = ["the PR title check", "the order check"]


def branches():
    """[(shown name, branch name, id)] for every item branch, local and on origin."""
    out = []
    for ref in gs.git("for-each-ref", "--format=%(refname)", "refs/heads/bstack/", "refs/remotes/origin/bstack/")[1].splitlines():
        remote = ref.startswith("refs/remotes/origin/")
        name = ref[len("refs/remotes/origin/"):] if remote else ref[len("refs/heads/"):]
        m = BRANCH_RE.match(name)
        if m:
            out.append((("origin/" if remote else "") + name, name, m.group(1)))
    return out


def landed_commits(refs):
    """[(id, title)] for every "[<id>] Title" commit on the landing refs. A squash merge's " (#N)" is not part of the title."""
    if not refs:
        return []
    rc, out = gs.git("log", *refs, "-E", "--format=%s", "--grep=^\\[[0-9.]+\\] ")
    return [m.groups() for m in map(TITLE_RE.match, out.splitlines() if rc == 0 else []) if m]


def blobs(shas):
    """The text of each blob, read through one `git cat-file --batch`."""
    if not shas:
        return []
    out = subprocess.run(["git", "cat-file", "--batch"], input=("\n".join(shas) + "\n").encode(), capture_output=True).stdout
    texts, i = [], 0
    while i < len(out):
        nl = out.index(b"\n", i)
        head = out[i:nl].split()
        if len(head) != 3:  # "<sha> missing"
            i = nl + 1
            continue
        start = nl + 1
        texts.append(out[start:start + int(head[2])].decode("utf-8", "replace"))
        i = start + int(head[2]) + 1
    return texts


def history(path, titles_of):
    """{id: the title it had in the oldest committed version of the roadmap that holds it}, from HEAD and every local and origin branch."""
    rc, top = gs.git("rev-parse", "--show-toplevel")
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(top)) if rc == 0 else ".."
    if rel.startswith(".."):
        return {}
    rc, out = gs.git("log", "-m", "--raw", "--no-abbrev", "--format=", "HEAD", "--branches", "--remotes=origin", "--", ":(top)" + rel)
    shas = [] if rc else [l.split()[3] for l in out.splitlines() if l.startswith(":") and len(l.split()) > 4]
    seen = {}
    for text in blobs([s for s in dict.fromkeys(shas) if s.strip("0")]):  # newest first, so the oldest title is written last
        seen.update(titles_of(text))
    return seen


class Facts:
    """What the checks read from git and GitHub, read once and shared by the before and after of an edit."""

    def __init__(self, path, titles_of):
        self.ctx = gs.Context()
        self.branches = branches()
        self.commits = landed_commits(self.ctx.landing)
        self.history = history(path, titles_of)

    def reserved(self):
        """Every id git has seen: in a committed roadmap, in a bstack branch name, or in a "[<id>]" commit on the default branch."""
        return set(self.history) | {b[2] for b in self.branches} | {c[0] for c in self.commits}


def check(items, rows, facts):
    """(errors, unread). items: [(id, title, line)] in file order, containers too. rows: derived status of the leaves, in order.
    errors are (line, message). unread names the checks GitHub was needed for and did not answer; their results are dropped."""
    errs = {}
    add = lambda line, msg: errs.setdefault(msg, line)
    by_id = {i: (t, n) for i, t, n in items}
    first = items[0][2] if items else 1
    for shown, _, id_ in facts.branches:
        if id_ not in by_id:
            add(first, "branch %s has no item [%s]: put the item back, or delete the branch if its work is finished or dropped" % (shown, id_))
    for id_, title in facts.commits:
        if id_ in by_id and title != by_id[id_][0]:
            add(by_id[id_][1], "item [%s] is titled %r but its commit on the default branch says %r" % (id_, by_id[id_][0], title))
    for id_, old in facts.history.items():
        if id_ in by_id and old != by_id[id_][0]:
            add(by_id[id_][1], "id [%s] is reused: it was %r in a committed ROADMAP.md. Put that title back and add the new item "
                               "with roadmap.py add, which gives it a fresh id" % (id_, old))
    ctx = facts.ctx
    for branch in sorted({b[1] for b in facts.branches if b[2] in by_id}):
        if not ctx.use_gh:
            break
        try:
            prs = ctx.prs_all(branch)
        except gs.GhError:
            break
        id_ = BRANCH_RE.match(branch).group(1)
        for p in prs:
            title = p.get("title")
            if title is None or (p.get("state") or "").upper() not in ("OPEN", "MERGED"):
                continue
            m = TITLE_RE.match(title)
            if (m.group(2) if m and m.group(1) == id_ else title) != by_id[id_][0]:
                add(by_id[id_][1], "item [%s] is titled %r but its %s PR #%s is titled %r"
                    % (id_, by_id[id_][0], p["state"].lower(), p.get("number", "?"), title))
    if ctx.gh_error:
        return sorted((n, m) for m, n in errs.items() if " PR #" not in m), GH_CHECKS
    todo = None
    for r in rows:
        if r["status"] == "todo" and todo is None:
            todo = r["id"]
        elif r["status"] in ("doing", "review") and todo is not None:
            add(by_id[r["id"]][1], "item [%s] is %s but an item above it is still todo: items run in order, so %s"
                % (r["id"], r["status"], REORDER))
    return sorted((n, m) for m, n in errs.items()), []
