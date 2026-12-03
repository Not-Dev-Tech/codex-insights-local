from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import codex_insights_launch as launcher


class LauncherTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "custom-codex"

    def args(self, *codex_args: str, profile: str = "daily") -> argparse.Namespace:
        return argparse.Namespace(
            codex_home=str(self.home), profile=profile, codex_args=list(codex_args)
        )

    def events(self) -> list[dict]:
        path = self.home / "usage-data" / "profile-ledger.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def test_missing_codex_does_not_write_ledger(self) -> None:
        with mock.patch.object(launcher.shutil, "which", return_value=None), mock.patch.object(
            launcher.subprocess, "Popen"
        ) as popen:
            self.assertEqual(launcher.launch_profile(self.args()), 127)
        self.assertEqual(self.events(), [])
        popen.assert_not_called()

    def test_forwards_exact_args_and_home_to_windows_command(self) -> None:
        process = mock.Mock()
        process.wait.return_value = 7
        command = str(self.root / "codex.exe")
        with mock.patch.object(launcher.shutil, "which", return_value=command), mock.patch.object(
            launcher.subprocess, "Popen", return_value=process
        ) as popen:
            result = launcher.launch_profile(self.args("--", "-m", "gpt-6", "prompt with spaces"))
        self.assertEqual(result, 7)
        call_args, call_kwargs = popen.call_args
        self.assertEqual(call_args[0], [command, "--profile", "daily", "-m", "gpt-6", "prompt with spaces"])
        self.assertEqual(call_kwargs["env"]["CODEX_HOME"], str(self.home.resolve()))
        self.assertFalse(call_kwargs["shell"])
        self.assertEqual(self.events()[0]["profile"], "daily")
        self.assertEqual(self.events()[0]["cwd"], str(Path.cwd()))
        self.assertNotIn("argv", self.events()[0])

    def test_override_profile_and_cd_are_recorded_without_duplicate_profile(self) -> None:
        project = self.root / "project"
        project.mkdir()
        process = mock.Mock()
        process.wait.return_value = 0
        with mock.patch.object(launcher.shutil, "which", return_value="codex"), mock.patch.object(
            launcher.subprocess, "Popen", return_value=process
        ) as popen:
            result = launcher.launch_profile(
                self.args("-C", str(project), "-p", "strict", "-c", "api_key=secret-value")
            )
        self.assertEqual(result, 0)
        self.assertEqual(
            popen.call_args.args[0],
            ["codex", "-C", str(project), "-p", "strict", "-c", "api_key=secret-value"],
        )
        event = self.events()[0]
        self.assertEqual(event["profile"], "strict")
        self.assertEqual(event["cwd"], str(project.resolve()))
        self.assertNotIn("secret-value", json.dumps(event))

    def test_equals_cd_and_profile_with_default_wrapper(self) -> None:
        project = self.root / "project"
        project.mkdir()
        process = mock.Mock()
        process.wait.return_value = 0
        with mock.patch.object(launcher.shutil, "which", return_value="codex"), mock.patch.object(
            launcher.subprocess, "Popen", return_value=process
        ) as popen:
            launcher.launch_profile(self.args(f"--cd={project}", "--profile=personal", profile="default"))
        self.assertEqual(
            popen.call_args.args[0], ["codex", f"--cd={project}", "--profile=personal"]
        )
        self.assertEqual(self.events()[0]["profile"], "personal")
        self.assertEqual(self.events()[0]["cwd"], str(project.resolve()))

    def test_spawn_failure_does_not_write_ledger(self) -> None:
        with mock.patch.object(launcher.shutil, "which", return_value="codex"), mock.patch.object(
            launcher.subprocess, "Popen", side_effect=OSError("cannot start")
        ):
            self.assertNotEqual(launcher.launch_profile(self.args()), 0)
        self.assertEqual(self.events(), [])

    def test_installed_profile_wrapper_forwards_each_argument_once(self) -> None:
        installer = (Path(__file__).resolve().parents[1] / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("codex-insights launch %*", installer)
        self.assertNotIn("set PROFILE=%~1", installer)
        self.assertIn('"codex_insights_launch.py"', installer)

    @unittest.skipUnless(os.name == "nt", "Windows .cmd integration only")
    def test_unsupported_windows_batch_is_rejected_before_launch(self) -> None:
        command = self.root / "synthetic-codex.cmd"
        command.write_text('@echo off\nexit /b 23\n', encoding="ascii")
        with mock.patch.object(launcher.shutil, "which", return_value=str(command)), \
             mock.patch.object(launcher.subprocess, "Popen") as popen:
            self.assertEqual(launcher.launch_profile(self.args("prompt with spaces")), 127)
        popen.assert_not_called()
        self.assertEqual(self.events(), [])

    @unittest.skipUnless(os.name == "nt", "Windows shim resolution only")
    def test_windows_shim_prefers_native_or_local_node_and_rejects_missing_node(self) -> None:
        command = self.root / "codex.cmd"
        native = self.root / "codex.exe"
        native.touch()
        self.assertEqual(launcher._command_prefix(str(command)), [str(native)])
        native.unlink()
        entry = self.root / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        entry.parent.mkdir(parents=True)
        entry.touch()
        with mock.patch.object(launcher.shutil, "which", return_value=None), self.assertRaises(OSError):
            launcher._command_prefix(str(command))
        node = self.root / "node.exe"
        node.touch()
        self.assertEqual(launcher._command_prefix(str(command)), [str(node), str(entry)])

    @unittest.skipUnless(os.name == "nt" and shutil.which("node.exe"), "Windows Node integration only")
    def test_npm_shim_bypass_preserves_literal_adversarial_argv(self) -> None:
        node = shutil.which("node.exe")
        command = self.root / "codex.cmd"
        marker = self.root / "injected-marker.txt"
        capture = self.root / "captured.json"
        command.write_text('@echo off\nrem must never execute this batch shim\n', encoding="ascii")
        entry = self.root / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        entry.parent.mkdir(parents=True)
        entry.write_text(
            'require("fs").writeFileSync(' + json.dumps(str(capture)) +
            ', JSON.stringify(process.argv.slice(2))); process.exitCode = 23;\n', encoding="utf-8"
        )
        prompt_args = [
            "hello&echo.>injected-marker.txt", "hello|echo.PIPE", "a<b>c", "%SYNTHETIC_MARKER%",
            'quotes " & echo.INJECTION', "line1\nline2", "trailing\\", "", "!SYNTHETIC_MARKER!",
        ]
        with mock.patch.object(launcher.shutil, "which", side_effect=lambda name: str(command) if name == "codex" else node), \
             mock.patch.dict(os.environ, {"SYNTHETIC_MARKER": "must-not-expand"}), \
             mock.patch.object(launcher.subprocess, "Popen", wraps=launcher.subprocess.Popen) as popen:
            previous = Path.cwd()
            try:
                os.chdir(self.root)
                result = launcher.launch_profile(self.args(*prompt_args))
            finally:
                os.chdir(previous)
        self.assertEqual(result, 23)
        self.assertEqual(json.loads(capture.read_text()), ["--profile", "daily", *prompt_args])
        self.assertFalse(popen.call_args.kwargs["shell"])
        self.assertFalse(marker.exists())
        self.assertEqual(len(self.events()), 1)


if __name__ == "__main__":
    unittest.main()
