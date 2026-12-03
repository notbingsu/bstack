#!/usr/bin/env python3
"""The orchestrator's state machine, as one pure function. Library for roadmap.py.

plan(row, facts, ctx) -> one action. `row` is the item's derived status (gitstatus.derive_item), `facts` is evidence.facts.
The orchestrator runs the action, then asks again. It never has to work out where it is from prose.

action          meaning                                                              who acts
fix-roadmap     lint failed, or an item is out of order (a human reorders with /bstack:add-item)  human (stop)
finished        every item is done                                                   (stop)
blocked         Status: blocked in the file                                          human (stop)
wait-review     a PR is open                                                         human (stop)
start           todo: size it, then run start-item.sh                                orchestrator
resume          the item's branch is not checked out: run start-item.sh              script
build           spawn the builder (rework adds review comments, rebuild the findings)  agent
snapshot        record the files the build touched, its fingerprint and size gate    script
size-exceeded   over the line limit: split (the default) or block with a note        orchestrator
verify          spawn a fresh verifier                                               agent
seal            stamp and store the verification                                     script
block           three failed verifications in a row                                  orchestrator (stop)
open-pr         the verification matches the build                                   script
"""

STOP = {"fix-roadmap", "finished", "blocked", "wait-review", "block"}


def act(action, id_, why, run=None, **extra):
    out = {"action": action, "id": id_, "why": why, "run": run or [], "stop": action in STOP}
    out.update(extra)
    return out


def plan(row, f, ctx):
    """ctx: scripts (absolute path of run-roadmap/scripts), heading, notes, errors, reorder (an error is about the order)."""
    id_ = row["id"] if row else ""
    S = ctx["scripts"]
    sh = lambda name, *a: "bash %s/%s %s" % (S, name, " ".join(a)) if a else "bash %s/%s" % (S, name)
    rm = lambda *a: "python3 %s/roadmap.py %s" % (S, " ".join(a))

    if ctx.get("errors"):
        why = "ROADMAP.md does not lint"
        if ctx.get("reorder"):
            why += ". An item is out of order: ask the human to run /bstack:add-item to fix the order, because run-roadmap never reorders"
        return act("fix-roadmap", "", why, errors=ctx["errors"])
    if row is None:
        return act("finished", "", "every item is done")
    st = row["status"]
    if st == "blocked":
        return act("blocked", id_, "blocked: %s" % (ctx.get("notes") or "no reason recorded"))
    if st == "review":
        return act("wait-review", id_, "the PR is open and waits for a human", pr=row["pr"])
    if st == "todo":
        return act("start", id_, row["detail"] or "not started",
                   run=[sh("start-item.sh", id_)],
                   before="Size it first. If you expect over 500 changed lines excluding tests and Size ignore files, split it: %s. "
                          "Then start the first part." % rm("split", id_, '"<title>"', '"<done when>"', '"<title>"', '"<done when>"'))
    if st == "done":
        return act("finished", id_, "done")

    # st == "doing"
    if row["phase"] == "resume":
        return act("resume", id_, "the item's branch %s is not checked out" % row["branch"], run=[sh("start-item.sh", id_)])
    rework = row["phase"] == "rework"
    brief = {"item": id_, "heading": ctx.get("heading", ""), "base": "%s @ %s" % (row["base_branch"], row["base_sha"])}
    if rework and (f["current"] is None or f["opened"] is None or f["current"] == f["opened"]):
        return act("build", id_, "changes were requested on the PR and nothing has been rebuilt yet", spawn="bstack:builder",
                   feedback=rm("feedback", id_), brief=brief)
    if not f["report"]:
        return act("build", id_, "no build report yet", spawn="bstack:builder", brief=brief)
    if f["current"] is None or f["snapshot"] != f["current"] or f["size"] is None:
        why = "the build was not snapshotted" if f["snapshot"] is None else "the shipped files changed since the snapshot"
        return act("snapshot", id_, why, run=[sh("snapshot-build.sh", id_)])
    if f["size"] in ("FAIL", "ERROR"):
        return act("size-exceeded", id_, "the build is over the line limit (see .bstack/evidence/%s/size-gate.txt)" % id_,
                   default="split",
                   split=["git stash push -u -m \"bstack/%s oversized\"" % id_, "git switch <base branch>",
                          rm("split", id_, '"<title>"', '"<done when>"', '"<title>"', '"<done when>"'), sh("start-item.sh", "<first part id>")],
                   block=[rm("note", id_, '"size: <n> lines over the limit and no seam to split on: <why>. '
                                          'To accept it, run waive-size.sh %s \\"<reason>\\" then set status todo"' % id_),
                          rm("set", id_, "status", "blocked")],
                   rule="Split. Block only when splitting would add needless complexity, and say why in the note. Never waive.")
    if not f["verification"]:
        return act("verify", id_, "no verification yet", spawn="bstack:verifier", brief=dict(brief, evidence=".bstack/evidence/%s" % id_))
    if not f["sealed"]:
        return act("seal", id_, "the verifier finished; stamp the verification with the build it checked", run=[sh("seal-evidence.sh", id_)])
    if f["sealed"] != f["current"]:
        return act("verify", id_, "the verification is for an older build", spawn="bstack:verifier", brief=dict(brief, evidence=".bstack/evidence/%s" % id_))
    if f["verdict"] == "FAIL":
        if f["fail_rounds"] >= ctx.get("max_rounds", 3):
            return act("block", id_, "%d verifications in a row failed" % f["fail_rounds"],
                       run=[rm("note", id_, '"%d verification rounds failed; see .bstack/evidence/%s/verification.md"' % (f["fail_rounds"], id_)),
                            rm("set", id_, "status", "blocked")])
        return act("build", id_, "verification failed (round %d)" % f["fail_rounds"], spawn="bstack:builder",
                   findings=".bstack/evidence/%s/verification.md" % id_, brief=brief,
                   note="a fresh builder, with the original brief and these findings")
    return act("open-pr", id_, "the verification matches the build", run=[sh("open-pr.sh", id_)])
