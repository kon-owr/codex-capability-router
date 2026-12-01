"""Route Codex tasks to installed Skills, plugins and MCPs; search missing items on demand."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SCRIPT_ROOT = Path(__file__).resolve().parent
INSTALLED_HOME = SCRIPT_ROOT.parent if SCRIPT_ROOT.name == "scripts" and (SCRIPT_ROOT.parent / "capability-router/routes.json").is_file() else Path.home() / ".codex"
CODEX_HOME = Path(os.environ.get("CODEX_HOME", INSTALLED_HOME)).expanduser().resolve()
ROUTES_PATH = CODEX_HOME / "capability-router" / "routes.json"
DEFAULT_ROUTES_PATH = SCRIPT_ROOT / "routes/default.json"
PLUGIN_INVENTORY_CACHE_PATH = CODEX_HOME / "capability-router" / "cache" / "plugin-inventory.json"
PLUGIN_INVENTORY_CACHE_VERSION = 1
PLUGIN_MARKETS = ("openai-primary-runtime", "openai-bundled", "openai-curated")
HISTORY_PATH = CODEX_HOME / "capability-router" / "history.jsonl"


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default


def read_toml(path: Path):
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def skill_name(path: Path) -> str:
    try:
        text = (path / "SKILL.md").read_text(encoding="utf-8-sig")
    except OSError:
        return path.name
    match = re.search(r"(?m)^name:\s*[\"']?([^\r\n\"']+)", text)
    return match.group(1).strip() if match else path.name


def skill_inventory(project: Path, home: Path = CODEX_HOME) -> dict[str, dict]:
    roots = [
        (home / "skills", "user-global"),
        (home / "skills" / ".system", "system"),
        (Path.home() / ".agents" / "skills", "user-global"),
        (project / ".agents" / "skills", "project"),
        (project / ".codex" / "skills", "project"),
        (project / ".claude" / "skills", "project-compatible"),
    ]
    found: dict[str, dict] = {}
    for root, scope in roots:
        if not root.is_dir():
            continue
        for folder in root.iterdir():
            if (folder / "SKILL.md").is_file():
                name = skill_name(folder)
                found.setdefault(name, {"name": name, "scope": scope, "path": str(folder)})
    return found


def codex_binary() -> str | None:
    override = os.environ.get("CODEX_ROUTER_CODEX")
    if override:
        return shutil.which(override)
    candidates = []
    if os.name == "nt" and (local_app_data := os.environ.get("LOCALAPPDATA")):
        candidates = list((Path(local_app_data) / "OpenAI" / "Codex" / "bin").glob("*/codex.exe"))
    if candidates:
        return str(max(candidates, key=lambda path: path.stat().st_mtime))
    return shutil.which("codex")


def _seconds_setting(value, default: int) -> float:
    if type(value) not in (int, float):
        return float(default)
    try:
        seconds = float(value)
    except OverflowError:
        return float(default)
    return seconds if math.isfinite(seconds) and seconds >= 0 else float(default)


def _plugin_binary_key(binary: str) -> str:
    return os.path.normcase(str(Path(binary).expanduser().resolve()))


def _read_plugin_inventory_cache(cache_path: Path, binary_key: str) -> dict | None:
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get("version") != PLUGIN_INVENTORY_CACHE_VERSION:
        return None
    if payload.get("binary") != binary_key:
        return None
    if type(payload.get("fetched_at")) not in (int, float):
        return None
    plugins = payload.get("plugins")
    if not isinstance(plugins, dict) or not all(
        key and isinstance(item, dict) and item.get("id") == key
        and isinstance(item.get("enabled"), bool)
        and (item.get("source") is None or isinstance(item["source"], str))
        for key, item in plugins.items()
    ):
        return None
    return payload


def _write_plugin_inventory_cache(cache_path: Path, binary_key: str, fetched_at: float, plugins: dict[str, dict]) -> bool:
    temporary_path = None
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=cache_path.parent,
            prefix=cache_path.name + ".", suffix=".tmp", delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump({
                "version": PLUGIN_INVENTORY_CACHE_VERSION,
                "binary": binary_key,
                "fetched_at": fetched_at,
                "plugins": plugins,
            }, temporary_file, ensure_ascii=False)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        for attempt in range(3):
            try:
                os.replace(temporary_path, cache_path)
                break
            except PermissionError:
                if os.name != "nt" or attempt == 2:
                    raise
                time.sleep(0.015 * (attempt + 1))
        return True
    except OSError:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
        return False


def plugin_inventory(
    binary: str | None,
    *,
    cache_path: Path | None = None,
    ttl_seconds: int | float = 60,
    stale_if_error_seconds: int | float = 300,
    force_refresh: bool = False,
    cache_status: dict | None = None,
) -> dict[str, dict]:
    def set_status(state: str) -> None:
        if cache_status is not None:
            cache_status["state"] = state

    if not binary:
        set_status("unavailable")
        return {}

    ttl = _seconds_setting(ttl_seconds, 60)
    stale_if_error = _seconds_setting(stale_if_error_seconds, 300)
    cache_enabled = ttl > 0
    cache_file = cache_path or PLUGIN_INVENTORY_CACHE_PATH
    binary_key = _plugin_binary_key(binary)
    now = time.time()
    cached = _read_plugin_inventory_cache(cache_file, binary_key) if cache_enabled else None
    if cached and not 0 <= cached["fetched_at"] <= now:
        cached = None

    if cached and not force_refresh and now - cached["fetched_at"] < ttl:
        set_status("hit")
        return cached["plugins"]

    try:
        result = subprocess.run(
            [binary, "plugin", "list", "--json"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=25,
        )
        result.check_returncode()
        payload = json.loads(result.stdout)
        if not isinstance(payload, dict) or not isinstance(payload.get("installed"), list):
            raise ValueError("Codex plugin list returned an invalid payload")
        found = {}
        for item in payload["installed"]:
            if not isinstance(item, dict) or not isinstance(item.get("pluginId"), str) or not item["pluginId"]:
                raise ValueError("Codex plugin list returned an invalid plugin ID")
            plugin_id = item["pluginId"]
            enabled = item.get("enabled", False)
            source = item.get("source")
            source_path = source.get("path") if isinstance(source, dict) else None
            if not isinstance(enabled, bool) or (source_path is not None and not isinstance(source_path, str)):
                raise ValueError("Codex plugin list returned invalid plugin metadata")
            found[plugin_id] = {"id": plugin_id, "enabled": enabled, "source": source_path}
    except (OSError, subprocess.SubprocessError, ValueError):
        if cached and stale_if_error > 0 and 0 <= time.time() - cached["fetched_at"] < ttl + stale_if_error:
            set_status("stale")
            return cached["plugins"]
        set_status("unavailable")
        return {}

    if cache_enabled:
        set_status("refreshed" if _write_plugin_inventory_cache(cache_file, binary_key, now, found) else "refreshed-uncached")
    else:
        set_status("disabled")
    return found


def add_plugin_skills(skills: dict[str, dict], plugins: dict[str, dict]) -> None:
    for plugin in plugins.values():
        if not plugin.get("enabled") or not plugin.get("source"):
            continue
        package = plugin["id"].split("@")[0]
        root = Path(plugin["source"]) / "skills"
        if not root.is_dir():
            continue
        for folder in root.iterdir():
            if not (folder / "SKILL.md").is_file():
                continue
            name = skill_name(folder)
            skills.setdefault(f"{package}:{name}", {"name": f"{package}:{name}", "scope": "plugin", "path": str(folder)})


def mcp_inventory(project: Path, home: Path = CODEX_HOME) -> dict[str, dict]:
    global_servers = read_toml(home / "config.toml").get("mcp_servers", {})
    project_servers = read_toml(project / ".codex" / "config.toml").get("mcp_servers", {})
    result = {}
    for name in set(global_servers) | set(project_servers):
        item = project_servers.get(name, global_servers.get(name, {}))
        scope = "project" if name in project_servers else "global"
        result[name] = {"scope": scope, "enabled": item.get("enabled", True), "required": item.get("required", False)}
    return result


def project_signals(project: Path, rules: dict) -> list[str]:
    signals = []
    for signal, markers in rules.get("project_signals", {}).items():
        if any((project / marker).exists() for marker in markers):
            signals.append(signal)
    package = read_json(project / "package.json")
    frontend_dependencies = {"react", "react-dom", "next", "vite", "vue", "svelte", "@angular/core", "astro"}
    declared = set(package.get("dependencies", {})) | set(package.get("devDependencies", {}))
    if declared & frontend_dependencies and "frontend" not in signals:
        signals.append("frontend")
    if not package and any(project.glob("*.py")) and "python" not in signals:
        signals.append("python")
    return signals


def apply_project_skill_scope(project: Path, selected_names: list[str], skills: dict[str, dict], token_budget: int = 3000) -> dict:
    """Copy chosen user Skills and scope discovery through Codex project config."""
    project_skills = project / ".agents" / "skills"
    pending_copies: list[tuple[Path, Path]] = []
    selected_paths: dict[str, str] = {}
    for name in selected_names:
        item = skills.get(name)
        if not item:
            continue
        source = Path(item["path"])
        if item["scope"] == "user-global":
            destination = project_skills / source.name
            if destination.exists() and destination.resolve() != source.resolve():
                if not (destination / "SKILL.md").is_file():
                    raise FileExistsError(f"Project Skill destination is not a Skill: {destination}")
            elif not destination.exists():
                pending_copies.append((source, destination))
            selected_paths[name] = str(destination / "SKILL.md")
        else:
            selected_paths[name] = str(source / "SKILL.md")

    config_path = project / ".codex" / "config.toml"
    original = config_path.read_text(encoding="utf-8-sig") if config_path.exists() else ""
    parsed = tomllib.loads(original)
    skills_table = parsed.get("skills", {})
    if not isinstance(skills_table, dict):
        raise ValueError("Project config skills setting must be a table")
    if "config" in skills_table and not isinstance(skills_table["config"], list):
        raise ValueError("Project skills.config must be an array of tables")
    managed_block = re.compile(r"(?ms)^# capability-router-managed-begin\s*\n.*?^# capability-router-managed-end\s*\n?")
    text = managed_block.sub("", original)
    skills_header = re.search(r"(?m)^\[skills\][ \t]*(?:#.*)?$", text)
    if skills_header:
        if "max_context_tokens" not in skills_table:
            pos = skills_header.end()
            text = text[:pos] + f"\nmax_context_tokens = {token_budget}" + text[pos:]
    else:
        text = text.rstrip() + f"\n\n[skills]\nmax_context_tokens = {token_budget}\n"

    overrides = []
    selected_source_paths = {str(Path(value).resolve()) for value in selected_paths.values()}
    for name, item in skills.items():
        if item["scope"] not in {"user-global", "plugin", "project"}:
            continue
        source_path = Path(item["path"]) / "SKILL.md"
        if not source_path.is_file():
            continue
        resolved = str(source_path.resolve())
        enabled = item["scope"] in {"plugin", "project"} and resolved in selected_source_paths
        overrides.append((str(source_path), enabled))
    for name, path in selected_paths.items():
        if skills[name]["scope"] == "user-global":
            overrides.append((path, True))

    managed_lines = ["# capability-router-managed-begin"]
    for path, enabled in overrides:
        managed_lines.extend(["", "[[skills.config]]", f"path = {json.dumps(path, ensure_ascii=False)}", f"enabled = {str(enabled).lower()}"])
    managed_lines.extend(["", "# capability-router-managed-end", ""])
    text = text.rstrip() + "\n\n" + "\n".join(managed_lines)
    verified = tomllib.loads(text).get("skills", {})
    if verified.get("max_context_tokens") != skills_table.get("max_context_tokens", token_budget):
        raise ValueError("Project Skill catalog budget did not persist")
    actual = {str(Path(item["path"]).resolve()): item["enabled"] for item in verified.get("config", []) if isinstance(item, dict) and "path" in item}
    for path, enabled in overrides:
        if actual.get(str(Path(path).resolve())) is not enabled:
            raise ValueError(f"Project Skill scope did not persist: {path}")
    for source, destination in pending_copies:
        shutil.copytree(source, destination)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(text, encoding="utf8")
    return {"copied_project_skills": [str(destination) for _, destination in pending_copies], "enabled_skill_paths": [path for path, enabled in overrides if enabled], "disabled_global_skill_paths": [path for path, enabled in overrides if not enabled], "catalog_token_budget": verified["max_context_tokens"], "config": str(config_path)}


def choose_route(task: str, project: Path, rules: dict, skills: dict, plugins: dict, mcps: dict) -> dict:
    normalized = task.casefold()
    matches = []
    for route in rules.get("routes", []):
        terms = [term for term in route.get("terms", []) if term.casefold() in normalized]
        if terms:
            matches.append((len(max(terms, key=len)), route))
    selected = max(matches, key=lambda row: row[0])[1] if matches else {}
    signals = project_signals(project, rules)
    project_work_terms = ("implement", "fix", "debug", "test", "build", "change", "refactor", "实现", "修复", "开发", "修改", "测试", "调试")
    is_project_work = any(term in normalized for term in project_work_terms)
    if not selected and is_project_work:
        for signal in signals:
            selected = next((r for r in rules.get("routes", []) if signal in r.get("project_signals", {})), {})
            if selected:
                break
    if not selected and is_project_work and any((project / marker).exists() for marker in (".git", "pyproject.toml", "package.json", "Cargo.toml", "go.mod")):
        selected = next((r for r in rules.get("routes", []) if r["id"] == "implementation"), {})

    if selected.get("id") == "implementation" and "python" in project_signals(project, rules):
        selected = {**selected, "helpers": list(dict.fromkeys([*selected.get("helpers", []), "python-patterns"]))}

    primary = selected.get("primary")
    helpers = list(selected.get("helpers", []))[:2]
    packages = list(selected.get("plugins", []))
    requested_mcp = selected.get("mcp")
    cli = selected.get("cli")
    missing = []
    if primary and primary not in skills:
        missing.append({"kind": "skill", "id": primary, "search": f'capability_router.py search skill "{primary}"'})
    for helper in helpers:
        if helper not in skills:
            missing.append({"kind": "skill", "id": helper, "search": f'capability_router.py search skill "{helper}"'})
    for package in packages:
        if package not in plugins:
            missing.append({"kind": "plugin", "id": package, "state": "not-installed", "search": f'capability_router.py search plugin "{package.split("@")[0]}"'})
        elif not plugins[package]["enabled"]:
            missing.append({"kind": "plugin", "id": package, "state": "installed-disabled", "search": None})
    selected_mcp = None
    if requested_mcp:
        configured = mcps.get(requested_mcp)
        project_bound = requested_mcp in {"codegraph", "chrome-devtools"}
        if configured and configured["enabled"] and (not project_bound or configured["scope"] == "project"):
            selected_mcp = {"id": requested_mcp, **configured}
        elif configured and project_bound:
            missing.append({"kind": "mcp", "id": requested_mcp, "state": "configured-global-project-binding-required", "search": None, "scope": "project"})
        elif configured:
            missing.append({"kind": "mcp", "id": requested_mcp, "state": "configured-disabled", "search": None, "scope": configured["scope"]})
        else:
            missing.append({"kind": "mcp", "id": requested_mcp, "state": "not-configured", "search": f'capability_router.py search mcp "{requested_mcp}"', "scope": "project" if project_bound else "configured"})
    if cli and not shutil.which(cli):
        missing.append({"kind": "cli", "id": cli, "search": f'capability_router.py search mcp "{cli}"'})
    return {
        "project": str(project), "traits": signals, "task_route": selected.get("id", "general"),
        "primary_skill": primary if primary in skills else None,
        "helpers": [name for name in helpers if name in skills],
        "plugins": [name for name in packages if name in plugins and plugins[name]["enabled"]],
        "mcp": selected_mcp, "cli": cli if cli and shutil.which(cli) else None,
        "missing_capabilities": missing,
        "verify": selected.get("verify", "Check the requested output."),
        "note": "Recommendations do not install or enable capabilities. Review project MCP configuration before applying it."
    }


def record_success(history_path: Path, project: str, family: str, turn_id: str, verification: str) -> dict:
    if verification != "passed":
        return {"recorded": False, "reason": "verification-not-passed"}
    project_id = hashlib.sha256(str(Path(project).resolve()).casefold().encode("utf-8")).hexdigest()
    family_id = re.sub(r"[^a-z0-9-]+", "-", family.casefold()).strip("-")[:80]
    if not family_id or not turn_id:
        raise ValueError("family and turn_id are required")
    entries = []
    try:
        entries = [json.loads(line) for line in history_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except FileNotFoundError:
        pass
    if any(item.get("turn_id") == turn_id for item in entries):
        return {"recorded": False, "reason": "duplicate-turn"}
    entries.append({"project_id": project_id, "family": family_id, "turn_id": turn_id, "verification": verification})
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in entries), encoding="utf-8")
    count = sum(item.get("project_id") == project_id and item.get("family") == family_id for item in entries)
    projects = {item.get("project_id") for item in entries if item.get("family") == family_id}
    return {"recorded": True, "verified_count": count, "recommend_skill": count == 2, "recommend_global_skill": len(projects) >= 2}



def search_candidates(kind: str, query: str, binary: str | None, limit: int = 5) -> list[dict]:
    if kind == "skill":
        command = shutil.which("npx.cmd") or shutil.which("npx")
        if not command:
            return [{"error": "npx unavailable", "catalog": "https://skills.sh/"}]
        if os.name == "nt" and Path(command).suffix.lower() in {".cmd", ".bat"}:
            if not re.fullmatch(r"[\w .:@/-]+", query) or query.lstrip().startswith("-"):
                return [{"error": "Use a Skill search term with letters, numbers, spaces, or ._:@/-"}]
        try:
            result = subprocess.run([command, "--yes", "skills", "find", query], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        except (OSError, subprocess.TimeoutExpired) as error:
            return [{"error": str(error)}]
        candidates = []
        for line in (result.stdout or "").splitlines():
            value = line.strip()
            if " installs" in value.lower() or value.startswith("└ https://skills.sh/"):
                candidates.append({"result": value})
        return candidates[:limit]
    if kind == "plugin":
        if not binary:
            return [{"error": "Codex CLI unavailable"}]
        try:
            result = subprocess.run([binary, "plugin", "list", "--available", "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
            payload = json.loads(result.stdout)
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
            return [{"error": str(error)}]
        terms = query.casefold().split()
        ranked = []
        for item in payload.get("available", []):
            haystack = json.dumps(item, ensure_ascii=False).casefold()
            score = sum(term in haystack for term in terms)
            if score:
                ranked.append((score, item))
        ranked.sort(key=lambda pair: (-pair[0], pair[1].get("pluginId", "")))
        return [item for _, item in ranked[:limit]]
    def fetch(term: str):
        endpoint = "https://registry.modelcontextprotocol.io/v0.1/servers?" + urlencode({"search": term, "version": "latest"})
        request = Request(endpoint, headers={"Accept": "application/json", "User-Agent": "codex-capability-router/1.0"})
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read(1_500_001)).get("servers", [])
    try:
        results = fetch(query)
        if not results and len(query.split()) > 1:
            results = fetch("-".join(query.split()))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        return [{"error": str(error)}]
    terms = query.casefold().replace("-", " ").replace("_", " ").split()
    ranked = []
    for item in results:
        server = item.get("server", item)
        name = str(server.get("name", "")).casefold().replace("-", " ").replace("_", " ")
        title = str(server.get("title", "")).casefold()
        description = str(server.get("description", "")).casefold()
        score = sum(3 if term in name else 2 if term in title else 1 if term in description else 0 for term in terms)
        if score:
            ranked.append((score, server))
    ranked.sort(key=lambda pair: (-pair[0], pair[1].get("name", "")))
    return [server for _, server in ranked[:limit]]


def run_search(kind: str, query: str, binary: str | None) -> int:
    results = search_candidates(kind, query, binary, limit=10)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if results else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    route = sub.add_parser("route", help="route a project task using local inventory")
    route.add_argument("project", type=Path)
    route.add_argument("--task", required=True)
    route.add_argument("--json", action="store_true")
    route.add_argument("--apply", action="store_true", help="copy selected user Skills into project scope and write a route record")
    route.add_argument("--no-search", action="store_true", help="skip online suggestions for missing capabilities")
    route.add_argument("--search", action="store_true", help="search online catalogs for missing capabilities")
    route.add_argument("--refresh-plugin-inventory", action="store_true", help="bypass the plugin inventory cache and refresh it")
    record = sub.add_parser("record", help="record a task family after verification")
    record.add_argument("project")
    record.add_argument("family")
    record.add_argument("turn_id")
    record.add_argument("verification", choices=("passed", "unverified", "failed"))
    inventory = sub.add_parser("inventory", help="show the compact local capability inventory")
    inventory.add_argument("project", type=Path, nargs="?", default=Path.cwd())
    inventory.add_argument("--refresh-plugin-inventory", action="store_true", help="bypass the plugin inventory cache and refresh it")
    search = sub.add_parser("search", help="search for a missing Skill, plugin or MCP")
    search.add_argument("kind", choices=("skill", "plugin", "mcp"))
    search.add_argument("query")
    args = parser.parse_args()
    binary = codex_binary()
    if args.command == "search":
        return run_search(args.kind, args.query, binary)
    if args.command == "record":
        print(json.dumps(record_success(HISTORY_PATH, args.project, args.family, args.turn_id, args.verification), ensure_ascii=False, indent=2))
        return 0
    project = args.project.expanduser().resolve()
    rules = read_json(ROUTES_PATH if ROUTES_PATH.exists() else DEFAULT_ROUTES_PATH)
    if not isinstance(rules, dict):
        parser.exit(1, "Route rules must contain a JSON object.\n")
    skills = skill_inventory(project)
    cache_settings = rules.get("cache", {}) if isinstance(rules, dict) else {}
    if not isinstance(cache_settings, dict):
        cache_settings = {}
    cache_status = {}
    plugins = plugin_inventory(
        binary,
        cache_path=PLUGIN_INVENTORY_CACHE_PATH,
        ttl_seconds=cache_settings.get("plugin_inventory_ttl_seconds", 60),
        stale_if_error_seconds=cache_settings.get("plugin_inventory_stale_if_error_seconds", 300),
        force_refresh=args.refresh_plugin_inventory,
        cache_status=cache_status,
    )
    add_plugin_skills(skills, plugins)
    mcps = mcp_inventory(project)
    if args.command == "inventory":
        payload = {"project": str(project), "project_traits": project_signals(project, rules), "skills": sorted(skills), "plugins": plugins, "plugin_inventory_cache": cache_status.get("state"), "mcp": mcps}
    else:
        payload = choose_route(args.task, project, rules, skills, plugins, mcps)
        if payload["missing_capabilities"] and args.search and not args.no_search:
            recommendations = []
            for missing in payload["missing_capabilities"][:3]:
                if missing.get("state") == "installed-disabled":
                    continue
                kind = missing["kind"]
                query = missing["id"].split("@")[0].replace(":", " ")
                if kind not in {"skill", "plugin", "mcp"}:
                    continue
                candidates = search_candidates(kind, query, binary, limit=3)
                recommendations.append({"kind": kind, "requested": missing["id"], "candidates": candidates})
            payload["recommendations"] = recommendations
    if args.command == "route" and args.apply:
        selected = [name for name in [payload["primary_skill"], *payload["helpers"]] if name]
        if selected:
            try:
                payload["project_skill_scope"] = apply_project_skill_scope(project, selected, skills)
            except (OSError, ValueError) as error:
                parser.exit(1, f"Unable to apply project Skill scope: {error}\n")
            target = project / ".codex" / "task-route.json"
            payload["route_record"] = str(target)
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        else:
            payload["project_skill_scope"] = {"applied": False, "reason": "no-available-skills"}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    # The Hook reads the router's JSON as UTF-8, including Windows paths.
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
