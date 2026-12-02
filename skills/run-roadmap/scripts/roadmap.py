#!/usr/bin/env python3
"""Lint and edit ROADMAP.md. The only way agents change an item's Status, Base, PR or Notes.

usage: roadmap.py [--file ROADMAP.md] <command>
  lint                       check the whole file; exit 1 on any error
  next                       print the first item that is not done: <id> TAB <status> TAB <title>
  get  <id> <field>          print one field's value, or the heading `[id] Title` for field `heading`
  set  <id> <field> <value>  set a single-line field; Status moves are validated
  note <id> <text>           append a line to Notes
  split <id> <title> <done-when> <title> <done-when> ...
                             turn an unstarted item into a container with 2+ parts, [id.1], [id.2] ...
  init --goal TEXT [--stack TEXT] [--check CMD]... [--size-ignore PATTERN]... [--never-run TEXT]... [--never-read TEXT]...
       [--override TEXT]... [--note TEXT]... [--inbox TEXT]...
                             create ROADMAP.md from the template for a new project; refuses if one exists
  size-ignore                print the patterns on the `Size ignore:` lines of Constraints, one per line
  sync [--dry-run]           read each review item's PR with gh, print one JSON line per item, and apply:
                               merged -> done | closed unmerged -> todo | new changes requested -> todo + comments in Notes

Fields: status why done-when verify base pr notes.
Exit: 0 ok, 1 lint or rule failure, 2 usage, 3 sync could not read a PR (the rest were still applied).
Test hook: ROADMAP_GH=<path> replaces the gh binary.
"""
import json
import os
import re
import subprocess
import sys

SECTIONS = ["Goal", "Constraints", "Items", "Inbox", "Parked"]
FIELDS = ["Status", "Why", "Done when", "Verify", "Base", "PR", "Notes"]
STATUSES = ["todo", "doing", "review", "done", "blocked"]
MOVES = {
    "todo": {"doing", "blocked"},
    "doing": {"review", "blocked", "todo"},
    "review": {"done", "todo", "blocked"},
    "blocked": {"todo"},
    "done": set(),
}
ID_RE = re.compile(r"^[0-9]+(\.[0-9]+)*$")
HEAD_RE = re.compile(r"^### \[([^\]]*)\] (.*)$")
FIELD_RE = re.compile(r"^- ([^:]+):[ \t]?(.*)$")
COMMENT_RE = re.compile(r"<!--.*?-->")


class Item:
    def __init__(self, id_, title, start):
        self.id, self.title, self.start = id_, title, start
        self.fields = {}  # name -> [first_line, end_line_exclusive, first_line_value]

    def value(self, lines, name):
        """Field value with comments stripped, continuation lines included."""
        if name not in self.fields:
            return ""
        a, b, first = self.fields[name]
        text = " ".join([first] + [l.strip() for l in lines[a + 1:b]])
        return COMMENT_RE.sub("", text).strip()


def comment_mask(lines):
    """True for lines inside a multi-line HTML comment. Those are never parsed."""
    mask, inside = [], False
    for line in lines:
        if inside:
            mask.append(True)
            if "-->" in line:
                inside = False
            continue
        mask.append(False)
        if "<!--" in line and "-->" not in line.split("<!--", 1)[1]:
            inside = True
    return mask


def parse(text):
    lines = text.split("\n")
    mask = comment_mask(lines)
    errors, sections, items = [], [], []
    for i, line in enumerate(lines):
        if mask[i]:
            continue
        m = re.match(r"^## (.*?)\s*$", line)
        if m:
            sections.append((m.group(1), i))
    names = [s[0] for s in sections]
    if names != SECTIONS:
        errors.append((1, "sections must be exactly, in order: " + ", ".join("## " + s for s in SECTIONS)
                       + ". Found: " + (", ".join("## " + n for n in names) or "none")))
    span = {n: (i, sections[k + 1][1] if k + 1 < len(sections) else len(lines)) for k, (n, i) in enumerate(sections)}

    if "Items" in span:
        lo, hi = span["Items"]
        cur, last = None, None
        for i in range(lo + 1, hi):
            if mask[i]:
                continue
            line = lines[i]
            if line.startswith("### "):
                m = HEAD_RE.match(line)
                if not m:
                    errors.append((i + 1, "malformed item heading, expected '### [id] Title': " + line))
                    cur = None
                    continue
                cur, last = Item(m.group(1), m.group(2).strip(), i), None
                items.append(cur)
                continue
            if cur is None:
                continue
            m = FIELD_RE.match(line)
            if line.startswith("- "):
                if not m or m.group(1) not in FIELDS:
                    errors.append((i + 1, "unknown field in item [%s]: %s" % (cur.id, line)))
                    continue
                name = m.group(1)
                if name in cur.fields:
                    errors.append((i + 1, "item [%s] has two '%s' fields" % (cur.id, name)))
                    continue
                cur.fields[name] = [i, i + 1, m.group(2)]
                last = name
            elif line[:1] in (" ", "\t") and line.strip() and last and cur.fields[last][1] == i:
                cur.fields[last][1] = i + 1
    return lines, mask, sections, span, items, errors


