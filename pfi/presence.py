"""Opt-in adapter for an already running Aion Presence 0.29 companion."""
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path


def presence_home():
    configured = os.getenv("AION_PRESENCE_HOME") or os.getenv("PLUGIN_DATA") or os.getenv("CLAUDE_PLUGIN_DATA")
    if configured:
        return Path(configured)
    root = Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "plugins/data/agent-plugins"
    candidates = [p.parent for p in root.glob("*/hub.json") if p.with_name("token").is_file()]
    if len(candidates) == 1:
        return candidates[0]
    return Path.home() / ".aion-presence"


def notify(home: Path, trigger=False):
    """Return a public status only. Never forward a token, URL or hub snapshot."""
    try:
        descriptor = json.loads((home / "hub.json").read_text(encoding="utf8"))
        port = descriptor["port"]
        if descriptor["version"] != 1 or descriptor["url"] != f"http://127.0.0.1:{port}/":
            return "unavailable"
        if type(port) is not int or not 0 < port <= 65535:
            return "unavailable"
        token = (home / "token").read_text(encoding="utf8").strip()
        conn = HTTPConnection("127.0.0.1", port, timeout=.65)

        def request(path, payload=None):
            body = json.dumps(payload) if payload else None
            conn.request("POST" if payload else "GET", path, body,
                         {"x-aion-token": token, "Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError
            return json.loads(response.read(2_000_000))

        try:
            state = request("/api/state")
            if state["hub"]["id"] != descriptor["hub"]:
                return "unavailable"
            if not state["hub"]["viewers"]:
                return "no_viewer"
            if state.get("presentation"):
                return "presenting"
            if not trigger:
                return "connected"
            result = request("/api/command", {"type": "express", "expression": "attentive",
                                              "gesture": "surprise", "seconds": 1.5})
            return "accepted" if result["expression"]["gesture"] == "surprise" else "unavailable"
        finally:
            conn.close()
    except (OSError, ValueError, KeyError, TypeError, HTTPException):
        return "unavailable"
