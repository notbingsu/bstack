#!/usr/bin/env python3
"""Lint ROADMAP.md, read item status from git, and edit the fields a human or the orchestrator owns.

Status is derived, not stored. See gitstatus.py for the rules. ROADMAP.md keeps only what git cannot know:
`Status: blocked` (with Notes saying why) and `Status: done` as a manual pin. Any other Status in the file is ignored.
Base and PR are never stored: they come from the item's branch and its pull request.

usage: roadmap.py [--file ROADMAP.md] <command>
  lint                       check the whole file, then check it against git and GitHub (see flight.py); exit 1 on any error
  status                     print one JSON line per item: id, status, phase, branch, pr, base_branch, base_sha, source, detail
  next                       print the first item that is not done: <id> TAB <status> TAB <title> TAB <phase>
  get  <id> <field>          print one field. status, base (`main @ <sha>`) and pr are derived; heading prints `[id] Title`
  next-action                print ONE JSON object: what the orchestrator does next (see nextaction.py), and whether to stop
  fingerprint <id>           print the build's fingerprint (base + shipped files + report)
  stamp <id> build|verified|opened   record the fingerprint after snapshot, seal or open-pr; refuses if the build moved
  fresh <id>                 exit 0 only if the sealed verification is for exactly the build that is about to ship
  feedback <id>              print the review comments added to the PR since its last push, one per line
  set  <id> <field> <value>  set a single-line field. Status can only be set to blocked or todo (todo unblocks)
  note <id> <text>           append a line to Notes
  add --title T --done-when D [--why W] [--verify CMD] [--notes N] [--after ID] [--dry-run]
                             append a new item to Items (or right after item ID and its parts), with the next id that neither
                             the file nor git has ever used. Prints the id.
                             --dry-run prints the exact text that would be written and writes nothing
  move <id> --before ID | --after ID | --first [--dry-run]
                             move an unstarted item, with its parts, to a new place. Ids are never renumbered. Refuses an item
                             that has a branch, a PR or a landed commit, and any order that fails lint. Only /bstack:add-item uses it
  split <id> <title> <done-when> <title> <done-when> ...
                             turn an unstarted item into a container with 2+ parts, [id.1], [id.2] ...
  init --goal TEXT [--stack TEXT] [--check CMD]... [--size-ignore PATTERN]... [--never-run TEXT]... [--never-read TEXT]...
       [--override TEXT]... [--note TEXT]... [--inbox TEXT]...
                             create ROADMAP.md from the template for a new project; refuses if one exists
  size-ignore                print the patterns on the `Size ignore:` lines of Constraints, one per line

Fields: status why done-when verify notes (base and pr are read-only). Constraints may set `Tracker: git` (the default).
Linear and Notion are not built, so `Tracker: linear` or `notion` falls back to git with a warning on stderr.
add, set, note, move and split refuse to write a roadmap that has an error the file did not have before.
Exit: 0 ok, 1 lint or rule failure, 2 usage, 3 status or lint could not read GitHub for an item that needed it (git-only answers
still print; lint names the checks that could not run). With no origin, the PR checks are skipped.
Test hook: ROADMAP_GH=<path> replaces the gh binary.
"""
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evidence as ev  # noqa: E402
import flight as fl  # noqa: E402
import gitstatus as gs  # noqa: E402
import nextaction as na  # noqa: E402

SECTIONS = ["Goal", "Constraints", "Items", "Inbox", "Parked"]
FIELDS = ["Status", "Why", "Done when", "Verify", "Base", "PR", "Notes"]
STATUSES = ["todo", "doing", "review", "done", "blocked"]
TRACKERS = ["git", "linear", "notion"]
PINS = ("done", "blocked")  # the only Status values the file can set that git cannot know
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
        tr = re.search(r"^- Tracker:[ \t]*(.*?)[ \t]*$", body, re.M)
        if tr and tr.group(1) not in TRACKERS:
            err(a + 1, "Tracker must be one of: %s. Found: %s" % (", ".join(TRACKERS), tr.group(1) or "(empty)"))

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
        if "Status" in it.fields and st not in STATUSES:
            err(it.fields["Status"][0] + 1, "item [%s] has bad Status '%s' (use %s)" % (it.id, st, ", ".join(STATUSES)))
        if is_container(it):
            continue
        if not it.value(lines, "Done when"):
            err(line, "item [%s] has no 'Done when' predicate" % it.id)
        if st == "blocked" and not it.value(lines, "Notes"):
            err(line, "item [%s] is blocked but Notes does not say why" % it.id)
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


