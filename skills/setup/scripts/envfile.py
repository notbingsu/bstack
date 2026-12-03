#!/usr/bin/env python3
"""Read bstack's secrets from a `.env` file in the project root, and check that the file is safe to hold them. Standard library only.

A real environment variable wins over the file. The file is read by bstack's own scripts and is never exported, so the agent's
shell does not inherit it. Nothing in a value is expanded or run: `$HOME` and `$(cmd)` stay literal. No value is ever printed.

usage: envfile.py check   exit 0 when there is no .env, or it is untracked, git-ignored and not readable by group or others
                          exit 1 and one line per problem on stderr otherwise
       envfile.py init    create .env from ../env.example with mode 600 and add `.env` to the project's .gitignore. It never changes the
                          contents of an existing .env, and only tightens its mode to 600 when others can read it. Run twice, it changes nothing
"""
import os
import re
import subprocess
import sys

KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
EXAMPLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "env.example")


def unquote(v):
    if v[:1] in ("'", '"'):
        q, out, i = v[0], [], 1
        while i < len(v):
            if q == '"' and v[i] == "\\" and v[i + 1:i + 2] in ('"', "\\"):
                out.append(v[i + 1])
                i += 2
                continue
            if v[i] == q:
                return "".join(out)
            out.append(v[i])
            i += 1
        return v[1:]  # no closing quote: the rest of the line, literally
    return re.split(r"\s#", v, maxsplit=1)[0].strip()


def parse(text):
    """{KEY: value} from KEY=VALUE and export KEY=VALUE lines. Blank lines, # comments and malformed lines are skipped."""
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, eq, value = line.partition("=")
        if eq and not line.startswith("#") and KEY_RE.match(key.strip()):
            out[key.strip()] = unquote(value.strip())
    return out


def root():
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else os.getcwd()


def load(path=None):
    try:
        with open(path or os.path.join(root(), ".env")) as f:
            return parse(f.read())
    except OSError:
        return {}


def get(name, path=None):
    """The variable from the real environment, else from .env, else ''. An empty value counts as unset."""
    return os.environ.get(name) or load(path).get(name, "")


def problems(path=None):
    """What makes .env unsafe to hold secrets. Empty when it does not exist."""
    path = path or os.path.join(root(), ".env")
    if not os.path.exists(path):
        return []
    here = os.path.dirname(os.path.abspath(path))
    git = lambda *a: subprocess.run(["git", "-C", here] + list(a), capture_output=True, text=True).returncode
    out = []
    if git("rev-parse", "--git-dir") == 0:
        if git("ls-files", "--error-unmatch", ".env") == 0:
            out.append(".env is tracked by git, so its secrets are in history. Run `git rm --cached .env`, ignore it, and rotate every token in it")
        elif git("check-ignore", "-q", ".env") != 0:
            out.append(".env is not ignored by git, so one `git add -A` would commit it. Run `python3 %s init` or add `.env` to .gitignore"
                       % os.path.abspath(__file__))
    mode = os.stat(path).st_mode & 0o777
    if mode & 0o077:
        out.append(".env is readable by other users (mode %o). Run `chmod 600 .env`" % mode)
    return out


def init(r=None):
    r = r or root()
    env, ignore = os.path.join(r, ".env"), os.path.join(r, ".gitignore")
    if os.path.exists(env):
        mode = os.stat(env).st_mode & 0o777
        if mode & 0o077:
            os.chmod(env, 0o600)
            print(".env was mode %o and is now 600. Its contents are untouched" % mode)
        else:
            print(".env already exists, left as it is")
    else:
        with open(EXAMPLE) as f:
            text = f.read()
        with os.fdopen(os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(text)
        print("created .env (mode 600) from env.example: fill in the values, and never paste them into the chat")
    current = ""
    if os.path.exists(ignore):
        with open(ignore) as f:
            current = f.read()
    if any(l.strip() in (".env", "/.env") for l in current.splitlines()):
        print(".gitignore already ignores .env")
    else:
        with open(ignore, "a") as f:
            f.write(("" if not current or current.endswith("\n") else "\n") + ".env\n")
        print("added .env to .gitignore")
    return 0


def main(argv):
    if argv == ["init"]:
        return init()
    if argv == ["check"]:
        found = problems()
        for p in found:
            print(p, file=sys.stderr)
        if not found:
            print("ok: " + (".env is untracked, git-ignored and private" if os.path.exists(os.path.join(root(), ".env")) else "no .env"))
        return 1 if found else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
