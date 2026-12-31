#!/usr/bin/env python3
"""Claude Code hook. Before a tool runs: hold outward actions for a yes, and keep
secrets and private facts out of this public repository. After a file is written
in the store's outputs folder: run the gate and tell the model what it found.

This catches slips. It is not a sandbox: patterns cannot recognise every command
that sends or deletes, so the rule in CLAUDE.md about waiting for a yes still applies."""
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate  # noqa: E402
import store as private_store  # noqa: E402

REPO = private_store.REPO
SECRET = next(r["pattern"] for r in gate.BUILT_IN if r["id"] == "secret")

# Words in a connector tool's name that mean something leaves, commits or disappears.
OUTWARD = {"send", "reply", "forward", "post", "publish", "share", "invite", "respond", "pay", "buy", "purchase",
           "invoice", "invoices", "delete", "trash", "remove", "cancel", "approve", "transfer", "deploy", "comment",
           "payment", "deployment", "promote", "updater", "spam", "campaigns", "collaborators", "calls",
           "issue", "pull", "merge", "push", "fork", "release", "repository"}
SAFE_START = {"get", "list", "read", "search", "find", "fetch", "query", "describe", "preview", "download"}
# The user's own chat with the assistant and its memory are not the outside world.
OWN = re.compile(r"^mcp__(hearthbot|memory|claude-code-remote)__")
OUTWARD_SHELL = re.compile(r"\bcurl\b.*\s(-[a-zA-Z]*[dFT]|--(data|form|json|upload-file)|(-[a-zA-Z]*X|--request)[\s=]*['\"]?(?i:POST|PUT|PATCH|DELETE))"
                           r"|\bwget\b.*\s--(post-|body-|method[\s=]*['\"]?(?i:POST|PUT|PATCH|DELETE))"
                           r"|\b(sendmail|mailx?)\b|\bfind\b.*\s-delete\b"
                           r"|(?<![\w-])rm\b[^;&|\n]*\s(-[a-zA-Z]*[rR]|--recursive)"
                           r"|(?i:\b(Invoke-(WebRequest|RestMethod)|iwr|irm)\b.*\s-(Method\s+['\"]?(POST|PUT|PATCH|DELETE)|Body|InFile|Form)\b"
                           r"|\bSend-MailMessage\b|\b(Remove-Item|ri|rm|rmdir|rd|del)\b[^;|\n]*\s-Rec)", re.S)


# Pushes that delete or overwrite what is already published.
FORCED_PUSH = re.compile(r"\bgit\b[^;&|\n]*\bpush\b[^;&|\n]*\s(-[a-zA-Z]*[df]|--(delete|force|mirror|prune)|['\"]?[:+][\w/])")


# Git commands that throw away work with no way back.
DISCARD = re.compile(r"\bgit\b[^;&|\n]*\s(clean\b[^;&|\n]*\s(-[a-zA-Z]*f|--force)|reset\b[^;&|\n]*\s--hard|stash\s+(drop|clear)"
                     r"|branch\b[^;&|\n]*\s-[a-zA-Z]*D|checkout\b[^;&|\n]*\s(--\s|-f\b|--force|\.(\s|$))|restore\s(?!--staged\b))")


def is_outward(tool):
    if OWN.match(tool):
        return False
    words = re.split(r"[_\-\s]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", tool.split("__")[-1]).lower())
    server = tool.split("__")[1].lower().split("_") if tool.count("__") >= 2 else []
    while words and words[0] in server + ["outlook", "sharepoint", "notion", "boards", "asset", "social", "media"]:
        words = words[1:]
    if not words or words[0] in SAFE_START or words[-1] == "read":
        return False
    # Anything written to GitHub can be public at once.
    if "github" in server:
        return True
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


NO_LIST = "The list of private terms was not found, so this could not be checked for private facts."


def private_term_in(text):
    return next((t for t in private_terms() or [] if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text, re.I)), None)


def leak(text):
    if re.search(SECRET, text):
        return "It contains what looks like a secret key."
    term = private_term_in(text)
    return term and f"It contains a private term ({term!r}), and this repository is public. Put it in the private store."


def inside_repo(path):
    try:
        rel = Path(path).resolve().relative_to(REPO)
    except (ValueError, OSError):
        return False
    home = private_store.find()
    in_store = home and Path(path).resolve().is_relative_to(home.resolve())
    return rel.parts[:1] != ("private",) and not in_store


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, errors="replace").stdout


