# Roadmap

<!-- Items run top to bottom. The agent works the first item that is not done, as read from git. Parked is never worked. Format rules: the run-roadmap skill. -->

## Goal

One or two sentences: what this project is and what "finished" looks like.

## Constraints

- Review: human   <!-- human | auto (auto is reserved, not built yet) -->

<!-- Keys: Review, Tracker (git, the default; linear and notion are not built and fall back to git), Stack, Check (one command each, run by the verifier), Size ignore (files that do not count toward the 500-line limit: lockfiles, generated code; a name or a path pattern; recorded when an item starts), Never run, Never read, Override, Note. The builder and verifier read this section before they act. Edit it freely. -->

## Items

<!--
Add items in this shape. The example is indented so nothing parses it.
Status is not written here: it is read from git (no branch is todo, a branch is doing, an open PR is review, a merged PR is done).
To pause an item, add `- Status: blocked` and a Notes line saying why. Set it to `todo` to unblock.

    ### [1] Short imperative title
    - Why: one line on what this unlocks
    - Done when: a checkable predicate, e.g. GET /health returns 200 with {"ok":true}
    - Verify: `command that exits 0 on success` (optional)
    - Notes: (optional)
-->

## Inbox

Ideas and follow-ups the agent finds. You triage them into Items.

## Parked

Not on the roadmap. The agent never works these. Move a line up into Items when you choose.