def write_atomic(path, text):
    """Write beside the target and rename over it, so a crash or a second writer never leaves half a file."""
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".roadmap-", dir=d)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def facts(path):
    """Git and GitHub facts for the checks in flight.py, read once."""
    return fl.Facts(path, lambda t: {it.id: it.title for it in parse(t)[4]})


def flight_check(text, f):
    """(errors, unread): the text checked against branches, PRs, landed commits and the roadmap's own history."""
    _, lines, items, leaves = lint_text(text)
    rows = [gs.derive_item(f.ctx, it.id, pin(it, lines)) for it in leaves]
    return fl.check([(it.id, it.title, it.start + 1) for it in items], rows, f)


def introduced(path, old_text, new_text, f=None):
    """Errors the new text has that the old one did not, compared without line numbers: lint first, then flight_check."""
    old = {m for _, m in lint_text(old_text)[0]}
    fresh = [e for e in lint_text(new_text)[0] if e[1] not in old]
    if fresh:
        return fresh
    f = f or facts(path)
    old = {m for _, m in flight_check(old_text, f)[0]}
    return [e for e in flight_check(new_text, f)[0] if e[1] not in old]


def save(path, old_text, new_lines, f=None):
    fresh = introduced(path, old_text, "\n".join(new_lines), f)
    if fresh:
        print("REFUSED: this edit would leave the roadmap invalid:")
        show(path, fresh)
        sys.exit(1)
    write_atomic(path, "\n".join(new_lines))


def family(items, id_):
    """The item and its parts, in file order. A part is [id.N]."""
    return [it for it in items if it.id == id_ or it.id.startswith(id_ + ".")]


def slot(lines, items, span, how, anchor=None):
    """The line to insert a new block at, so it sits `how` (end | after | before | first) the anchor and its parts, after trimming blank lines."""
    lo, hi = span["Items"]
    if how == "after":
        at = max(item_range(lines, items, it)[1] for it in family(items, find(items, anchor).id))
    elif how == "before":
        at = find(items, anchor).start
    elif how == "first":
        at = items[0].start if items else hi
    else:
        at = hi
    while at > lo + 1 and not lines[at - 1].strip():
        at -= 1
    return at


# ---- add: a new item, written the one way the file stays valid ---------------------------------------------

ADD_FLAGS = {"--title": "title", "--done-when": "done", "--why": "why", "--verify": "verify", "--notes": "notes", "--after": "after"}


