# Usage

[简体中文](usage.zh-CN.md) · [Installation](install.md) · [Home](../README.md)

Run these commands from the clone, or replace the script path with the installed copy in your Codex home. Use an actual target project's path instead of `.` when running from the clone.

## Route a task

```sh
python capability_router.py route . --task "Implement a Python API feature" --no-search --json
python capability_router.py route . --task "Inspect browser network requests" --no-search --json
python capability_router.py route . --task "Create a PDF" --no-search --json
```

The strongest keyword match wins, measured by the length of the matched term. Rule order breaks ties. Code tasks with no keyword match may use project markers or the generic implementation rule. Read `task_route`, `primary_skill`, `helpers`, `plugins`, `mcp`, `missing_capabilities` and `verify` in the result. A configured MCP may still need to be started or authenticated in Codex. CodeGraph and Chrome DevTools are eligible only when configured in the project.

The Hook uses the offline route and injects up to three capability hints when matches are locally available. Codex chooses whether to use them. With cold cache, a slow inventory query can use up the Hook's two-second routing budget. Manual routing can take longer.

## Inspect inventory and refresh the cache

```sh
python capability_router.py inventory .
python capability_router.py inventory . --refresh-plugin-inventory
```

`inventory` reports the Skills the scanner found, installed plugins, and MCP entries in the global and project configuration. This describes local discovery and configuration. Actual tool visibility also depends on the Codex session.

The plugin inventory cache is stored in `capability-router/cache/plugin-inventory.json` within the Codex home. Set `cache.plugin_inventory_ttl_seconds` in `capability-router/routes.json` to adjust its 60-second lifetime. Use `0` to disable cache reads and writes. If a refresh fails, the stale entry may be used for up to another `cache.plugin_inventory_stale_if_error_seconds` seconds (default 300). The next command reads any configuration change. Use `--refresh-plugin-inventory` on `route` or `inventory` after installing or changing a plugin.

`plugin_inventory_cache` can be `hit`, `refreshed`, `refreshed-uncached` (live list read, write failed), `disabled`, `stale` or `unavailable`. When the inventory is unavailable, an empty plugin list does not establish that no plugins are installed.

## Search for a missing capability

```sh
python capability_router.py search skill "python testing"
python capability_router.py search mcp "code graph"
python capability_router.py search plugin "pdf"
python capability_router.py route . --task "Create a PDF" --search --json
```

Skill search uses the Skills CLI via `npx`, MCP search uses the MCP Registry, and plugin search uses the catalog supplied by Codex CLI. Search sends the search term to the respective service. `route --search` derives terms from missing capability IDs. Review the results and install or enable a capability using your agent's own workflow.

## Customize routing and project Skill scope

Edit `capability-router/routes.json` in your Codex home. Start with [the default rules](../routes/default.json). A rule has an `id`, a `terms` list and optionally `primary`, `helpers`, `plugins`, `mcp`, `cli`, `verify` and `project_signals`. Put project marker filenames under the top-level `project_signals`, then use the signal name in a rule's `project_signals` object to make it eligible as a fallback for code tasks. Markers are relative to the project root. The shared routing file applies to all projects under the same Codex home. To add the optional weekly report or résumé workflows, merge the entries from [custom-routes.json](../examples/custom-routes.json) into the `routes` array and install the named Skills separately.

Preview a route before using the optional write mode in a trusted project:

```sh
python capability_router.py route . --task "Implement a Python API feature" --apply --no-search --json
```

`--apply` copies selected user Skills into `.agents/skills/`, writes `.codex/task-route.json`, and creates or updates a managed block in `.codex/config.toml`. That block scopes discovered Skills, including disabling unselected Skill paths it manages. The command writes a default Skill catalog budget when it adds the setting. A route with no available Skills skips project writes. Verify effective Skill selection in your Codex session because support for project-level Skill settings varies by build. Review the resulting configuration and keep a backup or Git diff before using it in a shared repository. To revert, restore the previous project configuration and remove only copies or route records added by the command.

## Record verified recurring work

```sh
python capability_router.py record . python-api example-turn-01 passed
python capability_router.py record . python-api example-turn-02 passed
```

Use a stable family name and a different turn ID per verified task. An example turn ID is sufficient for trying the command. Only `passed` contributes to suggestions. On the second matching success in the same project the command suggests a project Skill. A family observed across two projects is a candidate for a global Skill. The local `capability-router/history.jsonl` stores a project-path hash, normalized family and turn ID. If repeated work instead depends on structured live data or controlled actions, evaluate whether an MCP interface would be useful.

An agent with a shell can run the same offline `route` command, use the JSON as advice and map the recommendations to its own tools.
