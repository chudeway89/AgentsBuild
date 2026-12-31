#!/usr/bin/env python3
"""Claude Code hook. Before a tool runs: hold outward actions for a yes, and keep
secrets and private facts out of this public repository. After a file is written
in the store's outputs folder: run the gate and tell the model what it found."""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate  # noqa: E402
import store as private_store  # noqa: E402

REPO = private_store.REPO
SECRET = next(r["pattern"] for r in gate.BUILT_IN if r["id"] == "secret")

# Words in a connector tool's name that mean something leaves, commits or disappears.
OUTWARD = {"send", "reply", "forward", "post", "publish", "share", "invite", "respond", "pay", "buy", "purchase",
           "invoice", "invoices", "delete", "trash", "remove", "cancel", "approve", "transfer", "deploy", "comment",
           "payment", "deployment", "promote", "updater", "spam", "campaigns", "collaborators", "calls"}
SAFE_START = {"get", "list", "read", "search", "find", "fetch", "query", "describe", "preview", "download"}
# The user's own chat with the assistant and its memory are not the outside world.
OWN = re.compile(r"^mcp__(hearthbot|memory|claude-code-remote)__")
OUTWARD_SHELL = re.compile(r"\b(curl|wget)\b.*(\s-X\s*(POST|PUT|PATCH|DELETE)|\s--?(d|data|form|upload-file)\b)|\b(sendmail|mailx?|rm\s+-\w*r)\b", re.S)


def is_outward(tool):
    if OWN.match(tool):
        return False
    words = re.split(r"[_\-\s]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", tool.split("__")[-1]).lower())
    server = tool.split("__")[1].lower().split("_") if tool.count("__") >= 2 else []
    while words and words[0] in server + ["outlook", "sharepoint", "notion", "boards", "asset", "social", "media"]:
        words = words[1:]
    if not words or words[0] in SAFE_START:
        return False
    if "draft" in words and not OUTWARD & {words[0]}:
        return False
    if {"event", "events"} & set(words):
        return True
    return bool(OUTWARD & set(words))


def private_terms():
    home = private_store.find()
    path = home / "never_in_public_repo.txt" if home else None
    if not path or not path.is_file():
        return None
    return [t.strip() for t in path.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]


def leak(text):
    if re.search(SECRET, text):
        return "It contains what looks like a secret key."
    for term in private_terms() or []:
        if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.I):
            return f"It contains a private term ({term!r}), and this repository is public. Put it in the private store."
    return None


def inside_repo(path):
    try:
        rel = Path(path).resolve().relative_to(REPO)
    except (ValueError, OSError):
        return False
    return rel.parts[:1] != ("private",)


def before(tool, data, cwd):
    if tool.startswith("mcp__"):
        if is_outward(tool):
            return "ask", "This leaves the workspace, commits someone, or deletes something. It needs a yes for this exact item."
        return None
    if tool == "Bash":
        cmd = data.get("command", "")
        if re.search(SECRET, cmd):
            return "deny", "The command contains what looks like a secret key."
        if re.search(r"\bgit\b[^;&|\n]*\b(commit|push)\b", cmd):
            if private_terms() is None:
                return "ask", "The list of private terms was not found, so this commit to a public repository could not be checked."
            diff = subprocess.run(["git", "-C", str(REPO), "diff", "HEAD"], capture_output=True, text=True).stdout
            ahead = subprocess.run(["git", "-C", str(REPO), "log", "-p", "--not", "--remotes", "HEAD"],
                                   capture_output=True, text=True).stdout
            new = subprocess.run(["git", "-C", str(REPO), "ls-files", "-o", "--exclude-standard", "-z"],
                                 capture_output=True, text=True).stdout.split("\0")
            fresh = "".join((REPO / n).read_text(encoding="utf-8", errors="replace") for n in new if n)
            added = "\n".join(l for l in (diff + ahead).splitlines() if l.startswith("+"))
            why = leak(added + fresh + cmd)
            return ("deny", why) if why else None
        if OUTWARD_SHELL.search(cmd):
            return "ask", "This sends data out or deletes a folder."
        return None
    path = data.get("file_path") or data.get("notebook_path") or ""
    text = " ".join(str(data.get(k, "")) for k in ("content", "new_string", "new_source"))
    if re.search(SECRET, text):
        return "deny", "It contains what looks like a secret key."
    full = Path(cwd) / path
    if path and inside_repo(full):
        why = leak(text)
        return ("deny", why) if why else None
    return None


def after(data, cwd):
    home = private_store.find()
    path = (Path(cwd) / data.get("file_path", "")).resolve()
    if not home:
        return None
    try:
        workspace = path.relative_to(home.resolve() / "outputs").parts[0]
        findings = gate.check(gate.read_text(path), private_store.rules(home, workspace), "public")
    except (ValueError, OSError, IndexError):
        return None
    if not findings:
        return None
    lines = [f"line {f['line']}: \"{f['found']}\" {f['why']}" for f in findings[:12]]
    return "Gate findings if this is for the public (internal papers may be fine):\n" + "\n".join(lines)


def main():
    event = json.load(sys.stdin)
    name, data, cwd = event["tool_name"], event.get("tool_input") or {}, event.get("cwd") or "."
    if event["hook_event_name"] == "PreToolUse":
        result = before(name, data, cwd)
        if result:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                  "permissionDecision": result[0], "permissionDecisionReason": result[1]}}))
    elif event["hook_event_name"] == "PostToolUse":
        note = after(data, cwd)
        if note:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}))


if __name__ == "__main__":
    main()
