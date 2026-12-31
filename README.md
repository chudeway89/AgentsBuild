# AgentsBuild

A chief of staff agent for one person with several jobs. It works out what is owed, does the work with a tested playbook, checks it, and stops where something would leave the building.

**This repository is public and holds methods only.** Facts, names, prices and drafts live in a private store that is not in Git.

## One agent or many?

One main agent, with two helpers. Not a swarm with an agent per work stream.

| | One agent per work stream | One agent, playbooks, two helpers |
|---|---|---|
| Context | Each knows a part; handoffs lose detail | One place holds the whole job |
| Voice and rules | Drift apart | Same everywhere |
| Cost | Anthropic reports 3 to 10 times the tokens for multi-agent setups on the same task | Extra agents only when they earn it |
| New kind of work | Build and maintain another agent | Add a one page playbook |
| Independent checking | Has to be added on top | A checker that never wrote the draft |

Anthropic's guidance points the same way: [start with one agent, and split by context rather than by role](https://claude.com/resources/articles/building-multi-agent-systems-when-and-how-to-use-them), and [prefer playbooks loaded on demand to a subagent per team](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop).

"Evolving" here means its written methods change, one tested change at a time. The model does not learn by itself.

## What is here

| Pattern | Where |
|---|---|
| Single agent | `CLAUDE.md`, the front door |
| Routing | The table in `CLAUDE.md`: one workspace, one playbook |
| Prompt chaining | The fixed steps in `.claude/skills/*` |
| Parallel work and orchestration | `.claude/agents/researcher.md`, at most 4 at once |
| Evaluator and optimiser | `.claude/agents/checker.md`, at most 3 rounds |
| Harness | `.claude/settings.json`, `tools/guard.py`, `tools/gate.py` |
| Evals | `tests/`, `evals/` |

Playbooks: brief, weekly-report, content-pack, correspondence, payer-tariffs, decision-brief, study, improve.

## The three tools

- `tools/gate.py`: fixed checks on Word, PowerPoint, Excel, PDF and text files. Banned claims, wrong weekdays, leftover gaps, secret keys. It fails loudly if it could not check.
- `tools/guard.py`: a Claude Code hook. Asks before anything is sent, posted, shared, paid or deleted through a connector. Blocks secrets everywhere and private terms in this repository.
- `tools/board.py`: the task board, with what is late, what is next and who is being waited on.

## The private store

Looked for in `$CHIEF_STORE`, then `/mnt/project-files/agents`, then `private/` (ignored by Git).

```
workspaces.json              the separate worlds, never mixed
rules.json                   rules for every workspace
<workspace>/context.md       what is true, and what to read
<workspace>/voice.md         how to write (optional)
<workspace>/calendar.md      recurring jobs and dates (optional)
<workspace>/rules.json       what the gate blocks (optional)
board.json  lessons.md  never_in_public_repo.txt  outputs/<workspace>/
```

## Limits

- `guard.py` runs only when Claude Code loads this repository's settings, which means starting the session in this folder. Elsewhere the approval rule is an instruction, and the app's own permission prompts are the enforcement.
- The gate knows phrases, not meaning. The checker covers meaning and can still miss things. Clinical, legal and financial sign off stays with people.
- The guard recognises outward actions by tool name and a few shell patterns. A new connector with unusual names needs a test case.

## Tests

`python3 -m pytest -q tests` needs `pytest` and `python-docx`. Agent evals are described in `evals/README.md`.
