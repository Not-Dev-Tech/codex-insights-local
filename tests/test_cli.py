from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CLIEndToEndTests(unittest.TestCase):
    def test_generates_reports_from_synthetic_current_session_without_changing_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / ".codex"
            path = home / "sessions" / "rollout-e2e.jsonl"
            path.parent.mkdir(parents=True)
            rows = [
                {"type": "session_meta", "payload": {"id": "fictional-thread", "session_id": "fictional-thread",
                    "cwd": str(Path(directory)), "cli_version": "0.159.2", "history_mode": "paginated", "source": "cli"}},
                {"type": "turn_context", "payload": {"model": "gpt-6.1-sol", "effort": "medium"}},
                {"type": "token_usage_record", "payload": {"thread_id": "fictional-thread", "response_id": "fictional-response",
                    "usage": {"input_tokens": 90, "output_tokens": 10, "total_tokens": 100}}},
            ]
            for index, row in enumerate(rows):
                row.update(timestamp="2026-09-30T10:00:00Z", ordinal=index)
            path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
            config_path = home / "config.toml"
            config_path.write_text('model = "gpt-6.1-sol"\n', encoding="utf-8")
            original = {path: path.read_bytes(), config_path: config_path.read_bytes()}
            output = Path(directory) / "report-output"
            result = subprocess.run([
                sys.executable, str(ROOT / "codex_insights.py"), "report", "--all-time",
                "--codex-home", str(home), "--output-dir", str(output),
            ], cwd=directory, capture_output=True, timeout=30, check=False)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            for filename in ("report.html", "report.md", "report.json", "sessions.csv", "prompts.csv", "tools.csv"):
                self.assertTrue((output / filename).is_file(), filename)
            report = json.loads((output / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["generator"]["version"], "0.4.0")
            self.assertEqual(report["summary"]["usage_root"]["total_tokens"], 100)
            with (output / "sessions.csv").open(encoding="utf-8", newline="") as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["cli_version"], "0.159.2")
            self.assertEqual(row["model_usage_events"], "1")
            for source, contents in original.items():
                self.assertEqual(source.read_bytes(), contents)


if __name__ == "__main__":
    unittest.main()
