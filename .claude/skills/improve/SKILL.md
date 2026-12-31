---
name: improve
description: Turn a correction or a repeated problem into a lasting change, and prove that it helped. Use when the user corrects work, says "always" or "never", or at the end of the week.
---
# Improve

This is how the agent evolves. It changes its written methods, one at a time, and keeps only what measurably helps.

1. RECORD the correction in the store's `lessons.md`: date, workspace, what was wrong, the rule in one line. Do this in the same turn.
2. PLACE it where it will be enforced, in the strongest form that fits:
   - a fixed phrase, number or format: a rule in the workspace's `rules.json`, which the gate then enforces;
   - a fact: the workspace's `context.md`, with the date and who said so;
   - a method: the playbook;
   - a new kind of job done three times by hand: a new playbook.
3. TEST. Add the failure as a case in `evals/`. Run the tests before and after. For a playbook or agent change run the affected cases at least twice each, because one run proves little.
4. KEEP the change only if the score rises and nothing else falls. Method changes go through a pull request that the user merges. Never edit your own safety rules in `tools/guard.py` or `.claude/settings.json` without the user asking for that change.
5. PRUNE. If a lesson is now enforced by a rule or a playbook, remove it from `lessons.md`. Keep that file under 40 lines.

Bar: the same mistake cannot happen twice without a check failing.
