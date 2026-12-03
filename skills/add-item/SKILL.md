---
name: add-item
description: Turn a requirement the user describes into roadmap items. Writes a checkable Done when, sizes the work so each item is one reviewable change, and adds it to ROADMAP.md through roadmap.py. Use when the user says "add to the roadmap", "I want X built", or describes a feature or fix for bstack to work on later. Does not build anything.
---

# Add item

The user describes something they want. You turn it into one or more items in `ROADMAP.md`, so `/bstack:run-roadmap` can build them. You do not build, and you do not start a run.

An item is one change a reviewer can read in a minute, under 500 non-test lines, with a `Done when` that a command or an observable result can settle. The whole job is getting those two things right.

## Steps

1. **Read the roadmap.** Run `python3 <plugin>/skills/run-roadmap/scripts/roadmap.py status` from the project root, and read the Goal and Constraints in `ROADMAP.md`. If there is no `ROADMAP.md`, stop and tell the user to run `/bstack:run-roadmap` once, which sets the project up. If an item already covers what they asked, say which and stop. Do not add a duplicate.
2. **Take the description as the requirement.** Do not interview. Ask one question only if a single fact decides the predicate and the code cannot answer it, such as which of two behaviors they mean. Prefer reading the code, read-only, to find the real names and entrypoints. For anything else, make the reasonable choice and say it in your reply.
3. **Size it.** Split the requirement into the fewest items that are each one reviewable change, in the order they must land, because items run top to bottom and each waits for the previous merge. The first item is the smallest useful slice. If it is one small change, write one item. Do not pad.
4. **Write each field.**
   - **Title:** imperative, under 60 characters, specific. "Add a --json flag to export", not "JSON support".
   - **Why:** one line on what this unlocks. Leave it out if it only repeats the title.
   - **Done when:** a checkable predicate. Name the observable result and how it is checked: a command and its exit code, an output, a status code, a file that exists. Words like "works", "is better" and "is clean" are not predicates. Include the edge the user cares about, such as "text output stays byte-identical".
   - **Verify:** one local command that exits 0 on success, if there is one. It must be allowed by the Constraints: never one under `Never run`, and prefer a command already listed as a `Check:`. Leave it out when none fits.
   - **Notes:** only limits the user actually gave, such as "no new dependencies". Never your own guesses.
5. **Add it.** For each item, in order, run:

   ```
   python3 <plugin>/skills/run-roadmap/scripts/roadmap.py add --title "<title>" --done-when "<predicate>" [--why "<why>"] [--verify "<command>"] [--notes "<note>"] [--after <id>]
   ```

   It appends to Items with the next free id and refuses anything that would leave the file invalid. Use `--after <id>` only when the user wants it to run before the items already there. When adding several items, add them in order and pass `--after <the id just printed>` for each one after the first, so they stay together. Never edit `ROADMAP.md` by hand.
6. **Reply.** For each item: its id, title, and `Done when`, so the user can check the predicate. Name every assumption you made. Tell them how to change one: `roadmap.py set <id> done-when "<new>"`. Then say the next command: `/bstack:run-roadmap`.

## Never

- Move a line from Inbox or Parked into Items on your own. If the user points at one, add it as a new item from what they said, and leave the original line for them to delete.
- Change an item that has started. Only items with no branch are fair game, and only if the user asks. `roadmap.py status` tells you which.
- Start building, run the project's checks, or start a server to test your predicate. You read the code. You do not run it.
- Write a predicate you cannot imagine a command settling. Ask the one question, or split the work until you can.
