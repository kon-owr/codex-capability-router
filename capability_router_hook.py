"""Provide concise, offline routing hints to Codex for each submitted prompt."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROUTER = Path(__file__).with_name("capability_router.py")


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read())
        if not isinstance(event, dict):
            return 0
        prompt = str(event.get("prompt", "")).strip()
        project = str(event.get("cwd", "")).strip()
        if not prompt or not project:
            return 0
        result = subprocess.run(
            [sys.executable, str(ROUTER), "route", project, "--task", prompt, "--no-search", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=2,
        )
        if result.returncode:
            return 0
        route = json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, ValueError):
        return 0
    if route.get("task_route") == "general":
        return 0
    selected = []
    primary = route.get("primary_skill")
    if primary:
        selected.append(primary)
    selected.extend(route.get("helpers", []))
    selected.extend(f"plugin {name}" for name in route.get("plugins", []))
    mcp = route.get("mcp")
    if mcp:
        selected.append(f"MCP {mcp['id']}")
    if not selected:
        return 0
    context = "Capability router suggests for this task: " + ", ".join(selected[:3]) + ". Use only if relevant to the requested outcome."
    sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": context}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