def run_add(path, text, argv):
    dry = "--dry-run" in argv
    argv = [a for a in argv if a != "--dry-run"]
    vals = {}
    i = 0
    while i < len(argv):
        if argv[i] not in ADD_FLAGS or i + 1 >= len(argv) or ADD_FLAGS[argv[i]] in vals:
            print("ERROR: bad, repeated or incomplete flag %r. See --help." % argv[i], file=sys.stderr)
            return 2
        vals[ADD_FLAGS[argv[i]]] = argv[i + 1].strip()
        i += 2
    for key, flag in (("title", "--title"), ("done", "--done-when")):
        if not vals.get(key):
            print("ERROR: add needs %s, a non-empty single line" % flag, file=sys.stderr)
            return 2
    if any("\n" in v for v in vals.values()):
        print("ERROR: every value must be a single line", file=sys.stderr)
        return 2
    errors, *_ = lint_text(text)
    if errors:
        show(path, errors)
        return 1
    lines, mask, sections, span, items, _ = parse(text)
    if "Items" not in span:
        print("ERROR: no ## Items section", file=sys.stderr)
        return 1
    f = facts(path)
    top = [int(i.split(".")[0]) for i in [it.id for it in items] + sorted(f.reserved()) if ID_RE.match(i)]
    new_id = str(max(top or [0]) + 1)
    at = slot(lines, items, span, "after" if vals.get("after") else "end", vals.get("after"))
    verify = vals.get("verify", "")
    if verify and "`" not in verify:
        verify = "`%s`" % verify
    block = ["", "### [%s] %s" % (new_id, vals["title"])]
    for label, key in (("Why", "why"), ("Done when", "done"), ("Verify", "verify"), ("Notes", "notes")):
        value = verify if key == "verify" else vals.get(key, "")
        if value:
            block.append("- %s: %s" % (label, value))
    lines[at:at] = block
    if dry:
        fresh = introduced(path, text, "\n".join(lines), f)
        if fresh:
            print("REFUSED: this item would leave the roadmap invalid:")
            show(path, fresh)
            return 1
        where = ("right after [%s]" % vals["after"]) if vals.get("after") else "at the end of Items"
        print("would add [%s] %s, %s. Nothing was written:" % (new_id, vals["title"], where))
        print("\n".join(block[1:]))
        return 0
    save(path, text, lines, f)
    print("added [%s] %s" % (new_id, vals["title"]))
    return 0


# ---- move: reorder an unstarted item. Only /bstack:add-item calls it; run-roadmap never reorders -------------

def run_move(path, text, argv):
    dry = "--dry-run" in argv
    argv = [a for a in argv if a != "--dry-run"]
    how = anchor = None
    if len(argv) == 2 and argv[1] == "--first":
        how = "first"
    elif len(argv) == 3 and argv[1] in ("--before", "--after"):
        how, anchor = argv[1][2:], argv[2]
    if how is None:
        print("ERROR: usage: move <id> --before ID | --after ID | --first [--dry-run]", file=sys.stderr)
        return 2
    errors, _, _, leaves = lint_text(text)
    if errors:
        show(path, errors)
        return 1
    parsed = parse(text)
    lines, items = parsed[0], parsed[4]
    it = find(items, argv[0])
    mine = family(items, it.id)
    ids = {m.id for m in mine}

    def refuse(why):
        print("REFUSED: " + why)
        return 1

    if "." in it.id:
        return refuse("[%s] is a part of [%s], and parts move with their item" % (it.id, it.id.split(".")[0]))
    if anchor is not None:
        a = find(items, anchor)
        if a.id in ids:
            return refuse("[%s] cannot go %s itself or its own part [%s]" % (it.id, how, a.id))
        if "." in a.id:
            return refuse("[%s] is a part of [%s]: name that item instead" % (a.id, a.id.split(".")[0]))
    f = facts(path)
    started = (["has branch %s" % b[0] for b in f.branches if b[2] in ids]
               + ["has the commit [%s] %s on the default branch" % c for c in f.commits if c[0] in ids]
               + ["has PR %s" % r["pr"] for lf in leaves if lf.id in ids for r in derive(text, only=lf.id, ctx=f.ctx)[0] if r["pr"]])
    if started:
        return refuse("[%s] is not unstarted: it %s. Only an item with no branch, PR or landed commit can move" % (it.id, started[0]))

    new = list(lines)
    s, e = min(m.start for m in mine), max(item_range(lines, items, m)[1] for m in mine)
    while e > s and not new[e - 1].strip():
        e -= 1
    block = new[s:e]
    del new[s - 1 if s > 0 and not new[s - 1].strip() else s:e]  # the block and the blank line before it
    span2, items2 = parse("\n".join(new))[3:5]
    at = slot(new, items2, span2, how, anchor)
    new[at:at] = [""] + block
    where = "first" if how == "first" else "right %s [%s]" % (how, anchor)
    if "\n".join(new) == text:
        print("[%s] is already %s. Nothing was written." % (it.id, where))
        return 0
    fresh = introduced(path, text, "\n".join(new), f)
    if fresh:
        print("REFUSED: moving [%s] %s would leave the roadmap invalid:" % (it.id, where))
        show(path, fresh)
        return 1
    if dry:
        print("would move [%s] %s, and nothing was written. Items would read:" % (it.id, where))
        for o in parse("\n".join(new))[4]:
            print("%s[%s] %s%s" % ("    " if "." in o.id else "  ", o.id, o.title, "   <- moved" if o.id in ids else ""))
        return 0
    write_atomic(path, "\n".join(new))
    print("moved [%s] %s" % (it.id, where))
    return 0


