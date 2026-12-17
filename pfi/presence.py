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


class MotionLight:
    """Temporarily own only the base colour, never the accent or a manual edit."""
    red = {"hex": "#ff2020", "name": "PFI Motion Red"}

    def __init__(self, recovery=None):
        self.recovery = recovery
        self.original = None
        self.overridden = False
        self.showing = False
        self.transitions = 0

    def sync(self, state, request, active):
        current = state["appearance"]["base"]
        if not active:
            self.overridden = False
        if self.original is None and current == self.red and self.recovery and self.recovery.is_file():
            self.original = json.loads(self.recovery.read_text(encoding="utf8"))
        if self.original is not None and current not in (self.red, self.original):
            self.original = None
            self.overridden = active
        if self.showing and current != self.red:
            self.overridden = active
            self.original = None
        self.showing = current == self.red
        want_red = active and not self.overridden and state["hub"]["viewers"] and not state.get("presentation")
        if want_red and current != self.red:
            if self.recovery:
                self.recovery.parent.mkdir(parents=True, exist_ok=True)
                self.recovery.write_text(json.dumps(current), encoding="utf8")
            self.original = current
            target = self.red
        elif not want_red and current == self.red and self.original:
            target = self.original
        else:
            if not want_red and current != self.red:
                self.original = None
            return
        result = request("/api/command", {"type": "appearance", "base": target})
        if result["appearance"]["base"] != target:
            raise ValueError("Appearance not acknowledged")
        self.showing = target == self.red
        if self.showing:
            self.transitions += 1
        else:
            self.original = None


def notify(home: Path, trigger=False, *, light=None, active=False):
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
            if light is not None:
                light.sync(state, request, active)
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
