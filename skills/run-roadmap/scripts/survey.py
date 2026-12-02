#!/usr/bin/env python3
"""Read-only survey of the repo in the current directory. Prints one JSON object of facts.

The initializer agent turns these facts into a ROADMAP.md with `roadmap.py init`. This script decides nothing.
It never prints a secret value: .env files are read for key NAMES only, and secret-looking files are never opened.

usage: survey.py
"""
import glob
import json
import os
import re
import subprocess
import sys

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox", "dist", "build", ".bstack",
             ".pytest_cache", ".ruff_cache", ".mypy_cache", "target", ".next"}
CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".rb", ".sh", ".swift", ".kt", ".c", ".cpp"}
INSTRUCTION_FILES = ["AGENTS.md", "CLAUDE.md", ".cursorrules", ".github/copilot-instructions.md"]
CI_FILES = [".gitlab-ci.yml", ".circleci/config.yml", "Jenkinsfile", ".travis.yml"]
ENV_EXAMPLE = re.compile(r"\.(example|sample|template|dist)$")
SECRET_FILE = re.compile(r"(^|/)(\.env[^/]*|[^/]*token[^/]*\.json|client_secret[^/]*\.json|[^/]*\.pem|[^/]*\.key|"
                         r"id_rsa[^/]*|credentials[^/]*|[^/]*\.p12|[^/]*\.pfx)$", re.I)

# package name -> kind of live effect it signals
PACKAGES = {
    "trading": ["moomoo", "futu", "ib_insync", "ibapi", "alpaca", "ccxt", "robin_stocks", "binance"],
    "payments": ["stripe", "paypalrestsdk", "braintree"],
    "messaging": ["telegram", "telethon", "slack_sdk", "slack-bolt", "discord", "twilio", "sendgrid", "tweepy"],
    "cloud": ["boto3", "azure", "google-cloud", "kubernetes", "docker", "paramiko", "fabric"],
    "calendar-or-google": ["google-api-python-client", "google-auth", "google-auth-oauthlib", "gspread"],
    "paid-api": ["openai", "anthropic", "cohere", "google-generativeai", "typesafe"],
    "browser": ["playwright", "selenium", "browser-harness", "pyppeteer", "puppeteer"],
}
ENV_PREFIX = [
    ("messaging", r"TELEGRAM|SLACK|DISCORD|TWILIO|SENDGRID"),
    ("payments", r"STRIPE|PAYPAL"),
    ("trading", r"MOOMOO|FUTU|ALPACA|BINANCE|IB_"),
    ("cloud", r"AWS|AZURE|GCP|GOOGLE_APPLICATION"),
    ("paid-api", r"OPENAI|ANTHROPIC|TEXT_MODEL|TYPESAFE|COHERE|GEMINI"),
]


