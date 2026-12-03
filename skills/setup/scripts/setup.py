#!/usr/bin/env python3
"""Check the connections bstack needs. Read-only: it runs each connector's checks and reports.

Connectors are one JSON file each in ../connectors/. A connector is `available` (it has checks) or `planned`
(declared, not built; reported, never faked). It never reads or prints a secret: a connector that needs one lists
the environment variable NAME under "secrets", and only whether that variable is set is checked (secrets are checked first).
A check's argv may use {origin_repo} and {scripts} (this script's folder).

usage: setup.py check [--required] [--only ID] [--quiet] [--json] [--save]
  --required  only connectors marked required
  --only ID   only that connector. Its failure exits 1 even when it is optional
  --quiet     print only failures, and nothing when all is well
  --json      print one JSON object instead of the table
  --save      write the result to <git-dir>/bstack/setup.json (no secrets, no command output)
exit: 0 every required connector is ok, 1 one is not, 2 bad usage or a malformed connector file

usage: setup.py config get|set|unset <key> [value]
  Settings the human chose, in <git-dir>/bstack/config.json. Local, never committed. Keys:
  run_budget_usd   the dollar cap for one unattended run (run-unattended.sh passes it to `claude -p --max-budget-usd`).
                   It does not limit an interactive session. Unset means no cap was chosen.
  get prints the value, or nothing. exit 0 on success, 2 on a bad key or value.

usage: setup.py env init
  Secrets live in .env at the project root, read by bstack's scripts and never exported. init creates it from ../env.example with
  mode 600, never overwrites one, and adds `.env` to the project's .gitignore. The `env` connector checks it is untracked, ignored and private.
  A real environment variable wins over the file.

usage: setup.py permissions check|apply [--scope local|project]
  The Claude Code permission rules bstack's subagents need, listed in ../permissions.json. check prints the rules missing from
  <project>/.claude/settings.local.json (the default scope, just you) or settings.json (project, shared), and exits 1 if any are.
  apply adds them. It only adds: your other rules and settings are kept, a second run changes nothing, and a settings file that
  is not valid JSON is left alone. Rules are never added by anything but an explicit apply, which the setup skill runs only after the human says yes.
  exit: 0 nothing missing or applied, 1 check found missing rules, 2 bad usage or an unreadable settings file.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

import envfile

GROUPS = [("tools", "Tools"), ("project", "Project"), ("services", "Services"), ("integrations", "Integrations")]
TIMEOUT = 20
HERE = os.path.dirname(os.path.abspath(__file__))  # a check's argv may name this folder as {scripts}
KEYS = {"id", "name", "group", "status", "required", "purpose", "checks", "secrets"}


def redact(s):
    s = s.replace(os.path.expanduser("~"), "~")
    return re.sub(r"(gh[pousr]_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9_-]{8,}|ntn_[A-Za-z0-9]{8,}|secret_[A-Za-z0-9]{8,}|xox[a-z]-\S+|[Bb]earer\s+\S+)", "<redacted>", s)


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
    argv = [a.replace("{scripts}", HERE) for a in argv]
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
    # The secrets come first: a check that calls the service cannot say anything useful without its token.
    steps = [{"name": "%s is set" % var, "env": var,
              "fix": "Put %s=<value> in .env at the project root (`python3 %s/envfile.py init` creates it), or export it in your shell profile. "
                     "Never paste it into the chat." % (var, HERE)}
             for var in c.get("secrets", [])] + list(c.get("checks", []))
    for k in steps:
        if "env" in k:
            ok, why = bool(envfile.get(k["env"])), "not set"
        else:
            ok, why = run_check(k)
        results.append({"name": k["name"], "ok": ok, "why": "" if ok else why, "fix": "" if ok else k["fix"].replace("{scripts}", HERE)})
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


SCOPES = {"local": "settings.local.json", "project": "settings.json"}


def permission_rules():
    """The rules bstack's subagents need, from ../permissions.json. {plugin_root} becomes this plugin's absolute path."""
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.normpath(os.path.join(here, "..", "..", ".."))
    want = json.load(open(os.environ.get("BSTACK_PERMISSIONS_FILE") or os.path.join(here, "..", "permissions.json")))
    return {k: [r.replace("{plugin_root}", root) for r in want.get(k, [])] for k in ("allow", "deny")}


def run_permissions(args):
    """Add the rules in permissions.json to a Claude Code settings file. Additive only: it never removes or rewrites yours."""
    scope = "local"
    if len(args) == 3 and args[1] == "--scope":
        scope = args[2]
    if len(args) not in (1, 3) or args[0] not in ("check", "apply") or scope not in SCOPES:
        print("usage: setup.py permissions check|apply [--scope local|project]", file=sys.stderr); return 2
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode != 0:
        print("ERROR: not a git repo", file=sys.stderr); return 2
    path = os.path.join(top.stdout.strip(), ".claude", SCOPES[scope])
    try:
        rules = permission_rules()
        cur = json.load(open(path)) if os.path.exists(path) else {}
        perms = cur.setdefault("permissions", {}) if isinstance(cur, dict) else None
        if not isinstance(perms, dict) or any(not isinstance(perms.setdefault(k, []), list) for k in rules):
            raise ValueError("expected an object with permissions.allow and permissions.deny as lists")
    except (ValueError, OSError) as e:
        print("ERROR: %s was not changed: %s" % (path, e), file=sys.stderr); return 2
    missing = {k: [r for r in rules[k] if r not in perms[k]] for k in rules}
    if not any(missing.values()):
        print("ok: %s already has every bstack rule" % path); return 0
    for k in ("allow", "deny"):
        for r in missing[k]:
            print("%s %s: %s" % ("would add" if args[0] == "check" else "added", k, r))
    if args[0] == "check":
        print("missing from %s. Run `permissions apply --scope %s` to add them." % (path, scope)); return 1
    for k in rules:
        perms[k] += missing[k]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(cur, f, indent=2); f.write("\n")
    return 0


def main(argv):
    if argv[:1] == ["config"]:
        return run_config(argv[1:])
    if argv[:1] == ["permissions"]:
        return run_permissions(argv[1:])
    if argv == ["env", "init"]:
        return envfile.init()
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
    if only and any(r["status"] == "fail" for r in results.values()):
        ready = False  # asked for by name, so its failure counts even when it is optional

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
