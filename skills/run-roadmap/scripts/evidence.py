#!/usr/bin/env python3
"""Evidence for one item: what was built, what was verified, and whether the two still match. Library for roadmap.py.

Agents write evidence into .bstack/evidence/<id>/ in the working tree, because they cannot write under .git. Three stamps
in that folder tie the evidence to the code, each one a fingerprint of the build:

  build-fingerprint.txt     written by snapshot-build.sh: the build the verifier was shown
  verified-fingerprint.txt  written by seal-evidence.sh after the verifier, and only if the build did not change meanwhile
  opened-fingerprint.txt    written by open-pr.sh: the build the pull request holds

The fingerprint is a hash of the base commit, the content of every file in files.txt (the files that ship), and the build
report. It does not include HEAD, so committing the build to open the PR does not change it. Editing a shipped file, or
rebasing onto a new base, does. open-pr.sh refuses unless verified == current, so verification can never be stale.

Sealing copies the folder into the git object store as refs/bstack/evidence/<id>. That ref lives in the common git dir, so
every worktree of the clone sees it and removing a worktree does not lose it. It is local until you push it yourself.
"""
import hashlib
import os
import re
import subprocess

import gitstatus as gs

MAX_FAIL_ROUNDS = 3


def evd(id_):
    return ".bstack/evidence/%s" % id_


def report_path(id_):
    return ".bstack/reports/%s.md" % id_


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def base_sha():
    """Where this branch left the default branch. Without a default branch, HEAD."""
    ref = gs.default_ref()
    if ref:
        rc, out = gs.git("merge-base", "HEAD", ref)
        if rc == 0 and out:
            return out
    return gs.git("rev-parse", "HEAD")[1]


def shipped_files(id_):
    text = read(evd(id_) + "/files.txt")
    return None if text is None else sorted({l.strip() for l in text.splitlines() if l.strip()})


def blob_hashes(paths):
    """git's content hash of each existing file, in one call. A missing file maps to 'deleted'."""
    present = [p for p in paths if os.path.isfile(p)]
    out = {}
    if present:
        p = subprocess.run(["git", "hash-object", "--stdin-paths"], input="\n".join(present) + "\n", capture_output=True, text=True)
        out = dict(zip(present, p.stdout.split()))
    return {p: out.get(p, "deleted") for p in paths}


def fingerprint(id_):
    """None until a snapshot exists (no files.txt)."""
    files = shipped_files(id_)
    if files is None:
        return None
    rpt = report_path(id_)
    hashes = blob_hashes(files + [rpt])
    h = hashlib.sha1()
    h.update(("base %s\n" % base_sha()).encode())
    for f in files:
        h.update(("%s %s\n" % (f, hashes[f])).encode())
    h.update(("report %s\n" % hashes[rpt]).encode())
    return h.hexdigest()


def verdict(id_):
    text = read(evd(id_) + "/verification.md") or ""
    m = re.search(r"^Verdict:\s*(PASS|FAIL|INCONCLUSIVE)", text, re.M)
    return m.group(1) if m else None


def size_result(id_):
    """PASS, WAIVED or FAIL, as snapshot-build.sh recorded it, or None if it has not run."""
    text = read(evd(id_) + "/size-gate.txt") or ""
    m = re.search(r"^RESULT: (PASS|WAIVED|FAIL|ERROR)\s*$", text, re.M)
    return m.group(1) if m else None


def fail_rounds(id_):
    """Consecutive FAIL verdicts at the head of the sealed history. A PASS or INCONCLUSIVE ends the streak."""
    rc, out = gs.git("log", "refs/bstack/evidence/%s" % id_, "--format=%s")
    if rc != 0:
        return 0
    n = 0
    for subject in out.splitlines():
        if subject.endswith("verdict=FAIL"):
            n += 1
        else:
            break
    return n


def facts(id_):
    d = evd(id_)
    return {
        "report": os.path.isfile(report_path(id_)),
        "current": fingerprint(id_),
        "snapshot": read(d + "/build-fingerprint.txt"),
        "sealed": read(d + "/verified-fingerprint.txt"),
        "opened": read(d + "/opened-fingerprint.txt"),
        "size": size_result(id_),
        "verification": os.path.isfile(d + "/verification.md"),
        "verdict": verdict(id_),
        "fail_rounds": fail_rounds(id_),
    }


def stamp(id_, kind):
    """Write one stamp. Returns (ok, message). A stamp is only written for a build that matches the one before it."""
    d = evd(id_)
    cur = fingerprint(id_)
    if cur is None:
        return False, "no build snapshot for [%s]: run snapshot-build.sh first" % id_
    if kind == "build":
        pass
    elif kind == "verified":
        if read(d + "/build-fingerprint.txt") != cur:
            return False, "the build changed after it was snapshotted (a shipped file or the report differs). Snapshot and verify again"
    elif kind == "opened":
        if read(d + "/verified-fingerprint.txt") != cur:
            return False, "the build is not the one that was verified"
    else:
        return False, "unknown stamp %r" % kind
    os.makedirs(d, exist_ok=True)
    with open("%s/%s-fingerprint.txt" % (d, kind), "w") as f:
        f.write(cur + "\n")
    return True, cur


def fresh(id_):
    """(ok, message): is the sealed verification for exactly the build that is about to ship?"""
    d = evd(id_)
    cur = fingerprint(id_)
    if cur is None:
        return False, "no build snapshot for [%s]; run snapshot-build.sh" % id_
    sealed = read(d + "/verified-fingerprint.txt")
    if not sealed:
        return False, "verification of [%s] is not sealed; run seal-evidence.sh after the verifier" % id_
    if sealed != cur:
        return False, ("verification of [%s] is stale: the build changed after it was sealed (verified %s, now %s). "
                       "Snapshot the build and verify again" % (id_, sealed[:10], cur[:10]))
    return True, "verification matches the build (%s)" % cur[:10]