def lint_text(text):
    lines, mask, sections, span, items, errors = parse(text)
    err = lambda line, msg: errors.append((line, msg))

    if "Goal" in span:
        a, b = span["Goal"]
        if not "".join(COMMENT_RE.sub("", l) for l, m in zip(lines[a + 1:b], mask[a + 1:b]) if not m).strip():
            err(a + 1, "Goal is empty")
    if "Constraints" in span:
        a, b = span["Constraints"]
        body = "\n".join(l for l, m in zip(lines[a + 1:b], mask[a + 1:b]) if not m)
        if not re.search(r"^- Review:[ \t]*(human|auto)\b", body, re.M):
            err(a + 1, "Constraints needs a line '- Review: human' or '- Review: auto'")

    ids = {}
    for it in items:
        if not ID_RE.match(it.id):
            err(it.start + 1, "bad id [%s]: use digits and dots, like [3] or [3.1]" % it.id)
        if it.id in ids:
            err(it.start + 1, "duplicate id [%s] (first at line %d)" % (it.id, ids[it.id].start + 1))
        ids.setdefault(it.id, it)
    for it in items:
        if "." in it.id and ID_RE.match(it.id):
            parent = it.id.rsplit(".", 1)[0]
            if parent not in ids:
                err(it.start + 1, "part [%s] has no parent item [%s]" % (it.id, parent))
            elif ids[parent].start > it.start:
                err(it.start + 1, "part [%s] comes before its parent [%s]" % (it.id, parent))

    def is_container(it):
        return any(o.id.startswith(it.id + ".") for o in items if o is not it)

    leaves = [it for it in items if not is_container(it)]
    for it in items:
        st = it.value(lines, "Status")
        line = it.start + 1
        if "Status" not in it.fields:
            if not is_container(it):
                err(line, "item [%s] has no Status" % it.id)
        elif st not in STATUSES:
            err(it.fields["Status"][0] + 1, "item [%s] has bad Status '%s' (use %s)" % (it.id, st, ", ".join(STATUSES)))
        if is_container(it):
            continue
        if not it.value(lines, "Done when"):
            err(line, "item [%s] has no 'Done when' predicate" % it.id)
        if st in ("doing", "review") and not it.value(lines, "Base"):
            err(line, "item [%s] is %s but has no Base" % (it.id, st))
        if st == "done" and not it.value(lines, "PR"):
            err(line, "item [%s] is done but has no PR" % it.id)
        if st == "blocked" and not it.value(lines, "Notes"):
            err(line, "item [%s] is blocked but Notes does not say why" % it.id)

    first_open = None
    for it in leaves:
        st = it.value(lines, "Status")
        if st not in STATUSES:
            continue
        if first_open is None:
            if st != "done":
                first_open = it
        elif st in ("doing", "review", "done"):
            err(it.start + 1, "item [%s] is %s but earlier item [%s] is not done (items run in order)" % (it.id, st, first_open.id))
    return sorted(errors), lines, items, leaves


def read(path):
    try:
        return open(path).read()
    except OSError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        sys.exit(2)


def show(path, errors):
    for line, msg in errors:
        print("%s:%d: %s" % (path, line, msg))


def canon(name):
    key = name.lower().replace("-", " ").replace("_", " ")
    for f in FIELDS:
        if f.lower() == key:
            return f
    print("ERROR: unknown field '%s'. Use: %s" % (name, ", ".join(f.lower().replace(" ", "-") for f in FIELDS)), file=sys.stderr)
    sys.exit(2)


