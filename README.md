# Codex Capability Router

[简体中文](README.zh-CN.md) · [Installation](docs/install.md) · [Usage](docs/usage.md)

A local Python router that uses a task and the project it belongs to to suggest Codex Skills, plugins and MCP servers. Run it manually for JSON output, or register the optional Codex prompt Hook for concise hints.

## Background

Agent setups tend to accumulate capabilities that only matter to a few tasks. A browser session, a code impact analysis and a spreadsheet need different tools. This project started as a local Codex configuration that narrowed the suggestion to the task at hand and avoided querying the installed plugin list again for every prompt.

The router matches English and Chinese task terms and checks project files such as `pyproject.toml` and `package.json`. It checks locally discoverable Skills, enabled plugins and configured MCP servers, then suggests a primary Skill, up to two helpers and relevant tools. Codex decides what to use. Explicit catalog search can help fill gaps. A short disk cache lets separate Hook processes reuse the plugin inventory.

```mermaid
flowchart LR
    A["Task and project directory"] --> B["Match rules and project signals"]
    C["Skills, installed plugins, MCP config"] --> D["Check availability"]
    B --> D
    D --> E["CLI JSON or compact Codex Hook hint"]
    D --> F["Optional search for missing capabilities"]
```

## Quick start

Install Git and Python 3.11 or newer. Use `python3` where your system provides that command.

```sh
git clone https://github.com/kon-owr/codex-capability-router.git
cd codex-capability-router
python install.py --with-hook
python capability_router.py inventory .
python capability_router.py route . --task "Create a PDF" --no-search --json
```

For automatic suggestions, open a new local Codex session and review and trust the Hook using `/hooks` in the CLI. Run `python install.py` for CLI-only use. See [Installation](docs/install.md) for Windows and POSIX commands and a verification prompt.

## Compatibility

| Agent or runtime | Supported use | Verification |
| --- | --- | --- |
| Codex CLI | Local `UserPromptSubmit` Hook and manual CLI | Live inventory tested with local Codex CLI; packaged Hook contract tested directly |
| Codex desktop with local Hooks | Same Hook when the session uses the configured local Codex home | Requires Hook trust and a local Codex home; packaged prompt injection through desktop has not been exercised |
| Claude Code, Cursor and other agents | An agent that can run Python can call the router and consume its JSON | Manual interface; agent-specific integration has not been tested |
| Windows | Python 3.11+ | Local Python 3.14 verification and CI matrix |
| macOS and Linux | Python 3.11+ | CI workflow defines Python 3.11 and 3.14 matrix; hosted run pending |
| WSL | Use Linux Python and the Linux Codex environment | Covered by portable Linux design; WSL desktop interoperability has not been tested |

Python dependencies are all from the standard library. Plugin enumeration and plugin search require a Codex executable that supports the corresponding `codex plugin list` flags. Online Skill search additionally needs Node.js/npm with `npx`.

[MIT License](LICENSE)
