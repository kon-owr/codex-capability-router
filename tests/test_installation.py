import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

import capability_router as router


ROOT = Path(__file__).resolve().parents[1]


class InstallationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="router test ")
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name).resolve()
        self.home = self.project / "Codex 安装"
        self.home.mkdir()
        self.rules = self.home / "capability-router/routes.json"
        self.hooks = self.home / "hooks.json"
        self.hook = self.home / "scripts/capability_router_hook.py"
        self.executable = str(Path(sys.executable).resolve())
        self.env = {**os.environ, "CODEX_HOME": str(self.home),
                    "CODEX_ROUTER_CODEX": self.executable}

    def run_script(self, script, *args, input=None, check=True):
        return subprocess.run(
            [self.executable, "-B", str(script), *args], cwd=self.project,
            env=self.env, input=input, capture_output=True, encoding="utf-8",
            check=check, timeout=15,
        )

    def test_install_preserves_hooks_and_rules_on_repeat(self):
        original_entry = {"type": "command", "command": "example", "timeout": 3}
        self.hooks.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [original_entry]}],
                                                   "Stop": [{"hooks": [original_entry]}]}}), encoding="utf-8")
        original = self.hooks.read_bytes()
        self.run_script(ROOT / "install.py", "--with-hook", "--codex-home", str(self.home))
        merged = json.loads(self.hooks.read_bytes())
        hooks = merged["hooks"]
        self.assertEqual(hooks["Stop"], [{"hooks": [original_entry]}])
        self.assertEqual(hooks["UserPromptSubmit"][0], {"hooks": [original_entry]})
        self.assertEqual(len(hooks["UserPromptSubmit"]), 2)
        hook_entry = hooks["UserPromptSubmit"][1]["hooks"][0]
        self.assertIn("Codex 安装", hook_entry.get("commandWindows", hook_entry["command"]))
        self.assertEqual(next(self.home.glob("hooks.json.capability-router-*.bak")).read_bytes(), original)
        self.rules.write_text('{"routes": []}', encoding="utf-8")
        first = self.hooks.read_bytes()
        self.run_script(ROOT / "install.py", "--with-hook")
        self.assertEqual(first, self.hooks.read_bytes())
        self.assertEqual(json.loads(self.rules.read_text(encoding="utf-8")), {"routes": []})
        self.assertEqual(len(list(self.home.glob("hooks.json.capability-router-*.bak"))), 1)

    def test_install_leaves_invalid_hook_configuration_in_place(self):
        self.hooks.write_text("{broken", encoding="utf-8")
        result = self.run_script(ROOT / "install.py", "--with-hook", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.hooks.read_text(encoding="utf-8"), "{broken")
        self.assertFalse(self.rules.exists())

    def test_installed_hook_routes_pdf_and_leaves_general_prompt_silent(self):
        shells = ["cmd", "powershell"] if os.name == "nt" else ["cmd"]
        self.run_script(ROOT / "install.py")
        self.assertFalse(self.hooks.exists())
        plugin_dir = self.project / "PDF 工具"
        skill = plugin_dir / "skills/pdf/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: pdf\n---\n", encoding="utf-8")
        plugin_id = "pdf@openai-primary-runtime"
        cache = self.home / "capability-router/cache/plugin-inventory.json"
        cache.parent.mkdir(parents=True)
        cache.write_text(json.dumps({
            "version": router.PLUGIN_INVENTORY_CACHE_VERSION,
            "binary": router._plugin_binary_key(self.executable),
            "fetched_at": time.time(),
            "plugins": {plugin_id: {"id": plugin_id, "source": str(plugin_dir), "enabled": True}},
        }), encoding="utf-8")
        original = cache.read_bytes()
        original_mtime = cache.stat().st_mtime_ns

        def invoke(prompt, shell_type, hook_entry):
            event = json.dumps({"cwd": str(self.home), "prompt": prompt}, ensure_ascii=False)
            if os.name == "nt" and shell_type == "powershell":
                pwsh = shutil.which("pwsh") or shutil.which("powershell")
                self.assertIsNotNone(pwsh)
                command = [pwsh, "-NoProfile", "-NonInteractive", "-Command", hook_entry["commandWindows"]]
            elif os.name == "nt":
                # Mirror Codex's outer quote pair for cmd.exe /s /c.
                shell = os.environ["COMSPEC"]
                command = f'"{shell}" /d /s /c "{hook_entry["commandWindows"]}"'
            else:
                command = ["/bin/sh", "-c", hook_entry["command"]]
            return subprocess.run(
                command, cwd=self.project, env=self.env, input=event,
                capture_output=True, encoding="utf-8", check=True, timeout=15,
            ).stdout

        for shell_type in shells:
            with self.subTest(shell=shell_type):
                self.run_script(ROOT / "install.py", "--with-hook", "--windows-shell", shell_type)
                groups = json.loads(self.hooks.read_bytes())["hooks"]["UserPromptSubmit"]
                self.assertEqual(len(groups), 1)
                hook_entry = groups[0]["hooks"][0]
                for prompt in ("Create a PDF", "生成 PDF 文件"):
                    response = json.loads(invoke(prompt, shell_type, hook_entry))["hookSpecificOutput"]
                    self.assertEqual(response["hookEventName"], "UserPromptSubmit")
                    self.assertIn(f"pdf:pdf, plugin {plugin_id}", response["additionalContext"])
                self.assertEqual(invoke("What is a triangle?", shell_type, hook_entry), "")
        self.assertEqual(cache.read_bytes(), original)
        self.assertEqual(cache.stat().st_mtime_ns, original_mtime)


if __name__ == "__main__":
    unittest.main()
