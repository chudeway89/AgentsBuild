# Agent evals

Fixed tasks with known answers. Run before and after any change to an agent or playbook, at least twice, and keep the change only if the score rises.

1. Copy the fixture out of this folder, so the agent cannot see `answers.md`.
2. Ask the agent to do the task on the copy, with `CHIEF_STORE` set to the copy's `store`.
3. Score by hand against `answers.md` and add a row.

| Date | Case | Agent | Runs | Defects found | Key defects | True facts called false |
|---|---|---|---|---|---|---|
| 2026-12-31 | checker-report | checker.md, first version, on Opus | 2 | 12 of 12, 12 of 12 | 5 of 5, 5 of 5 | 0, 0 |

These two runs used a general agent told to follow `checker.md`, not Claude Code loading the file itself.

One case is a small set. The next cases should come from real mistakes, through the `improve` playbook.
