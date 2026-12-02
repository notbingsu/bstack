#!/usr/bin/env python3
"""Check the connections bstack needs. Read-only: it runs each connector's checks and reports.

Connectors are one JSON file each in ../connectors/. A connector is `available` (it has checks) or `planned`
(declared, not built; reported, never faked). It never reads or prints a secret: a connector that needs one lists
the environment variable NAME under "secrets", and only whether that variable is set is checked.

usage: setup.py check [--required] [--only ID] [--quiet] [--json] [--save]
  --required  only connectors marked required
  --only ID   only that connector
  --quiet     print only failures, and nothing when all is well
  --json      print one JSON object instead of the table
  --save      write the result to <git-dir>/bstack/setup.json (no secrets, no command output)
exit: 0 every required connector is ok, 1 one is not, 2 bad usage or a malformed connector file

usage: setup.py config get|set|unset <key> [value]
  Settings the human chose, in <git-dir>/bstack/config.json. Local, never committed. Keys:
  run_budget_usd   the dollar cap for one unattended run (run-unattended.sh passes it to `claude -p --max-budget-usd`).
                   It does not limit an interactive session. Unset means no cap was chosen.
  get prints the value, or nothing. exit 0 on success, 2 on a bad key or value.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

GROUPS = [("tools", "Tools"), ("project", "Project"), ("services", "Services"), ("integrations", "Integrations")]
TIMEOUT = 20
KEYS = {"id", "name", "group", "status", "required", "purpose", "checks", "secrets"}


def redact(s):
    s = s.replace(os.path.expanduser("~"), "~")
    return re.sub(r"(gh[pousr]_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9_-]{8,}|xox[a-z]-\S+|[Bb]earer\s+\S+)", "<redacted>", s)


def first_line(s):
    for line in s.splitlines():
        if line.strip():
            return redact(line.strip())[:140]
    return ""


def load(directory):
    out, errors = [], []
    for path in sorted(glob.glob(os.path.join(directory, "*.json"))):
        name = os.path.basename(path)
        try:
            c = json.load(open(path))
        except ValueError as e:
            errors.append("%s: not valid JSON (%s)" % (name, e)); continue
        if not isinstance(c, dict) or not {"id", "name", "group", "status", "required", "purpose"} <= set(c):
            errors.append("%s: needs id, name, group, status, required, purpose" % name); continue
        if set(c) - KEYS:
            errors.append("%s: unknown keys %s" % (name, sorted(set(c) - KEYS))); continue
        if c["status"] not in ("available", "planned") or c["group"] not in dict(GROUPS):
            errors.append("%s: status must be available|planned and group one of %s" % (name, [g for g, _ in GROUPS])); continue
        if c["status"] == "available" and not (c.get("checks") or c.get("secrets")):
            errors.append("%s: an available connector needs checks or secrets; mark it planned until it has them" % name); continue
        if c["id"] != name[:-5]:
            errors.append("%s: id must match the file name" % name); continue
        for k in c.get("checks", []):
            if not (isinstance(k.get("run"), list) and k["run"] and k.get("name") and k.get("fix")):
                errors.append("%s: every check needs name, run (an argv list) and fix" % name); break
        out.append(c)
    return out, errors


def origin_repo():
    """origin as HOST/OWNER/REPO, or None. gh needs this named: with an `upstream` remote it would pick that one."""
    p = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
    m = re.match(r"^(?:https?://(?:[^@/]+@)?|git@|ssh://git@)([^/:]+)[/:](.+?)(?:\.git)?/?$", p.stdout.strip()) if p.returncode == 0 else None
    return "%s/%s" % (m.group(1), m.group(2)) if m else None


def run_check(k):
    argv = k["run"]
    if any("{origin_repo}" in a for a in argv):
        repo = origin_repo()
        if not repo:
            return False, "origin remote is not set or not a recognizable URL"
        argv = [a.replace("{origin_repo}", repo) for a in argv]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT)
    except FileNotFoundError:
        return False, "%s not found" % argv[0]
    except subprocess.TimeoutExpired:
        return False, "timed out after %ds" % TIMEOUT
    if p.returncode != 0:
        return False, first_line(p.stderr + "\n" + p.stdout) or "exit %d" % p.returncode
    if "match" in k and not re.search(k["match"], p.stdout.strip(), re.M):
        return False, "unexpected result: " + (first_line(p.stdout) or "empty")
    return True, ""


def check(c):
    """Run a connector's checks in order and stop at the first failure, since later ones depend on it."""
    if c["status"] == "planned":
        return {"status": "planned", "checks": []}
    results = []
    steps = list(c.get("checks", []))
    for var in c.get("secrets", []):
        steps.append({"name": "%s is set" % var, "env": var,
                      "fix": "Export %s in your shell profile and restart. Never paste it into the chat or a file." % var})
    for k in steps:
        if "env" in k:
            ok, why = bool(os.environ.get(k["env"])), "not set"
        else:
            ok, why = run_check(k)
        results.append({"name": k["name"], "ok": ok, "why": "" if ok else why, "fix": "" if ok else k["fix"]})
        if not ok:
            break
    return {"status": "ok" if all(r["ok"] for r in results) else "fail", "checks": results}


