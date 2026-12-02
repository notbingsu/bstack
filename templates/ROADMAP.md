# Roadmap

<!-- Items run top to bottom. The agent works the first item that is not done and records progress on the item itself. Parked is never worked. Format rules: the run-roadmap skill. -->

## Goal

One or two sentences: what this project is and what "finished" looks like.

## Constraints

- Review: human   <!-- human | auto (auto is reserved, not built yet) -->

<!-- Keys: Review, Stack, Check (one command each, run by the verifier), Size ignore (files that do not count toward the 500-line limit: lockfiles, generated code; a name or a path pattern; recorded when an item starts), Never run, Never read, Override, Note. The builder and verifier read this section before they act. Edit it freely. -->

## Items

<!--
Add items in this shape. The example is indented so nothing parses it.
Status is todo | doing | review | done | blocked. The agent fills in Base, PR and Notes.

    ### [1] Short imperative title
    - Status: todo
    - Why: one line on what this unlocks
    - Done when: a checkable predicate, e.g. GET /health returns 200 with {"ok":true}
    - Verify: `command that exits 0 on success` (optional)
    - Base:
    - PR:
    - Notes:
-->

## Inbox

Ideas and follow-ups the agent finds. You triage them into Items.

## Parked

Not on the roadmap. The agent never works these. Move a line up into Items when you choose.
