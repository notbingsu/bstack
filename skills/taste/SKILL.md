---
name: taste
description: Bing's code taste, writing style, and controls. Read by the builder before writing code or prose, and by the parent before briefing any subagent. The verifier does not read this.
---

# Taste

One file holds every preference. Split a section into its own skill only when it passes ~80 lines or a subagent needs it alone.

Fill each section with rules that came from a real correction. Delete any rule you cannot point to a failure for.

## Code

- None yet. Add a rule only after a real correction, as a verb phrase with the failure it prevents.

## Writing

- Short declarative sentences. Lead with what changes for the reader.
- Give each claim its evidence or label it (measured, inferred, guess).

## Promoting taste to rules

Taste is guidance the builder follows. Rules are checks the verifier runs, kept in `bstack:verify`.

- When a taste rule can be checked by a command, move it to the rules table in `bstack:verify` and delete it here.
- When the same mistake shows up twice, encode it as a lint or test and add a rule row. Do not add another sentence of instruction.
- Linter and formatter config lives in the project, not here.

## Controls

**Just do it:** reversible work, local edits, running tests, reading anything.
**Always pause:** force-push, deploys, deleting data, messages to other people.
**No is an answer.** When asked "should I?", give a real judgment, not agreement.

## Subagents

- `bstack:builder` writes code and reads this file. `bstack:verifier` checks the result and reads only `bstack:verify`. Never give the verifier this file, and never give the builder the verify rules.
- The builder presents changes. The verifier presents rules, tests and evidence. The human decides.
- Every brief opens with the goal and ends with the Done-when predicate.
- Pass file paths, not pasted context.
- A fix round or retry goes to a fresh subagent with the original brief plus the prior report.
- You own the result. Read the diff before reporting it.
