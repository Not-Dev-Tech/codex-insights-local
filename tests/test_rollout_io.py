from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import codex_insights as insights
import codex_rollout_io as rollout_io


class RolloutIOTests(unittest.TestCase):
    def test_reads_compressed_rollout_and_preserves_compressed_bytes(self):
        import zstandard

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout-fixture.jsonl.zst"
            data = json.dumps({"timestamp": "2026-09-30T10:00:00Z", "type": "session_meta",
                               "payload": {"id": "compressed-fixture", "cli_version": "0.159.2"}})
            original = zstandard.ZstdCompressor().compress((data + "\n").encode())
            path.write_bytes(original)
            session = insights.parse_rollout(path, {})
            self.assertEqual(session.session_id, "compressed-fixture")
            self.assertEqual(session.records, 1)
            self.assertEqual(path.read_bytes(), original)

    def test_streaming_reader_handles_multiple_zstandard_frames(self):
        import zstandard

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout-fixture.jsonl.zst"
            compressor = zstandard.ZstdCompressor()
            path.write_bytes(compressor.compress(b'{"frame": 1}\n') + compressor.compress(b'{"frame": 2}\n'))
            self.assertEqual(list(rollout_io.iter_jsonl(path)), [(1, {"frame": 1}), (2, {"frame": 2})])

    def test_unavailable_optional_decoder_is_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout-fixture.jsonl.zst"
            path.write_bytes(b"fictional compressed file")
            with mock.patch.dict(sys.modules, {"zstandard": None}):
                session = insights.parse_rollout(path, {})
            self.assertEqual(session.records, 0)
            self.assertTrue(any("extra compressed" in warning for warning in session.warnings))

    def test_corrupt_compressed_data_has_read_diagnostic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout-fixture.jsonl.zst"
            path.write_bytes(b"not Zstandard")
            status = rollout_io.JsonlStatus()
            self.assertEqual(list(rollout_io.iter_jsonl(path, status)), [])
            self.assertIn("Zstandard", status.read_error)

    def test_truncated_zstandard_frame_is_reported_even_after_valid_json(self):
        import zstandard

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout-fixture.jsonl.zst"
            frame = zstandard.ZstdCompressor(write_checksum=True).compress(b'{"valid": true}\n')
            path.write_bytes(frame[:-1])
            status = rollout_io.JsonlStatus()
            list(rollout_io.iter_jsonl(path, status))
            self.assertIn("Zstandard", status.read_error)

    def test_discovery_prefers_plain_file_and_includes_archived_compression(self):
        with tempfile.TemporaryDirectory() as directory:
            active = Path(directory) / "sessions"
            archived = Path(directory) / "archived_sessions"
            active.mkdir()
            archived.mkdir()
            plain = active / "rollout-fixture.jsonl"
            compressed = active / "rollout-fixture.jsonl.zst"
            archived_file = archived / "rollout-archived.jsonl.zst"
            for path in (plain, compressed, archived_file):
                path.touch()
            self.assertEqual(rollout_io.discover_rollouts([active, archived]), sorted([plain, archived_file]))
            self.assertEqual(rollout_io.discover_rollouts([Path(directory) / "missing"]), [])

    def test_invalid_lines_are_counted_and_bom_is_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout-fixture.jsonl"
            path.write_text('\ufeff{"valid": true}\n\n[]\n{"partial":\n', encoding="utf-8")
            status = rollout_io.JsonlStatus()
            self.assertEqual(list(rollout_io.iter_jsonl(path, status)), [(1, {"valid": True})])
            self.assertEqual(status.parse_errors, 2)
            self.assertIsNone(status.read_error)

    def test_report_does_not_count_unreadable_files_as_sessions(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / ".codex"
            path = home / "sessions" / "rollout-fixture.jsonl.zst"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"fictional compressed file")
            args = insights.build_parser().parse_args([
                "report", "--all-time", "--codex-home", str(home), "--output-dir", str(Path(directory) / "out"),
            ])
            with mock.patch.dict(sys.modules, {"zstandard": None}), \
                 mock.patch.object(insights, "discover_skills", return_value={}), \
                 mock.patch.object(insights, "discover_agents_docs", return_value=[]), \
                 mock.patch.object(insights, "discover_project_configs", return_value=[]):
                report, output = insights.make_report(args)
            self.assertEqual(report["summary"]["sessions"], 0)
            self.assertEqual(report["coverage"]["compressed_rollout_files"], 1)
            self.assertEqual(len(report["coverage"]["rollout_files_skipped"]), 1)
            self.assertIn("extra compressed", (output / "report.md").read_text(encoding="utf-8"))
            self.assertIn("extra compressed", (output / "report.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
