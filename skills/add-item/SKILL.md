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
5. **Draft it, without writing.** The roadmap drives all later work, so nothing is added until the user says yes. For each item, in order, run:

   ```
   python3 <plugin>/skills/run-roadmap/scripts/roadmap.py add --dry-run --title "<title>" --done-when "<predicate>" [--why "<why>"] [--verify "<command>"] [--notes "<note>"] [--after <id>]
   ```

   It prints the exact text that would be written, and refuses a draft that would leave the file invalid. Fix those first. Use `--after <id>` only when the user wants it to run before the items already there. When there are several items, number them in your reply from the id the first dry run prints, one after another.
6. **Ask, and wait.** Show every drafted item exactly as it will appear in `ROADMAP.md`, in run order. Name each assumption you made, especially in a `Done when`. Then ask with `AskUserQuestion`, one question, with these options and the first marked as recommended:
   - **Add as drafted (Recommended)**
   - **Change something**: the user says what. Redraft from step 4 and ask again.
   - **Cancel**: add nothing.

   Add nothing before the answer. A user's original request to "add this" is not the confirmation, because it came before they saw the predicate. Each time the skill runs, ask again, even for a repeat of an earlier request. If there is nobody to ask (a headless run, a `/loop` tick, no `AskUserQuestion`), do not add anything: print the drafts and stop with `needs input: confirm these items before they are added`.
7. **Add, once confirmed.** Run the same commands without `--dry-run`, in order. When there are several, pass `--after <the id just printed>` for each one after the first so they stay together. Never edit `ROADMAP.md` by hand. If the roadmap changed since the draft and an add is refused, redraft and ask again.
8. **Reply.** For each item that was added: its id and title. Say how to change one: `roadmap.py set <id> done-when "<new>"`. Then say the next command: `/bstack:run-roadmap`.

## Reordering

You are the only way the order of existing items changes. `/bstack:run-roadmap` never reorders, and nobody edits `ROADMAP.md` by hand. Use this when the user wants an item to run earlier or later.

1. **Dry run.** `python3 <plugin>/skills/run-roadmap/scripts/roadmap.py move <id> --before <id> | --after <id> | --first --dry-run`. It prints the order that would result. It moves the item with its parts and never renumbers. It refuses an item that has a branch, a PR or a landed commit, a place above an item that is `doing` or `review`, and any result that fails lint. Read the reason aloud to the user when it refuses.
2. **Ask, and wait.** Show the resulting order and ask with `AskUserQuestion`, as in step 6, with **Move as shown (Recommended)**, **Change something** and **Cancel**. Confirm every move first, every time the skill runs. With nobody to ask, move nothing and stop with `needs input: confirm this move before it is made`.
3. **Move, once confirmed.** Run the same command without `--dry-run`.

A new item that must run before others: add it first (steps 5 to 7), then dry-run the move for its new id and ask again, because the user has not yet seen the new position.

## Never

- Move a line from Inbox or Parked into Items on your own. If the user points at one, add it as a new item from what they said, and leave the original line for them to delete.
- Change an item that has started. Only items with no branch are fair game, and only if the user asks. `roadmap.py status` tells you which.
- Move an item the user has not seen at its new place and confirmed in this run of the skill.
- Add an item the user has not seen in its final form and confirmed in this run of the skill.
- Start building, run the project's checks, or start a server to test your predicate. You read the code. You do not run it.
- Write a predicate you cannot imagine a command settling. Ask the one question, or split the work until you can.