# ---- derived status ------------------------------------------------------------------------------------------

def tracker(text):
    """(backend, warning). Only git is built. A Tracker that is not built falls back to git, loudly."""
    m = re.search(r"^- Tracker:[ \t]*(\S+)", text, re.M)
    want = m.group(1) if m else "git"
    if want == "git" or want not in TRACKERS:
        return "git", ""
    return "git", "Tracker: %s is not available (no connector is built), so status is derived from git" % want


def pin(it, lines):
    """The file's own Status when it is one git cannot know, else None."""
    st = it.value(lines, "Status")
    return st if st in PINS else None


def derive(text, only=None, ctx=None):
    """(rows, warnings, titles). One row per leaf item, or just `only`. Never writes. ctx reuses what an earlier read asked GitHub."""
    errors, lines, items, leaves = lint_text(text)
    warns = []
    _, w = tracker(text)
    if w:
        warns.append(w)
    ctx = ctx or gs.Context()
    rows, titles = [], {}
    for it in leaves:
        titles[it.id] = it.title
        if only is not None and it.id != only:
            continue
        rows.append(gs.derive_item(ctx, it.id, pin(it, lines)))
    if only is None:
        warns += gs.order_warnings(rows)
    if ctx.gh_error:
        warns.append("GitHub is not readable (%s): status comes from git only. An open or closed PR is invisible, "
                     "a merged one is still found by its commit title" % ctx.gh_error)
    return rows, warns, titles