SETTINGS = {"run_budget_usd": "a positive number of US dollars"}


def config_path():
    p = subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True, text=True)
    return os.path.join(p.stdout.strip(), "bstack", "config.json") if p.returncode == 0 else None


def run_config(args):
    if len(args) < 2 or args[0] not in ("get", "set", "unset") or (args[0] == "set") != (len(args) == 3) or len(args) > 3:
        print("usage: setup.py config get|set|unset <key> [value]", file=sys.stderr); return 2
    verb, key = args[0], args[1]
    if key not in SETTINGS:
        print("ERROR: unknown setting %r. Known: %s" % (key, ", ".join(SETTINGS)), file=sys.stderr); return 2
    path = config_path()
    if not path:
        print("ERROR: not a git repo", file=sys.stderr); return 2
    try:
        cfg = json.load(open(path)) if os.path.exists(path) else {}
    except ValueError:
        cfg = {}
    if verb == "get":
        if key in cfg:
            print(cfg[key])
        return 0
    if verb == "set":
        try:
            v = float(args[2])
        except ValueError:
            v = -1
        if not (v > 0) or v != v or v == float("inf"):
            print("ERROR: %s must be %s, not %r" % (key, SETTINGS[key], args[2]), file=sys.stderr); return 2
        cfg[key] = int(v) if v == int(v) else round(v, 2)
    else:
        cfg.pop(key, None)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(cfg, f, indent=2)
    print("%s %s%s" % ("set" if verb == "set" else "unset", key, " = %s" % cfg[key] if verb == "set" else ""))
    return 0


def main(argv):
    if argv[:1] == ["config"]:
        return run_config(argv[1:])
    if not argv or argv[0] != "check":
        print(__doc__); return 2
    flags = {"required": False, "quiet": False, "json": False, "save": False}
    only, i = None, 1
    while i < len(argv):
        a = argv[i]
        if a in ("--required", "--quiet", "--json", "--save"):
            flags[a[2:]] = True
        elif a == "--only" and i + 1 < len(argv):
            only = argv[i + 1]; i += 1
        else:
            print("ERROR: bad argument %r" % a, file=sys.stderr); return 2
        i += 1
    directory = os.environ.get("BSTACK_CONNECTORS_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "connectors")
    connectors, errors = load(directory)
    for e in errors:
        print("ERROR: " + e, file=sys.stderr)
    if errors:
        return 2
    if only and only not in [c["id"] for c in connectors]:
        print("ERROR: no connector %r. Known: %s" % (only, ", ".join(c["id"] for c in connectors)), file=sys.stderr); return 2
    chosen = [c for c in connectors if (not only or c["id"] == only) and (not flags["required"] or c["required"])]
    results = {c["id"]: dict(check(c), name=c["name"], group=c["group"], required=c["required"], purpose=c["purpose"]) for c in chosen}
    ready = all(r["status"] == "ok" for r in results.values() if r["required"])

    if flags["json"]:
        print(json.dumps({"ready": ready, "connectors": results}, indent=2))
    else:
        for group, label in GROUPS:
            rows = [(cid, r) for cid, r in results.items() if r["group"] == group]
            if not rows or (flags["quiet"] and all(r["status"] != "fail" for _, r in rows)):
                continue
            print(label)
            for cid, r in rows:
                if flags["quiet"] and r["status"] != "fail":
                    continue
                mark = {"ok": "ok  ", "fail": "FAIL", "planned": "--  "}[r["status"]]
                tail = {"ok": "", "planned": "planned, not built yet", "fail": ""}[r["status"]]
                print("  %s %-8s %s%s" % (mark, cid, r["name"], "  " + tail if tail else ""))
                for k in r["checks"]:
                    if not k["ok"]:
                        print("       x %s: %s" % (k["name"], k["why"]))
                        print("         fix: %s" % k["fix"])
        if not flags["quiet"]:
            print("\n%s" % ("Ready: every required connection works." if ready else "Not ready: fix the FAIL lines above, then run this again."))
        elif not ready:
            print("\nNot ready. Type /bstack:setup.")

    if flags["save"]:
        if subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True).returncode != 0:
            print("not saved: not a git repo", file=sys.stderr)
        else:
            gd = subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True, text=True).stdout.strip()
            os.makedirs(os.path.join(gd, "bstack"), exist_ok=True)
            slim = {cid: {"status": r["status"], "checks": [{"name": k["name"], "ok": k["ok"]} for k in r["checks"]]} for cid, r in results.items()}
            with open(os.path.join(gd, "bstack", "setup.json"), "w") as f:
                json.dump({"v": 1, "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "ready": ready, "connectors": slim}, f, indent=2)
            print("saved %s/bstack/setup.json" % gd, file=sys.stderr)
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