def sh(*args):
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=20)
        return out.returncode, out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def read(path, limit=200_000):
    try:
        with open(path, errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def walk():
    seen = 0
    for root, dirs, files in os.walk("."):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            seen += 1
            if seen > 20000:
                return
            yield os.path.relpath(os.path.join(root, f), ".")


def main():
    facts = {"v": 1}
    is_repo = sh("git", "rev-parse", "--git-dir")[0] == 0
    files = list(walk())

    # ---- git
    git = {"is_repo": is_repo, "branch": None, "default_branch": None, "remote": None, "clean": None, "commits": 0}
    if is_repo:
        git["branch"] = sh("git", "symbolic-ref", "--short", "-q", "HEAD")[1] or None
        rc, ref = sh("git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
        git["default_branch"] = ref.split("/", 1)[1] if rc == 0 and "/" in ref else git["branch"]
        rc, url = sh("git", "remote", "get-url", "origin")
        if rc == 0:
            m = re.match(r"^(?:https?://(?:[^@/]+@)?|git@|ssh://git@)([^/:]+)[/:](.+?)(?:\.git)?$", url)
            git["remote"] = "%s/%s" % (m.group(1), m.group(2)) if m else "unparsed"
        git["clean"] = sh("git", "status", "--porcelain")[1] == ""
        rc, n = sh("git", "rev-list", "--count", "HEAD")
        git["commits"] = int(n) if rc == 0 and n.isdigit() else 0
    facts["git"] = git

    # ---- manifests and stack
    has = lambda p: os.path.exists(p)
    manifests = [p for p in ["pyproject.toml", "requirements.txt", "Pipfile", "package.json", "Cargo.toml", "go.mod"] if has(p)]
    manifests += sorted(glob.glob("requirements*.txt"))
    manifests = list(dict.fromkeys(manifests))
    text = {p: read(p) for p in manifests}
    stack = []
    venv = next((v for v in (".venv", "venv") if os.path.isdir(v + "/bin")), None)
    if has("pyproject.toml") or has("requirements.txt") or has("Pipfile"):
        stack.append("python (uv)" if has("uv.lock") else "python (poetry)" if has("poetry.lock") else "python")
    if has("package.json"):
        pm = "pnpm" if has("pnpm-lock.yaml") else "yarn" if has("yarn.lock") else "bun" if has("bun.lockb") or has("bun.lock") else "npm"
        stack.append("node (%s)" % pm)
    if has("Cargo.toml"):
        stack.append("rust (cargo)")
    if has("go.mod"):
        stack.append("go")
    facts["stack"] = stack

    # ---- instruction files and their rules
    instr = {"files": [], "commit_rules": [], "prohibitions": [], "checks": []}
    for f in INSTRUCTION_FILES:
        if not has(f):
            continue
        instr["files"].append(f)
        for line in read(f).splitlines():
            s = line.strip().lstrip("-*> ").strip()
            if re.search(r"\b(do not|don't|never)\b.*\b(commit|push)\b", s, re.I):
                instr["commit_rules"].append(s[:200])
            elif re.search(r"\bnever (launch|run|start|send|call|retry|print|read)\b", s, re.I):
                instr["prohibitions"].append(s[:200])
            m = re.match(r"^Checks?:\s*(.+)$", s, re.I)
            if m:
                parts = [re.sub(r"(?<=\S)\.$", "", c.strip()) for c in re.split(r",\s+(?=[a-z.])", m.group(1)) if c.strip()]
                instr["checks"] += [{"cmd": c, "source": f} for c in parts]
    instr["prohibitions"] = instr["prohibitions"][:10]
    facts["instructions"] = instr

    # ---- checks: the project's own list wins; otherwise infer test, lint, typecheck (never build or deploy)
    def tool(name, module=None):
        if venv and os.path.exists("%s/bin/%s" % (venv, name)):
            return "%s/bin/%s" % (venv, name) if module is None else "%s/bin/python -m %s" % (venv, module)
        return name if module is None else "python3 -m %s" % module

    def venvify(cmd):
        """`uv run X ...` can sync the environment and rewrite the lockfile. Use the venv's X directly."""
        m = re.match(r"^uv run (\S+)(.*)$", cmd)
        if m and venv and os.path.exists("%s/bin/%s" % (venv, m.group(1))):
            return "%s/bin/%s%s" % (venv, m.group(1), m.group(2))
        return cmd

    checks = [{"cmd": venvify(c["cmd"]), "source": c["source"]} for c in instr["checks"]]
    if not checks:
        py = text.get("pyproject.toml", "")
        if "[tool.pytest" in py or "pytest" in py.lower() or any(os.path.basename(p).startswith("test_") for p in files):
            checks.append({"cmd": tool("pytest", "pytest") + " -q", "source": "inferred"})
        if "[tool.ruff" in py or has("ruff.toml") or has(".ruff.toml"):
            checks.append({"cmd": tool("ruff") + " check .", "source": "inferred"})
        if "[tool.mypy" in py or has("mypy.ini"):
            checks.append({"cmd": tool("mypy") + " .", "source": "inferred"})
        if has("package.json"):
            try:
                scripts = json.loads(text["package.json"]).get("scripts", {})
            except ValueError:
                scripts = {}
            pm = (stack[[s.startswith("node") for s in stack].index(True)].split("(")[1].rstrip(")")) if any(s.startswith("node") for s in stack) else "npm"
            for key in ("test", "lint", "typecheck", "check"):
                if key in scripts and "no test specified" not in scripts[key]:
                    checks.append({"cmd": "npm test" if (pm == "npm" and key == "test") else "%s run %s" % (pm, key), "source": "package.json"})
        if has("Cargo.toml"):
            checks += [{"cmd": "cargo test", "source": "inferred"}, {"cmd": "cargo clippy", "source": "inferred"}]
        if has("go.mod"):
            checks += [{"cmd": "go test ./...", "source": "inferred"}, {"cmd": "go vet ./...", "source": "inferred"}]
        mk = read("Makefile")
        for key in ("test", "lint", "typecheck", "check"):
            if re.search(r"^%s:" % key, mk, re.M):
                checks.append({"cmd": "make " + key, "source": "Makefile"})
    facts["checks"] = checks

    # ---- CI
    ci = sorted(glob.glob(".github/workflows/*.y*ml")) + [f for f in CI_FILES if has(f)]
    facts["ci"] = ci

    # ---- secrets: names and paths only, never values
    env_files = [f for f in files if re.search(r"(^|/)\.env[^/]*$", f) and not ENV_EXAMPLE.search(f)]
    env_keys = []
    for f in env_files:
        for line in read(f, 20000).splitlines():
            m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
            if m:
                env_keys.append(m.group(1))
    secret_files = [f for f in files if SECRET_FILE.search(f) and not ENV_EXAMPLE.search(f)]
    ignored, tracked = {}, []
    if is_repo:
        for f in secret_files:
            ignored[f] = sh("git", "check-ignore", "-q", f)[0] == 0
            if sh("git", "ls-files", "--error-unmatch", f)[0] == 0:
                tracked.append(f)
    facts["secrets"] = {"files": secret_files, "env_keys": sorted(set(env_keys)), "ignored": ignored, "tracked": tracked}

    # ---- live-service signals
    live = []
    blob = "\n".join(text.values()).lower()
    for kind, names in PACKAGES.items():
        for n in names:
            if re.search(r"(^|[\"'\s,=<>~!\[/@._-])%s([\s\"'\[=<>~!,;/@._-]|$)" % re.escape(n.lower()), blob):
                live.append({"signal": n, "kind": kind})
    for k in sorted(set(env_keys)):
        for kind, pat in ENV_PREFIX:
            if re.search(pat, k.upper()):
                live.append({"signal": k, "kind": kind})
                break
    facts["live"] = live
    entry = re.findall(r"^\s*([A-Za-z0-9_.-]+)\s*=\s*\"[^\"]+:[^\"]+\"", text.get("pyproject.toml", "").split("[project.scripts]")[-1].split("\n[")[0], re.M) \
        if "[project.scripts]" in text.get("pyproject.toml", "") else []
    try:
        pkg = json.loads(text["package.json"]) if "package.json" in text else {}
        b = pkg.get("bin", {})
        entry += list(b) if isinstance(b, dict) else ([pkg["name"]] if b and "name" in pkg else [])
    except ValueError:
        pass
    facts["entrypoints"] = entry

    # ---- size, tests, docs
    sized = []
    for f in files:
        if os.path.splitext(f)[1] in CODE_EXT:
            sized.append((f, sum(1 for _ in open(f, errors="replace"))))
    sized.sort(key=lambda x: -x[1])
    test_files = [f for f in files if re.search(r"(^|/)(tests?|__tests__|specs?)/|\.(test|spec)\.[^/]*$|_test\.[^/]*$|(^|/)test_[^/]*$", f)]
    facts["code_files"] = len(sized)
    facts["largest_files"] = sized[:5]
    facts["tests"] = {"files": len(test_files)}
    facts["markdown_files"] = sum(1 for f in files if f.lower().endswith(".md"))

    # ---- goal source
    desc = ""
    m = re.search(r"^description\s*=\s*\"([^\"]+)\"", text.get("pyproject.toml", ""), re.M)
    if m:
        desc = m.group(1)
    elif "package.json" in text:
        try:
            desc = json.loads(text["package.json"]).get("description", "")
        except ValueError:
            pass
    if not desc:
        for f in ("README.md", "README.rst", "README"):
            if has(f):
                para = []
                for line in read(f, 6000).splitlines():
                    if line.startswith("#") or line.startswith("![") or line.startswith("<"):
                        continue
                    if line.strip():
                        para.append(line.strip())
                    elif para:
                        break
                desc = " ".join(para)
                break
    facts["description"] = re.sub(r"\s+", " ", desc)[:300]

    # ---- from scratch?
    facts["scratch"] = len(sized) == 0 and not manifests

    # ---- gaps, computed here so they are the same every time
    gaps = []
    if not is_repo:
        gaps.append("Not a git repo. bstack needs git for branches, diffs and PRs.")
    elif not git["remote"]:
        gaps.append("No `origin` remote. bstack needs one to push branches and open PRs.")
    if is_repo and git["clean"] is False:
        gaps.append("The working tree has uncommitted changes. Commit or stash them before the first item.")
    if not facts["scratch"] and not checks:
        gaps.append("No test, lint or type commands found. The verifier will report `not run` for tests until a `Check:` line is added.")
    if not facts["scratch"] and facts["tests"]["files"] == 0:
        gaps.append("No tests found.")
    if not facts["scratch"] and not ci:
        gaps.append("No CI config found, so every check is shown in full on each PR.")
    for f in secret_files:
        if is_repo and not ignored.get(f, True):
            gaps.append("`%s` looks like a secret and is NOT git-ignored." % f)
    for f in tracked:
        gaps.append("`%s` looks like a secret and is TRACKED by git." % f)
    facts["gaps"] = gaps
    print(json.dumps(facts, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