def find(items, id_):
    for it in items:
        if it.id == id_:
            return it
    print("ERROR: no item [%s]" % id_, file=sys.stderr)
    sys.exit(2)


def item_range(lines, items, it):
    """Line range [start, end) of an item: up to the next heading of any kind."""
    end = len(lines)
    for j in range(it.start + 1, len(lines)):
        if lines[j].startswith("## ") or lines[j].startswith("### "):
            end = j
            break
    return it.start, end


def put_field(lines, items, it, name, value):
    start, end = item_range(lines, items, it)
    line = "- %s: %s" % (name, value) if value else "- %s:" % name
    if name in it.fields:
        a, b, _ = it.fields[name]
        lines[a:b] = [line]
        return
    order = FIELDS.index(name)
    at = start + 1
    for f in FIELDS[:order]:
        if f in it.fields:
            at = max(at, it.fields[f][1])
    lines.insert(at, line)


def reparse(lines):
    return parse("\n".join(lines))[4]


def add_note(lines, items, it, note):
    if it.value(lines, "Notes"):
        lines.insert(it.fields["Notes"][1], "  - " + note)
    else:
        put_field(lines, items, it, "Notes", note)


def save(path, old_text, new_lines):
    new_text = "\n".join(new_lines)
    new_errors, *_ = lint_text(new_text)
    old_errors, *_ = lint_text(old_text)
    strip = lambda e: re.sub(r"^\d+:", "", "%d:%s" % e)
    fresh = [e for e in new_errors if strip(e) not in {strip(o) for o in old_errors}]
    if fresh:
        print("REFUSED: this edit would leave the roadmap invalid:")
        show(path, fresh)
        sys.exit(1)
    open(path, "w").write(new_text)


# ---- sync: observe with gh, decide in a pure function, then apply -------------------------------------------

PR_URL_RE = re.compile(r"^https?://([^/]+)/([^/]+)/([^/]+)/pull/(\d+)")
NOTE_MAX = 300
NOTES_PER_SYNC = 10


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
    notes = notes[:NOTES_PER_SYNC] or ["changes requested on the PR; no comment text was readable: %s" % pr.get("url", "")]
    return "changes-requested", "new changes requested since the last push", notes