def unpublished(cmd):
    """Everything a commit or push could publish: the added text, and the files that hold no readable text."""
    # A push can carry any local branch or tag, not only the one checked out.
    refs = ["HEAD"] + (["--all"] if "--mirror" in cmd else ["--branches", "--tags"] if re.search(r"\bpush\b", cmd) else [])
    # Anything else the push names: a commit, or a ref that is neither a branch nor a tag.
    for part in re.findall(r"\bpush\b([^;&|\n]*)", cmd):
        names = [w.strip("'\"+").split(":")[0] for w in part.split()]
        refs += [n for n in names if n and not n.startswith("-") and git("rev-parse", "--verify", "--quiet", n + "^{commit}")]
    plain = ("--no-color", "--no-ext-diff", "--no-textconv", "--no-renames")
    added, opaque = [], set()
    # Staged and working copies can differ, and either can be what gets committed.
    for source in (("diff", "--cached"), ("diff", "HEAD"), ("log", "--format=", *refs, "--not", "--remotes")):
        added += [l for l in git(*source, "-p", *plain, "--").splitlines() if l.startswith("+")]
        for entry in git(*source, "--numstat", "-z", *plain, "--").split("\0"):
            if entry.strip().startswith("-\t-\t"):
                opaque.add(entry.strip().split("\t", 2)[2])
    added.append(git("log", "--format=%B", *refs, "--not", "--remotes", "--"))
    if re.search(r"\bpush\b", cmd):
        added += [git("for-each-ref", "--format=%(refname:short)"), git("for-each-ref", "--format=%(contents)", "refs/tags")]
    for name in git("ls-files", "-o", "--exclude-standard", "-z").split("\0"):
        if name and (REPO / name).is_file():
            raw = (REPO / name).read_bytes()
            if b"\0" in raw:
                opaque.add(name)
            else:
                added += [name, raw.decode("utf-8", "replace")]
    return "\n".join(added), sorted(opaque)


def before(tool, data, cwd):
    if tool.startswith("mcp__"):
        if re.search(SECRET, json.dumps(data, ensure_ascii=False)):
            return "deny", "The request contains what looks like a secret key."
        if is_outward(tool):
            return "ask", "This leaves the workspace, commits someone, or deletes something. It needs a yes for this exact item."
        return None
    if tool in ("WebSearch", "WebFetch"):
        asked = json.dumps(data, ensure_ascii=False)
        if re.search(SECRET, asked):
            return "deny", "The request contains what looks like a secret key."
        if private_terms() is None:
            return "ask", NO_LIST
        term = private_term_in(asked)
        # Looking up the user's own public pages can be the task, so this asks rather than refuses.
        return ("ask", f"This would send a private term ({term!r}) to a website.") if term else None
    if tool in ("Bash", "PowerShell"):
        cmd = data.get("command", "")
        if re.search(SECRET, cmd):
            return "deny", "The command contains what looks like a secret key."
        if re.search(r"\bgit\b[^;&|\n]*\b(commit|push)\b", cmd):
            if private_terms() is None:
                return "ask", NO_LIST
            added, opaque = unpublished(cmd)
            why = leak(added + "\n" + cmd)
            if why:
                return "deny", why
            if opaque:
                return "ask", "These files cannot be checked for private facts, and this repository is public: " + ", ".join(opaque[:10])
            if FORCED_PUSH.search(cmd):
                return "ask", "This push deletes or overwrites something already published."
        if DISCARD.search(cmd):
            return "ask", "This throws away work that cannot be brought back."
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
        if why:
            return "deny", why
        return ("ask", NO_LIST) if private_terms() is None else None
    return None


def after(data, cwd):
    home = private_store.find()
    path = (Path(cwd) / (data.get("file_path") or data.get("notebook_path") or "")).resolve()
    if not home:
        return None
    try:
        workspace = path.relative_to(home.resolve() / "outputs").parts[0]
    except (ValueError, IndexError):
        return None
    if workspace not in private_store.workspaces(home):
        return f"Not checked: {workspace!r} is not a workspace, so its rules are unknown. Save the file under a listed one."
    try:
        findings = gate.check(gate.read_text(path), private_store.rules(home, workspace), "public")
    except (ValueError, OSError, re.error, zipfile.BadZipFile) as e:
        return f"Not checked: {e}"
    if not findings:
        return None
    lines = [f"line {f['line']}: \"{f['found']}\" {f['why']}" for f in findings[:12]]
    if len(findings) > 12:
        blocking = sum(f["level"] == "block" for f in findings[12:])
        lines.append(f"and {len(findings) - 12} more, {blocking} of them blocking. Run tools/gate.py on the file to see them all.")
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
