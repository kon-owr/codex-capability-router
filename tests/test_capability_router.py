"""Check the task router's project and intent selection without mutating files."""
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
import sys
from pathlib import Path
import tomllib
import capability_router
from capability_router import apply_project_skill_scope, choose_route


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.rules = json.loads((Path(__file__).resolve().parents[1] / 'routes/default.json').read_text(encoding='utf8'))
        self.skills = {name: {'scope': 'user-global'} for name in ['implement', 'python-patterns', 'browser-testing-with-devtools', 'documents:documents', 'career-resume-builder']}
        self.plugins = {'documents@openai-primary-runtime': {'enabled': True}, 'browser@openai-bundled': {'enabled': True}}

    def test_simple_question_does_not_select_a_skill(self):
        with tempfile.TemporaryDirectory() as directory:
            result = choose_route('Explain this phrase', Path(directory), self.rules, self.skills, self.plugins, {})
        self.assertEqual(result['task_route'], 'general')
        self.assertIsNone(result['primary_skill'])

    def test_paired_english_and_chinese_tasks_select_the_same_routes(self):
        pairs = [
            ('Inspect browser network requests', '检查浏览器网络请求', 'browser-debug'),
            ('Implement a Python API feature', '实现 Python API 功能', 'implementation'),
            ('Create a PDF', '生成 PDF 文件', 'pdf'),
        ]
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            for english, chinese, expected in pairs:
                with self.subTest(english=english, chinese=chinese):
                    first = choose_route(english, project, self.rules, self.skills, self.plugins, {})
                    second = choose_route(chinese, project, self.rules, self.skills, self.plugins, {})
                    self.assertEqual(first['task_route'], expected)
                    self.assertEqual(second['task_route'], expected)

    def test_apply_without_available_skills_does_not_write_project_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            output = StringIO()
            with patch.object(capability_router, 'ROUTES_PATH', Path(directory) / 'routes.json'), \
                 patch.object(capability_router, 'skill_inventory', return_value={}), \
                 patch.object(capability_router, 'plugin_inventory', return_value={}), \
                 patch.object(capability_router, 'mcp_inventory', return_value={}), \
                 patch.object(capability_router, 'codex_binary', return_value=None), \
                 patch.object(sys, 'argv', ['capability_router.py', 'route', str(project), '--task', 'What is a triangle?', '--apply', '--no-search']), \
                 redirect_stdout(output):
                self.assertEqual(capability_router.main(), 0)
            self.assertFalse((project / '.codex/config.toml').exists())
            self.assertFalse((project / '.codex/task-route.json').exists())
            payload = json.loads(output.getvalue())
        self.assertEqual(payload['project_skill_scope']['reason'], 'no-available-skills')

    def test_python_project_selects_python_skill(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project/'pyproject.toml').write_text('[project]\nname="sample"\n')
            result = choose_route('Fix a typo', project, self.rules, self.skills, self.plugins, {})
        self.assertEqual(result['task_route'], 'python')
        self.assertEqual(result['primary_skill'], 'python-patterns')

    def test_project_bound_codegraph_requires_project_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project/'.git').mkdir()
            result = choose_route('Find callers of process_order', project, self.rules, self.skills, self.plugins, {'codegraph': {'scope':'global','enabled':True}})
        self.assertIsNone(result['mcp'])
        self.assertEqual(result['missing_capabilities'][0]['scope'],'project')

    def test_installed_browser_plugin_is_selected_on_demand(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            result = choose_route('Open the localhost webpage', project, self.rules, self.skills, self.plugins, {})
        self.assertEqual(result['plugins'], ['browser@openai-bundled'])

    def test_installed_skill_missing_from_local_inventory_is_recommended(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            result = choose_route('Make a docx document', project, self.rules, {}, self.plugins, {})
        self.assertEqual(result['missing_capabilities'][0]['id'],'documents:documents')

    def test_generic_code_repository_falls_back_to_implementation(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project/'.git').mkdir()
            result = choose_route('Make a change', project, self.rules, self.skills, self.plugins, {})
        self.assertEqual(result['task_route'], 'implementation')
        self.assertEqual(result['primary_skill'], 'implement')

    def test_simple_question_in_repository_does_not_route_to_implementation(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project/'.git').mkdir()
            result = choose_route('What does this phrase mean?', project, self.rules, self.skills, self.plugins, {})
        self.assertEqual(result['task_route'], 'general')
        self.assertIsNone(result['primary_skill'])

    def test_python_implementation_composes_primary_and_helper(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project/'pyproject.toml').write_text('[project]\nname="sample"\n')
            result = choose_route('Implement a Python API feature', project, self.rules, self.skills, self.plugins, {})
        self.assertEqual(result['primary_skill'], 'implement')
        self.assertIn('python-patterns', result['helpers'])
        self.assertLessEqual(1 + len(result['helpers']), 3)

    def test_only_verified_record_counts_and_second_same_family_recommends_skill(self):
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / 'history.jsonl'
            first = capability_router.record_success(history, 'project-a', 'python-api', 'turn-1', 'passed')
            unverified = capability_router.record_success(history, 'project-a', 'python-api', 'turn-2', 'unverified')
            second = capability_router.record_success(history, 'project-a', 'python-api', 'turn-3', 'passed')
        self.assertEqual(first['verified_count'], 1)
        self.assertFalse(unverified['recorded'])
        self.assertTrue(second['recommend_skill'])

    def test_record_deduplicates_turn_and_isolates_project(self):
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / 'history.jsonl'
            capability_router.record_success(history, 'project-a', 'weekly-report', 'turn-1', 'passed')
            duplicate = capability_router.record_success(history, 'project-a', 'weekly-report', 'turn-1', 'passed')
            other_project = capability_router.record_success(history, 'project-b', 'weekly-report', 'turn-2', 'passed')
        self.assertFalse(duplicate['recorded'])
        self.assertEqual(other_project['verified_count'], 1)

    def test_plugin_inventory_reuses_fresh_disk_cache(self):
        inventory = {'installed': [{'pluginId': 'pdf@test', 'enabled': True, 'source': {'path': 'C:/plugins/pdf'}}]}
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / 'plugin-inventory.json'
            status = {}
            with patch.object(capability_router.time, 'time', return_value=1000), patch.object(
                capability_router.subprocess, 'run',
                return_value=subprocess.CompletedProcess([], 0, json.dumps(inventory), ''),
            ) as run:
                first = capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, cache_status=status)
                self.assertEqual(status['state'], 'refreshed')
                second_status = {}
                second = capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, cache_status=second_status)
        self.assertEqual(first, second)
        self.assertTrue(second['pdf@test']['enabled'])
        self.assertEqual(second_status['state'], 'hit')
        run.assert_called_once()

    def test_plugin_inventory_refreshes_expired_cache(self):
        enabled = {'installed': [{'pluginId': 'pdf@test', 'enabled': True, 'source': {}}]}
        disabled = {'installed': [{'pluginId': 'pdf@test', 'enabled': False, 'source': {}}]}
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / 'plugin-inventory.json'
            with patch.object(capability_router.time, 'time', side_effect=[1000, 1061]), patch.object(
                capability_router.subprocess, 'run',
                side_effect=[
                    subprocess.CompletedProcess([], 0, json.dumps(enabled), ''),
                    subprocess.CompletedProcess([], 0, json.dumps(disabled), ''),
                ],
            ) as run:
                capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, ttl_seconds=60)
                status = {}
                refreshed = capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, ttl_seconds=60, cache_status=status)
        self.assertFalse(refreshed['pdf@test']['enabled'])
        self.assertEqual(status['state'], 'refreshed')
        self.assertEqual(run.call_count, 2)

    def test_plugin_inventory_uses_stale_cache_only_within_error_grace(self):
        inventory = {'installed': [{'pluginId': 'pdf@test', 'enabled': True, 'source': {}}]}
        failed = subprocess.CompletedProcess([], 1, '', 'plugin command failed')
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / 'plugin-inventory.json'
            with patch.object(capability_router.time, 'time', side_effect=[1000, 1061, 1062, 1359, 1360]), patch.object(
                capability_router.subprocess, 'run',
                side_effect=[subprocess.CompletedProcess([], 0, json.dumps(inventory), ''), failed, failed],
            ):
                capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, ttl_seconds=60, stale_if_error_seconds=300)
                original_cache = cache_path.read_bytes()
                stale_status = {}
                stale = capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, ttl_seconds=60, stale_if_error_seconds=300, cache_status=stale_status)
                unavailable_status = {}
                unavailable = capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, ttl_seconds=60, stale_if_error_seconds=300, cache_status=unavailable_status)
                self.assertEqual(cache_path.read_bytes(), original_cache)
        self.assertIn('pdf@test', stale)
        self.assertEqual(stale_status['state'], 'stale')
        self.assertEqual(unavailable, {})
        self.assertEqual(unavailable_status['state'], 'unavailable')

    def test_plugin_inventory_ttl_zero_bypasses_cache(self):
        inventory = {'installed': [{'pluginId': 'pdf@test', 'enabled': True, 'source': {}}]}
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / 'plugin-inventory.json'
            status = {}
            with patch.object(capability_router.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(inventory), '')) as run:
                first = capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, ttl_seconds=0, cache_status=status)
                second = capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, ttl_seconds=0)
        self.assertEqual(first, second)
        self.assertEqual(status['state'], 'disabled')
        self.assertFalse(cache_path.exists())
        self.assertEqual(run.call_count, 2)

    def test_plugin_inventory_force_refresh_bypasses_fresh_cache(self):
        enabled = {'installed': [{'pluginId': 'pdf@test', 'enabled': True, 'source': {}}]}
        disabled = {'installed': [{'pluginId': 'pdf@test', 'enabled': False, 'source': {}}]}
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / 'plugin-inventory.json'
            with patch.object(capability_router.time, 'time', return_value=1000), patch.object(
                capability_router.subprocess, 'run',
                side_effect=[
                    subprocess.CompletedProcess([], 0, json.dumps(enabled), ''),
                    subprocess.CompletedProcess([], 0, json.dumps(disabled), ''),
                ],
            ) as run:
                capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path)
                status = {}
                refreshed = capability_router.plugin_inventory('C:/Codex/codex.exe', cache_path=cache_path, force_refresh=True, cache_status=status)
        self.assertFalse(refreshed['pdf@test']['enabled'])
        self.assertEqual(status['state'], 'refreshed')
        self.assertEqual(run.call_count, 2)

    def test_plugin_inventory_rebuilds_corrupt_or_mismatched_cache(self):
        command_output = subprocess.CompletedProcess([], 0, '{"installed": []}', '')
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / 'plugin-inventory.json'
            binary = 'C:/Codex/codex.exe'
            with patch.object(capability_router.time, 'time', return_value=1000), patch.object(
                capability_router.subprocess, 'run', return_value=command_output,
            ) as run:
                capability_router.plugin_inventory(binary, cache_path=cache_path)
                original = json.loads(cache_path.read_text(encoding='utf-8'))
                for damaged in (b'\xff', json.dumps({**original, 'version': 99}),
                                json.dumps({**original, 'binary': 'other-codex.exe'}),
                                json.dumps({**original, 'fetched_at': 1001}),
                                json.dumps({**original, 'plugins': {'bad': {}}})):
                    with self.subTest(damaged=damaged):
                        cache_path.write_bytes(damaged if isinstance(damaged, bytes) else damaged.encode())
                        run.reset_mock()
                        status = {}
                        self.assertEqual(capability_router.plugin_inventory(binary, cache_path=cache_path, cache_status=status), {})
                        self.assertEqual(status['state'], 'refreshed')
                        self.assertEqual(json.loads(cache_path.read_text(encoding='utf-8')), original)
                        run.assert_called_once()

    def test_plugin_inventory_keeps_last_valid_cache_on_invalid_cli_output(self):
        with tempfile.TemporaryDirectory() as directory:
            cache_path = Path(directory) / 'plugin-inventory.json'
            binary = 'C:/Codex/codex.exe'
            valid = '{"installed": [{"pluginId": "pdf@test", "enabled": true}]}'
            with patch.object(capability_router.time, 'time', return_value=1000), patch.object(
                capability_router.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, valid, ''),
            ) as run:
                expected = capability_router.plugin_inventory(binary, cache_path=cache_path)
                original_cache = cache_path.read_bytes()
                for invalid in ('{', '{}', '{"installed": [{}]}'):
                    with self.subTest(invalid=invalid):
                        run.return_value = subprocess.CompletedProcess([], 0, invalid, '')
                        status = {}
                        self.assertEqual(capability_router.plugin_inventory(binary, cache_path=cache_path, force_refresh=True, cache_status=status), expected)
                        self.assertEqual(status['state'], 'stale')
                        self.assertEqual(cache_path.read_bytes(), original_cache)

    def test_inventory_command_reads_updated_cache_ttl_without_restart(self):
        inventory = {'installed': [{'pluginId': 'pdf@test', 'enabled': True, 'source': {}}]}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / 'project'
            project.mkdir()
            rules_path = root / 'routes.json'
            cache_path = root / 'cache' / 'plugin-inventory.json'

            def run_inventory():
                output = StringIO()
                with patch.object(capability_router, 'ROUTES_PATH', rules_path), patch.object(capability_router, 'PLUGIN_INVENTORY_CACHE_PATH', cache_path), patch.object(capability_router, 'skill_inventory', return_value={}), patch.object(capability_router, 'mcp_inventory', return_value={}), patch.object(capability_router, 'codex_binary', return_value='C:/Codex/codex.exe'), patch.object(sys, 'argv', ['capability_router.py', 'inventory', str(project)]), redirect_stdout(output):
                    self.assertEqual(capability_router.main(), 0)
                return json.loads(output.getvalue())

            def set_ttl(seconds):
                rules_path.write_text(json.dumps({'cache': {'plugin_inventory_ttl_seconds': seconds}}), encoding='utf8')

            set_ttl(60)
            with patch.object(capability_router.time, 'time', side_effect=[1000, 1030, 1030, 1045, 1045]), patch.object(
                capability_router.subprocess, 'run',
                return_value=subprocess.CompletedProcess([], 0, json.dumps(inventory), ''),
            ) as run:
                first = run_inventory()
                second = run_inventory()
                set_ttl(20)
                shorter = run_inventory()
                set_ttl(120)
                longer = run_inventory()
                set_ttl(0)
                disabled = run_inventory()
        self.assertEqual(first['plugin_inventory_cache'], 'refreshed')
        self.assertEqual(second['plugin_inventory_cache'], 'hit')
        self.assertEqual(shorter['plugin_inventory_cache'], 'refreshed')
        self.assertEqual(longer['plugin_inventory_cache'], 'hit')
        self.assertEqual(disabled['plugin_inventory_cache'], 'disabled')
        self.assertEqual(run.call_count, 3)

    def test_disabled_plugin_is_reported_without_market_search(self):
        with tempfile.TemporaryDirectory() as directory:
            result = choose_route('Open the localhost webpage', Path(directory), self.rules, self.skills, {'browser@openai-bundled': {'enabled': False}}, {})
        self.assertEqual(result['missing_capabilities'][0]['state'], 'installed-disabled')
        self.assertIsNone(result['missing_capabilities'][0]['search'])

    def test_missing_capability_search_returns_bounded_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            rules_path = project / "routes.json"
            rules_path.write_text(json.dumps({"routes": [{"id": "missing-test", "terms": ["special workflow"], "primary": "not-installed-skill"}]}), encoding="utf8")
            output = StringIO()
            with patch.object(capability_router, "ROUTES_PATH", rules_path), patch.object(capability_router, "skill_inventory", return_value={}), patch.object(capability_router, "plugin_inventory", return_value={}), patch.object(capability_router, "mcp_inventory", return_value={}), patch.object(capability_router, "codex_binary", return_value=None), patch.object(capability_router, "search_candidates", return_value=[{"result": "candidate"}]) as search, patch.object(sys, "argv", ["capability_router.py", "route", str(project), "--task", "special workflow", "--search"]), redirect_stdout(output):
                self.assertEqual(capability_router.main(), 0)
            payload = json.loads(output.getvalue())
        self.assertEqual(search.call_count, 1)
        self.assertEqual(payload["recommendations"][0]["candidates"], [{"result": "candidate"}])

    def test_no_search_option_keeps_route_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            rules_path = project / "routes.json"
            rules_path.write_text(json.dumps({"routes": [{"id": "missing-test", "terms": ["special workflow"], "primary": "not-installed-skill"}]}), encoding="utf8")
            output = StringIO()
            with patch.object(capability_router, "ROUTES_PATH", rules_path), patch.object(capability_router, "skill_inventory", return_value={}), patch.object(capability_router, "plugin_inventory", return_value={}), patch.object(capability_router, "mcp_inventory", return_value={}), patch.object(capability_router, "codex_binary", return_value=None), patch.object(capability_router, "search_candidates") as search, patch.object(sys, "argv", ["capability_router.py", "route", str(project), "--task", "special workflow", "--no-search"]), redirect_stdout(output):
                self.assertEqual(capability_router.main(), 0)
            payload = json.loads(output.getvalue())
        search.assert_not_called()
        self.assertNotIn("recommendations", payload)

    def test_globally_configured_project_mcp_does_not_search_duplicate(self):
        with tempfile.TemporaryDirectory() as directory:
            result = choose_route('Inspect browser network requests', Path(directory), self.rules, self.skills, self.plugins, {'chrome-devtools': {'scope':'global','enabled':True}})
        self.assertEqual(result['missing_capabilities'][0]['state'], 'configured-global-project-binding-required')
        self.assertIsNone(result['missing_capabilities'][0]['search'])

    def test_apply_copies_selected_skill_and_scopes_project_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory) / "project"
            source = Path(directory) / "global-skill"
            project.mkdir()
            source.mkdir()
            (source / "SKILL.md").write_text("---\nname: chosen-skill\ndescription: chosen\n---\n", encoding="utf8")
            (Path(directory) / "unused-skill").mkdir()
            (Path(directory) / "unused-skill" / "SKILL.md").write_text("---\nname: unused-skill\ndescription: unused\n---\n", encoding="utf8")
            skills = {"chosen-skill": {"scope": "user-global", "path": str(source)}, "unused-skill": {"scope": "user-global", "path": str(Path(directory) / "unused-skill")}}
            result = apply_project_skill_scope(project, ["chosen-skill"], skills, token_budget=1200)
            config_path = project / ".codex/config.toml"
            config = tomllib.loads(config_path.read_text(encoding="utf8"))
            first = config_path.read_bytes()
            apply_project_skill_scope(project, ["chosen-skill"], skills, token_budget=1200)
            second = config_path.read_bytes()
        self.assertEqual(result["catalog_token_budget"], 1200)
        overrides = {Path(item["path"]).resolve(): item["enabled"] for item in config["skills"]["config"]}
        self.assertTrue(overrides[(project / ".agents/skills/global-skill/SKILL.md").resolve()])
        self.assertFalse(overrides[(Path(directory) / "unused-skill/SKILL.md").resolve()])
        self.assertEqual(first, second)


if __name__ == '__main__':
    unittest.main()