def gh_json(gh, args):
    out = subprocess.run([gh] + args, capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError((out.stderr or out.stdout).strip().splitlines()[-1] if (out.stderr or out.stdout).strip() else "gh failed")
    return out.stdout


def read_pr(gh, url):
    pr = json.loads(gh_json(gh, ["pr", "view", url, "--json", "state,reviewDecision,url,reviews,commits"]))
    pr["inline"] = []
    m = PR_URL_RE.match(url)
    if m and pr.get("reviewDecision") == "CHANGES_REQUESTED":
        host, owner, repo, num = m.groups()
        args = ["api"] + (["--hostname", host] if host != "github.com" else []) + [
            "--paginate", "repos/%s/%s/pulls/%s/comments" % (owner, repo, num),
            "--jq", ".[] | {path: .path, line: .line, body: .body, user: .user.login, created_at: .created_at}"]
        try:
            pr["inline"] = [json.loads(l) for l in gh_json(gh, args).splitlines() if l.strip()]
        except (RuntimeError, ValueError):
            pr["inline"] = []  # review bodies still count; inline text is best-effort
    return pr


def run_sync(path, text, dry):
    errors, lines, items, leaves = lint_text(text)
    if errors:
        show(path, errors)
        return 1
    gh = os.environ.get("ROADMAP_GH", "gh")
    work, failed = list(lines), 0
    for leaf in [it for it in leaves if it.value(lines, "Status") == "review"]:
        url, row = leaf.value(lines, "PR"), {"v": 1, "id": leaf.id, "pr": leaf.value(lines, "PR"), "status_before": "review"}
        if not url:
            row.update(decision="no-pr", detail="item is in review but has no PR yet", status_after="review", applied=False)
            print(json.dumps(row))
            continue
        try:
            decision, detail, notes = decide(read_pr(gh, url))
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as e:
            decision, detail, notes = "error", "could not read the PR: %s" % e, []
        after = {"merged": "done", "closed": "todo", "changes-requested": "todo"}.get(decision, "review")
        row.update(decision=decision, detail=detail, status_after=after, applied=False)
        if decision == "error":
            failed += 1
        elif after != "review":
            cur = find(reparse(work), leaf.id)
            put_field(work, reparse(work), cur, "Status", after)
            for n in notes:
                add_note(work, reparse(work), find(reparse(work), leaf.id), n)
            row["applied"] = not dry
        print(json.dumps(row))
    if work != lines and not dry:
        save(path, text, work)
    return 3 if failed else 0


def size_ignore(text):
    """Patterns from every `- Size ignore:` line in the Constraints section, comma-separated, in file order."""
    out, in_constraints = [], False
    for line in text.splitlines():
        if re.match(r"^## Constraints\s*$", line):
            in_constraints = True
            continue
        if line.startswith("## "):
            in_constraints = False
        m = in_constraints and re.match(r"^- Size ignore:\s*(.*)$", line)
        if m:
            for p in m.group(1).split(","):
                p = p.strip()
                p = p[2:] if p.startswith("./") else p
                if p:
                    out.append(p)
    return out


# ---- init: first-use roadmap from the template -------------------------------------------------------------

INIT_FLAGS = {"--goal": "goal", "--stack": "stack", "--check": "check", "--size-ignore": "size_ignore", "--never-run": "never_run",
              "--never-read": "never_read", "--override": "override", "--note": "note", "--inbox": "inbox"}
CONSTRAINT_KEYS = [("stack", "Stack"), ("check", "Check"), ("size_ignore", "Size ignore"), ("never_run", "Never run"), ("never_read", "Never read"),
                   ("override", "Override"), ("note", "Note")]
KEYS_COMMENT = ("<!-- Keys: Review, Stack, Check (one command each, run by the verifier), Size ignore (files that do not "
                "count toward the 500-line limit: lockfiles, generated code; a name or a path pattern; recorded when "
                "an item starts), Never run, Never read, Override, Note. The builder and verifier read this section before they act. Edit it freely. -->")


def run_init(path, argv):
    from pathlib import Path
    vals = {k: [] for k in INIT_FLAGS.values()}
    i = 0
    while i < len(argv):
        if argv[i] not in INIT_FLAGS or i + 1 >= len(argv):
            print("ERROR: bad or incomplete flag %r. See --help." % argv[i], file=sys.stderr)
            return 2
        vals[INIT_FLAGS[argv[i]]].append(clean(argv[i + 1]))
        i += 2
    if len(vals["goal"]) != 1 or not vals["goal"][0]:
        print("ERROR: init needs exactly one non-empty --goal", file=sys.stderr)
        return 2
    if os.path.exists(path):
        print("REFUSED: %s already exists; init only creates a new roadmap" % path)
        return 1
    template = Path(__file__).resolve().parents[3] / "templates" / "ROADMAP.md"
    t = read(str(template))
    bullets = ["- Review: human   <!-- human | auto (auto is reserved, not built yet) -->"]
    for key, label in CONSTRAINT_KEYS:
        if key == "size_ignore":
            if any("," in v for v in vals[key]):
                print("ERROR: a --size-ignore pattern cannot contain a comma", file=sys.stderr)
                return 2
            if vals[key]:
                bullets.append("- Size ignore: " + ", ".join(v for v in vals[key] if v))
            continue
        bullets += ["- %s: %s" % (label, v) for v in vals[key] if v]
    inbox = [t_ for t_ in vals["inbox"] if t_]
    sections = [
        (r"(## Goal\n\n).*?(\n\n## Constraints)", lambda m: m.group(1) + vals["goal"][0] + m.group(2)),
        (r"(## Constraints\n\n).*?(\n\n## Items)", lambda m: m.group(1) + "\n".join(bullets) + "\n\n" + KEYS_COMMENT + m.group(2)),
        (r"(## Inbox\n\n.*?)(\n\n## Parked)", lambda m: m.group(1) + ("\n\n" + "\n".join("- " + x for x in inbox) if inbox else "") + m.group(2)),
    ]
    for pattern, fn in sections:
        t, n = re.subn(pattern, fn, t, count=1, flags=re.S)
        if n != 1:
            print("ERROR: the template no longer matches what init expects (%s)" % pattern[:24], file=sys.stderr)
            return 2
    errors, *_ = lint_text(t)
    if errors:
        show(path, errors)
        return 1
    open(path, "w").write(t)
    print("created %s (%d checks, %d inbox lines). Review the Constraints before the first item." % (path, len(vals["check"]), len(inbox)))
    return 0


def main(argv):
    path = "ROADMAP.md"
    if argv[:1] == ["--file"]:
        path, argv = argv[1], argv[2:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    cmd, args = argv[0], argv[1:]
    if cmd == "init":
        return run_init(path, args)
    if cmd == "size-ignore":
        print("\n".join(size_ignore(read(path) if os.path.exists(path) else "")))
        return 0
    text = read(path)

    if cmd == "lint":
        errors, lines, items, leaves = lint_text(text)
        if errors:
            show(path, errors)
            return 1
        print("OK: %s, %d items" % (path, len(items)))
        return 0

    errors, lines, items, leaves = lint_text(text)
    if cmd == "next":
        if errors:
            show(path, errors)
            return 1
        for it in leaves:
            if it.value(lines, "Status") != "done":
                print("%s\t%s\t%s" % (it.id, it.value(lines, "Status"), it.title))
                return 0
        print("none")
        return 0

    if cmd == "get" and len(args) == 2:
        it = find(items, args[0])
        if args[1].lower() == "heading":
            print("[%s] %s" % (it.id, it.title))
            return 0
        print(it.value(lines, canon(args[1])))
        return 0

    if cmd == "set" and len(args) == 3:
        it, name, value = find(items, args[0]), canon(args[1]), args[2]
        if "\n" in value:
            print("ERROR: single-line values only; use 'note' to add lines", file=sys.stderr)
            return 2
        if name == "Status":
            now = it.value(lines, "Status")
            if value not in STATUSES:
                print("REFUSED: '%s' is not a status (%s)" % (value, ", ".join(STATUSES)))
                return 1
            if value != now and value not in MOVES.get(now, set()):
                print("REFUSED: [%s] cannot go %s -> %s. From %s you may go to: %s"
                      % (it.id, now or "(none)", value, now or "(none)", ", ".join(sorted(MOVES.get(now, set()))) or "nowhere"))
                return 1
        put_field(lines, items, it, name, value)
        save(path, text, lines)
        return 0

    if cmd == "note" and len(args) == 2:
        it, note = find(items, args[0]), args[1].strip()
        if "\n" in note or not note:
            print("ERROR: give one non-empty line", file=sys.stderr)
            return 2
        add_note(lines, items, it, note)
        save(path, text, lines)
        return 0

    if cmd == "sync" and args in ([], ["--dry-run"]):
        return run_sync(path, text, bool(args))

    if cmd == "split" and len(args) >= 5 and len(args) % 2 == 1:
        it, pairs = find(items, args[0]), [(t.strip(), d.strip()) for t, d in zip(args[1::2], args[2::2])]
        if any("\n" in x or not x for p in pairs for x in p):
            print("ERROR: every title and done-when must be one non-empty line", file=sys.stderr)
            return 2
        if any(o.id.startswith(it.id + ".") for o in items):
            print("REFUSED: [%s] already has parts" % it.id)
            return 1
        st = it.value(lines, "Status")
        if st not in ("todo", "doing"):
            print("REFUSED: only a todo or doing item can be split; [%s] is %s" % (it.id, st or "(no status)"))
            return 1
        for name in ("PR", "Base", "Status"):  # a container carries no state of its own
            if name in it.fields:
                a, b, _ = it.fields[name]
                del lines[a:b]
                items = reparse(lines)
                it = find(items, args[0])
        ids = ["%s.%d" % (it.id, k + 1) for k in range(len(pairs))]
        add_note(lines, items, it, "split into " + ", ".join("[%s]" % i for i in ids))
        items = reparse(lines)
        it = find(items, args[0])
        start, end = item_range(lines, items, it)
        at = end
        while at > start + 1 and not lines[at - 1].strip():
            at -= 1
        block = []
        for i, (title, done) in zip(ids, pairs):
            block += ["", "### [%s] %s" % (i, title), "- Status: todo", "- Done when: " + done]
        lines[at:at] = block
        save(path, text, lines)
        print("split [%s] into %s" % (it.id, ", ".join("[%s]" % i for i in ids)))
        return 0

    if cmd == "split":
        print("ERROR: split needs an id and at least two <title> <done-when> pairs", file=sys.stderr)
        return 2
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
