"""Install the capability router into a local Codex configuration directory."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
SCRIPTS = ("capability_router.py", "capability_router_hook.py")


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def update_file(path: Path, data: bytes, stamp: str) -> Path | None:
    old = path.read_bytes() if path.exists() else None
    if old == data:
        return None
    backup = None
    if old is not None:
        backup = path.with_name(f"{path.name}.capability-router-{stamp}.bak")
        atomic_write(backup, old)
    atomic_write(path, data)
    return backup


def hook_command(python: Path, script: Path, windows_shell: str = "cmd") -> dict[str, str | int]:
    argv = [str(python), str(script)]
    if os.name == "nt":
        if windows_shell == "powershell":
            command = "& " + " ".join("'" + value.replace("'", "''") + "'" for value in argv)
        elif any(any(char in value for char in '\n\r%"!') for value in argv):
            raise ValueError("Use Python and Codex paths without quote, percent or exclamation characters")
        else:
            command = " ".join(f'"{value}"' for value in argv)
        return {"type": "command", "command": command, "commandWindows": command, "timeout": 5}
    return {"type": "command", "command": shlex.join(argv), "timeout": 5}


def calls_router(entry: object, script: Path) -> bool:
    if not isinstance(entry, dict) or entry.get("type") != "command":
        return False
    command = entry.get("commandWindows", entry.get("command")) if os.name == "nt" else entry.get("command")
    if not isinstance(command, str):
        return False
    if os.name == "nt" and (match := re.fullmatch(r"& '((?:[^']|'')*)' '((?:[^']|'')*)'", command)):
        executable, argument = (value.replace("''", "'") for value in match.groups())
        return Path(executable).name.lower().startswith("python") and Path(argument) == script
    try:
        words = shlex.split(command, posix=os.name != "nt")
    except ValueError:
        return False
    if len(words) != 2:
        return False
    executable, argument = (word.strip('"') for word in words)
    if not Path(executable).name.lower().startswith(("python", "py.exe")):
        return False
    target = Path(argument).expanduser()
    return target.is_absolute() and target == script


def add_hook(path: Path, hook: dict, script: Path, previous: dict | None) -> bytes | None:
    current = path.read_bytes() if path.exists() else None
    payload = {"hooks": {}} if current is None else json.loads(current.decode("utf-8-sig"))
    if not isinstance(payload, dict) or not isinstance(payload.setdefault("hooks", {}), dict):
        raise ValueError("Expected a hooks object in hooks.json")
    groups = payload["hooks"].setdefault("UserPromptSubmit", [])
    if not isinstance(groups, list):
        raise ValueError("Expected a UserPromptSubmit list in hooks.json")
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            raise ValueError("Invalid UserPromptSubmit hook group")
    if any(hook == entry for group in groups for entry in group["hooks"]):
        return None
    for group in groups:
        for index, entry in enumerate(group["hooks"]):
            if (previous is not None and previous == entry) or calls_router(entry, script):
                group["hooks"][index] = hook
                return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    groups.append({"hooks": [hook]})
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def install(home: Path, with_hook: bool, windows_shell: str = "cmd") -> list[Path]:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    scripts = home / "scripts"
    rules = home / "capability-router" / "routes.json"
    updates = [(scripts / script, (ROOT / script).read_bytes()) for script in SCRIPTS]
    if not rules.exists():
        updates.append((rules, (ROOT / "routes/default.json").read_bytes()))
    if with_hook:
        state_path = rules.with_name("installed-hook.json")
        previous = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else None
        hook_path = home / "hooks.json"
        hook_script = scripts / SCRIPTS[1]
        hook = hook_command(Path(sys.executable).absolute(), hook_script, windows_shell)
        hook_data = add_hook(hook_path, hook, hook_script, previous)
        if hook_data is not None:
            updates.append((hook_path, hook_data))
        updates.append((state_path, (json.dumps(hook, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
    return [backup for path, data in updates if (backup := update_file(path, data, stamp)) is not None]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-home", type=Path, default=Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")))
    parser.add_argument("--with-hook", action="store_true", help="register the Codex UserPromptSubmit command hook")
    parser.add_argument("--windows-shell", choices=("cmd", "powershell"), default="cmd",
                        help="shell Codex uses to run the hook on Windows (default: cmd)")
    args = parser.parse_args()
    home = args.codex_home.expanduser().resolve()
    try:
        backups = install(home, args.with_hook, args.windows_shell)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Install failed: {error}\n")
    print(f"Installed router: {home / 'scripts' / SCRIPTS[0]}")
    for backup in backups:
        print(f"Backup: {backup}")
    if args.with_hook:
        print("Start a new Codex session and review the hook with /hooks.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
