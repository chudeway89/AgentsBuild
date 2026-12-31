#!/usr/bin/env python3
"""The task board: what is owed, by when, and what it waits on. Kept in the private store.

    board.py where
    board.py list [--workspace W] [--all]
    board.py today [--date YYYY-MM-DD]         overdue, due in 7 days, ready now, waiting
    board.py add "title" --workspace W [--due D] [--waiting "who: what"] [--source S]
    board.py set ID [--due D] [--waiting "..."|--clear-waiting] [--status open|dropped]
    board.py done ID --file PATH | --note "what happened, when there is no file"
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import store as private_store  # noqa: E402


def save(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def line(t):
    parts = [f"#{t['id']}", f"[{t['workspace']}]", t["title"]]
    if t.get("due"):
        parts.append(f"(due {t['due']})")
    if t.get("waiting"):
        parts.append(f"WAITING ON {t['waiting']}")
    if t["status"] != "open":
        parts.append(t["status"].upper() + (f": {t.get('file') or t.get('note')}" if t.get("file") or t.get("note") else ""))
    return " ".join(parts)


def buckets(tasks, today):
    out = {"OVERDUE": [], "DUE IN 7 DAYS": [], "READY NOW": [], "WAITING ON SOMEONE": []}
    for t in sorted((t for t in tasks if t["status"] == "open"), key=lambda t: t.get("due") or "9999"):
        due = dt.date.fromisoformat(t["due"]) if t.get("due") else None
        if t.get("waiting"):
            out["WAITING ON SOMEONE"].append(t)
        elif due and due < today:
            out["OVERDUE"].append(t)
        elif due and due <= today + dt.timedelta(days=7):
            out["DUE IN 7 DAYS"].append(t)
        else:
            out["READY NOW"].append(t)
    return out


def main(argv=None):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("where")
    c = sub.add_parser("list"); c.add_argument("--workspace"); c.add_argument("--all", action="store_true")
    c = sub.add_parser("today"); c.add_argument("--date", type=dt.date.fromisoformat, default=dt.date.today())
    c = sub.add_parser("add"); c.add_argument("title"); c.add_argument("--workspace", required=True)
    c.add_argument("--due", type=dt.date.fromisoformat); c.add_argument("--waiting"); c.add_argument("--source")
    c = sub.add_parser("set"); c.add_argument("id", type=int); c.add_argument("--due", type=dt.date.fromisoformat)
    c.add_argument("--waiting"); c.add_argument("--clear-waiting", action="store_true")
    c.add_argument("--status", choices=["open", "dropped"])
    c = sub.add_parser("done"); c.add_argument("id", type=int); c.add_argument("--file"); c.add_argument("--note")
    a = p.parse_args(argv)

    home = private_store.find()
    if not home:
        print("The private store was not found. Set CHIEF_STORE to its folder.")
        return 2
    if a.cmd == "where":
        print(home, "| workspaces:", ", ".join(private_store.workspaces(home)))
        return 0
    path = home / "board.json"
    tasks = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []

    if a.cmd == "list":
        for t in tasks:
            if (a.all or t["status"] == "open") and a.workspace in (None, t["workspace"]):
                print(line(t))
        return 0
    if a.cmd == "today":
        for name, group in buckets(tasks, a.date).items():
            if group:
                print(name, *("  " + line(t) for t in group), sep="\n")
        return 0
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    if a.cmd == "add":
        if a.workspace not in private_store.workspaces(home):
            print("Unknown workspace. Known:", ", ".join(private_store.workspaces(home)))
            return 2
        t = {"id": max((t["id"] for t in tasks), default=0) + 1, "workspace": a.workspace, "title": a.title,
             "due": a.due and a.due.isoformat(), "waiting": a.waiting, "source": a.source,
             "status": "open", "added": now}
        tasks.append(t)
    else:
        t = next((t for t in tasks if t["id"] == a.id), None)
        if not t:
            print(f"No task #{a.id}.")
            return 2
        if a.cmd == "done":
            if not a.file and not (a.note or "").strip():
                print("Not marked done. Give --file PATH, or --note saying what happened if there is no file.")
                return 2
            # A path may be given from here or from the store.
            if a.file and not any(p.is_file() and p.stat().st_size for p in (Path(a.file), home / a.file)):
                print(f"Not marked done. There is no finished file at {a.file}.")
                return 2
            t.update(status="done", file=a.file, note=a.note, finished=now, waiting=None)
        else:
            if a.due: t["due"] = a.due.isoformat()
            if a.waiting: t["waiting"] = a.waiting
            if a.clear_waiting: t["waiting"] = None
            if a.status: t["status"] = a.status
    save(path, tasks)
    print(line(t))
    return 0


if __name__ == "__main__":
    sys.exit(main())
