"""Finds the private store, which holds every fact this public repository must not."""
import json
import os
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CANDIDATES = ("/mnt/project-files/agents", str(REPO / "private"))


def find():
    env = os.environ.get("CHIEF_STORE")
    for place in ([env] if env else CANDIDATES):
        if (Path(place) / "workspaces.json").is_file():
            return Path(place)
    return None


def workspaces(store):
    return json.loads((store / "workspaces.json").read_text(encoding="utf-8"))


def rules(store, workspace):
    """Shared rules first, then the workspace's own."""
    found = []
    for path in (store / "rules.json", store / workspace / "rules.json"):
        if path.is_file():
            found += json.loads(path.read_text(encoding="utf-8"))
    return found
