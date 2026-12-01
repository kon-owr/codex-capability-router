# Installation

[简体中文](install.zh-CN.md) · [Usage](usage.md) · [Home](../README.md)

## Prerequisites

- Python 3.11+ and Git. The router uses the Python standard library.
- For automatic hints, use a local Codex CLI or desktop session that supports command Hooks. For plugin inventory, confirm your Codex executable supports `codex plugin list --json`. The optional market search uses `codex plugin list --available --json`.
- Node.js/npm is only needed for the optional `search skill` command.

On Windows the router looks first for the Codex desktop executable under `LOCALAPPDATA`, then on `PATH`. Other systems look on `PATH`. Set `CODEX_ROUTER_CODEX` to point at the intended executable when you have several Codex installations.

## Windows PowerShell

```powershell
git clone https://github.com/kon-owr/codex-capability-router.git
Set-Location codex-capability-router
python --version
python install.py --with-hook
```

The Windows Hook uses CMD syntax by default. If Codex runs your Hooks through PowerShell, install with `python install.py --with-hook --windows-shell powershell`. Use the shell selected for Hook execution, which can differ from the terminal where you run the installer. After switching the command, review its trust again.

## macOS, Linux and WSL

```sh
git clone https://github.com/kon-owr/codex-capability-router.git
cd codex-capability-router
python3 --version
python3 install.py --with-hook
```

For WSL, run the commands inside the distribution, with its Python, Codex and home directory. For a Windows desktop Codex session, use the Windows instructions.

Omit `--with-hook` for a manual CLI installation. The installer resolves `CODEX_HOME` when set, otherwise it uses `~/.codex` or Windows `%USERPROFILE%\.codex`. Use `--codex-home PATH` to select a different directory, and start Codex with the same `CODEX_HOME` when you want it to discover that directory's Hook. Under it, the installer writes two scripts into `scripts/`, adds default rules in `capability-router/routes.json` when absent, and merges the optional definition into `hooks.json`.

## Manual installation

1. Copy `capability_router.py` and `capability_router_hook.py` into the chosen Codex home's `scripts/` directory.
2. Copy `routes/default.json` to `capability-router/routes.json` in that home if you have no existing routing rules.
3. For automatic hints, add a command group under `hooks.UserPromptSubmit` in that home's `hooks.json`. Keep existing groups. Use the absolute Python executable and installed Hook paths, with appropriate quoting. For example, on POSIX:

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {"hooks": [{"type": "command", "command": "/usr/bin/python3 '/example/.codex/scripts/capability_router_hook.py'", "timeout": 5}]}
    ]
  }
}
```

On Windows set `commandWindows` to the Windows command with both paths quoted, using the JSON editor's escaping for backslashes and quotes. The installer can generate the appropriate definition. See [Codex Hooks](https://learn.chatgpt.com/docs/hooks).

## Trust and verify

Open a fresh local Codex session. In the CLI, use `/hooks` to review and trust the new definition. In a desktop session, use the available Hook review interface for the same local configuration.

From the cloned repo run:

```sh
python capability_router.py inventory . --refresh-plugin-inventory
python capability_router.py inventory .
python capability_router.py route . --task "Create a PDF" --no-search --json
```

The second inventory should report `hit` if the first succeeded and caching is enabled. For the live Hook, submit: “For an existing report, plan to generate a PDF. Do not create a file. Tell me which routing hint this turn received.” If the PDF capability is installed and available, the Hook should suggest it. If the inventory reports that the capability is missing, CLI routing can still show which rule matched.

## Upgrade, uninstall and restore

- Upgrade with `git pull` followed by the installation command used originally. Existing route rules are preserved. Compare them with the new `routes/default.json` to adopt additional rules.
- To uninstall the Hook, remove its exact command entry from `hooks.json` and remove the surrounding group only if empty. The installer records its command in `capability-router/installed-hook.json`. Restart or start a new local session.
- To remove the CLI, remove the two installed router scripts. Remove only the router's files under `capability-router/` if you no longer need its rules, cache, verified-task history or install state. Keep other entries in the Codex configuration directory.
- For rollback, copy the relevant timestamped `*.capability-router-*.bak` over the replaced file after checking for changes made since that backup. The installer prints each backup it creates.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| No Hook hint | Verify the local Codex home, inspect trust in `/hooks`, and test a task whose capability appears in `inventory`. Simple unmatched prompts are silent. |
| Inventory unavailable | Check the Codex executable and plugin-list flag. Set `CODEX_ROUTER_CODEX` to the executable that supports it. |
| Cold prompt has no hint | Try `inventory --refresh-plugin-inventory` once; the Hook allows two seconds for routing. |
| Installer rejects Hook JSON | Fix the existing JSON syntax or structure, then run the installer again. |
| Unsupported older Python | Run the installer with a Python 3.11+ executable. The Hook uses that interpreter's path. |
