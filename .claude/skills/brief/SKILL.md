---
name: brief
description: Work out what needs doing, do the parts that can be done, and report. Use for the daily brief, "what should I do next", "plan my week", or a scheduled morning run.
---
# Brief

The point is finished work, not a list. Read, decide, do one or two things, then report.

1. `python3 tools/board.py today`. Read each active workspace's `calendar.md`, which holds recurring jobs and fixed dates.
2. If connected, read the calendar for the next 7 days, and mail from people (not newsletters or alerts) since the last brief. Read only. A mailbox belongs to the workspace that `workspaces.json` gives it; if it is not listed, do not use it.
3. Add new commitments you find to the board, with the source. Mark overdue items that may already be done as a question. Never assume.
4. Look ahead: which recurring job is due to start now, given how long approval takes? Which date in the next 14 days has nothing prepared for it?
5. Pick the one or two most valuable items that wait on nobody. Do them now with their playbooks, up to the point that needs a yes. Prefer the thing whose lateness blocks other people.
6. Report in under 150 words:
   - Done: what you finished, linked.
   - Needs you: decisions only, each with your recommendation. At most 3.
   - Chase: who owes what, with the message drafted if it is overdue.
   - Next: what you will do on the next run.

If nothing changed since the last run and nothing is due, say that in one line.

Bar: every item is traceable to the board, a document or a message; nothing listed as done without a file; no more than 3 decisions.