def warn(msgs):
    for m in msgs:
        print("WARN: " + m, file=sys.stderr)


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
KEYS_COMMENT = ("<!-- Keys: Review, Tracker (git, the default; linear and notion are not built and fall back to git), Stack, Check (one command each, run by the verifier), Size ignore (files that do not "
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
        vals[INIT_FLAGS[argv[i]]].append(gs.clean(argv[i + 1]))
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
    write_atomic(path, t)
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
        unread = []
        if not errors:
            f = facts(path)
            errors, unread = flight_check(text, f)
        show(path, errors)
        if unread:
            print("UNREAD: GitHub is not readable (%s), so %s could not run" % (f.ctx.gh_error, " and ".join(unread)))
        if errors or unread:
            return 1 if errors else 3
        print("OK: %s, %d items" % (path, len(items)))
        return 0

    errors, lines, items, leaves = lint_text(text)
    if cmd in ("next", "status"):
        if errors:
            show(path, errors)
            return 1
        rows, warns, titles = derive(text)
        warn(warns)
        if cmd == "status":
            for r in rows:
                print(json.dumps(r))
            return 0
        for r in rows:
            if r["status"] != "done":
                print("%s\t%s\t%s\t%s" % (r["id"], r["status"], titles[r["id"]], r["phase"]))
                return 0
        print("none")
        return 0

    if cmd == "next-action":
        scripts = os.path.dirname(os.path.abspath(__file__))
        ctx = {"scripts": scripts, "errors": ["%s:%d: %s" % (path, n, m) for n, m in errors]}
        row = None
        if not errors:
            f = facts(path)
            errors = flight_check(text, f)[0]
            ctx.update(errors=["%s:%d: %s" % (path, n, m) for n, m in errors], reorder=any(fl.REORDER in m for _, m in errors))
        if not errors:
            rows, warns, titles = derive(text, ctx=f.ctx)
            warn(warns)
            row = next((r for r in rows if r["status"] != "done"), None)
            if row:
                it = find(items, row["id"])
                ctx.update(heading="[%s] %s" % (it.id, it.title), notes=it.value(lines, "Notes"))
        action = na.plan(row, ev.facts(row["id"]) if row and row["status"] == "doing" else {}, ctx)
        print(json.dumps(action))
        return 1 if errors else 0

    if cmd in ("fingerprint", "stamp", "fresh"):
        id_ = find(items, args[0] if args else "").id
        if cmd == "fingerprint":
            fp = ev.fingerprint(id_)
            print(fp or "")
            return 0 if fp else 1
        if cmd == "fresh":
            ok, msg = ev.fresh(id_)
            print(("OK: " if ok else "STALE: ") + msg)
            return 0 if ok else 1
        if len(args) != 2:
            print("ERROR: stamp needs an id and one of build, verified, opened", file=sys.stderr)
            return 2
        ok, msg = ev.stamp(id_, args[1])
        print(msg if ok else "REFUSED: " + msg)
        return 0 if ok else 1

    if cmd == "get" and len(args) == 2:
        it = find(items, args[0])
        field = args[1].lower()
        if field == "heading":
            print("[%s] %s" % (it.id, it.title))
            return 0
        if field in ("status", "base", "pr"):
            if any(o.id.startswith(it.id + ".") for o in items if o is not it):
                print("")  # a container has no state of its own
                return 0
            row = derive(text, only=it.id)[0][0]
            print({"status": row["status"], "pr": row["pr"],
                   "base": ("%s @ %s" % (row["base_branch"], row["base_sha"])) if row["base_branch"] else ""}[field])
            return 0
        print(it.value(lines, canon(args[1])))
        return 0

    if cmd == "feedback" and len(args) == 1:
        row = derive(text, only=find(items, args[0]).id)[0][0]
        if not row["pr"]:
            return 0
        try:
            for line in gs.feedback(row["pr"]):
                print(line)
        except (gs.GhError, ValueError) as e:
            print("ERROR: could not read the PR: %s" % e, file=sys.stderr)
            return 3
        return 0

    if cmd == "set" and len(args) == 3:
        it, name, value = find(items, args[0]), canon(args[1]), args[2]
        if "\n" in value:
            print("ERROR: single-line values only; use 'note' to add lines", file=sys.stderr)
            return 2
        if name in ("Base", "PR"):
            print("REFUSED: %s is derived from the item's branch and pull request, never stored" % name.lower())
            return 1
        if name == "Status":
            if value not in ("blocked", "todo"):
                print("REFUSED: status is derived from git, so it cannot be set to '%s'. Set blocked, or todo to unblock." % value)
                return 1
            if value == "todo" and it.value(lines, "Status") == "todo":
                return 0
        put_field(lines, items, it, name, value)
        save(path, text, lines)
        return 0

    if cmd == "add":
        return run_add(path, text, args)

    if cmd == "move":
        return run_move(path, text, args)

    if cmd == "note" and len(args) == 2:
        it, note = find(items, args[0]), args[1].strip()
        if "\n" in note or not note:
            print("ERROR: give one non-empty line", file=sys.stderr)
            return 2
        add_note(lines, items, it, note)
        save(path, text, lines)
        return 0

    if cmd == "sync":
        print("REMOVED: status is derived from git now and nothing is written back. Use: roadmap.py status")
        return 2

    if cmd == "split" and len(args) >= 5 and len(args) % 2 == 1:
        it, pairs = find(items, args[0]), [(t.strip(), d.strip()) for t, d in zip(args[1::2], args[2::2])]
        if any("\n" in x or not x for p in pairs for x in p):
            print("ERROR: every title and done-when must be one non-empty line", file=sys.stderr)
            return 2
        if any(o.id.startswith(it.id + ".") for o in items):
            print("REFUSED: [%s] already has parts" % it.id)
            return 1
        st = derive(text, only=it.id)[0][0]["status"]
        if st not in ("todo", "doing"):
            print("REFUSED: only a todo or doing item can be split; [%s] is %s" % (it.id, st))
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
            block += ["", "### [%s] %s" % (i, title), "- Done when: " + done]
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
