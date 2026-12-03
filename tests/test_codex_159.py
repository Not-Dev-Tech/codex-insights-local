from __future__ import annotations

import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import codex_insights as insights


def event(kind: str, payload: dict, ordinal: int | None = None) -> dict:
    value = {"timestamp": "2026-09-30T10:00:00Z", "type": kind, "payload": payload}
    if ordinal is not None:
        value["ordinal"] = ordinal
    return value


def meta(**kwargs) -> dict:
    return event("session_meta", {
        "id": "fixture-root", "session_id": "fixture-root", "cli_version": "0.159.2",
        "source": "cli", "cwd": "/fictional/project", "model_provider": "openai", **kwargs,
    }, 0)


def usage(total: int) -> dict:
    return {"input_tokens": total - 10, "output_tokens": 10, "total_tokens": total}


def usage_record(response: str, total: int, thread: str = "fixture-root") -> dict:
    return event("token_usage_record", {
        "thread_id": thread, "session_id": "fixture-root", "turn_id": "fixture-turn",
        "root_turn_id": "fixture-turn", "response_id": response, "usage": usage(total),
        "turn_token_usage": usage(total), "thread_token_usage": usage(total),
    })


def token_event(last: int, cumulative: int) -> dict:
    return event("event_msg", {"type": "token_count", "info": {
        "last_token_usage": usage(last), "total_token_usage": usage(cumulative),
    }})


def write_records(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in records) + "\n", encoding="utf-8")


class Codex159ParserTests(unittest.TestCase):
    def parse(self, records: list[dict]) -> insights.SessionRecord:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout-fixture.jsonl"
            write_records(path, records)
            return insights.parse_rollout(path, {})

    def test_canonical_usage_records_take_precedence_and_deduplicate_responses(self):
        record = self.parse([
            meta(), token_event(100, 100), usage_record("response-1", 100),
            token_event(100, 100), usage_record("response-1", 100),
            token_event(100, 200), usage_record("response-2", 100),
        ])
        measured, source = record.usage()
        self.assertEqual(measured.total_tokens, 200)
        self.assertEqual(source, "sum-token-usage-records")
        self.assertEqual(record.model_usage_events(), 2)

    def test_quota_refresh_does_not_double_count_legacy_usage(self):
        record = self.parse([
            meta(), token_event(100, 100), token_event(100, 100),
            token_event(100, 200), token_event(100, 200),
        ])
        self.assertEqual(record.usage()[0].total_tokens, 200)
        self.assertEqual(record.model_usage_events(), 2)
        self.assertEqual(record.token_events, 4)

    def test_mixed_usage_streams_report_partial_canonical_coverage(self):
        record = self.parse([meta(), token_event(100, 100), token_event(100, 200), usage_record("response-2", 100)])
        self.assertEqual(record.usage()[0].total_tokens, 100)
        self.assertTrue(any("telemetria mista" in warning for warning in record.warnings))

    def test_quota_only_events_do_not_manufacture_usage(self):
        record = self.parse([meta(), event("event_msg", {
            "type": "token_count", "info": None, "rate_limits": {
                "limit_id": "fixture", "primary": {"used_percent": 25, "resets_at": 12345},
            },
        })])
        self.assertEqual(record.usage()[1], "unavailable")
        self.assertEqual(record.latest_rate_limits["primary"]["used_percent"], 25)

    def test_root_session_id_does_not_merge_child_thread_identity(self):
        record = self.parse([meta(
            id="fixture-child", parent_thread_id="fixture-root", thread_source="subagent",
            agent_path="/root/reviewer", source={"subagent": {"thread_spawn": {
                "parent_thread_id": "fixture-root", "agent_role": "reviewer",
            }}},
        )])
        self.assertEqual(record.session_id, "fixture-child")
        self.assertEqual(record.root_session_id, "fixture-root")
        self.assertEqual(record.agent_path, "/root/reviewer")
        self.assertTrue(record.is_subagent())

    def test_paginated_child_excludes_inherited_ordinal_prefix(self):
        rows = [meta(
            id="fixture-child", parent_thread_id="fixture-root", history_mode="paginated",
            subagent_history_start_ordinal=5,
        ), event("event_msg", {"type": "task_started"}, 1),
            event("event_msg", {"type": "user_message", "message": "Inherited parent request"}, 2),
            event("turn_context", {"model": "gpt-6-sol", "effort": "high"}, 3),
            event("token_usage_record", usage_record("parent", 999)["payload"], 4),
            event("turn_context", {"model": "gpt-6-luna", "effort": "low"}, 5),
            event("event_msg", {"type": "task_started"}, 6),
            event("token_usage_record", usage_record("child", 100, "fixture-child")["payload"], 7),
            event("event_msg", {"type": "task_complete"}, 8)]
        record = self.parse(rows)
        self.assertEqual(record.turns(), 1)
        self.assertEqual(record.usage()[0].total_tokens, 100)
        self.assertEqual(record.dominant_model(), "gpt-6-luna")
        self.assertEqual(record.prompts, [])
        self.assertEqual(record.inherited_records_skipped, 4)

    def test_owner_metadata_excludes_copied_usage_and_settings(self):
        record = self.parse([meta(id="fixture-child", parent_thread_id="fixture-root"),
            usage_record("parent", 999),
            event("event_msg", {"type": "thread_settings_applied", "thread_id": "fixture-root",
                                 "thread_settings": {"model": "gpt-6-sol"}}),
            usage_record("child", 100, "fixture-child"),
            event("event_msg", {"type": "thread_settings_applied", "thread_id": "fixture-child",
                                 "thread_settings": {"model": "gpt-6-luna", "model_provider_id": "fixture-provider"}}),
        ])
        self.assertEqual(record.usage()[0].total_tokens, 100)
        self.assertEqual(record.dominant_model(), "gpt-6-luna")
        self.assertEqual(record.model_provider, "fixture-provider")

    def test_inherited_response_metadata_is_not_a_human_prompt(self):
        row = event("response_item", {"type": "message", "role": "user",
                                     "content": [{"type": "input_text", "text": "Copied request"}]})
        row["metadata"] = {"inherited_user_message": True}
        record = self.parse([meta(), row])
        self.assertEqual(record.prompts, [])
        self.assertEqual(record.excluded_messages["inherited-context"], 1)

    def test_namespaced_mcp_and_code_mode_wait_are_classified(self):
        record = self.parse([meta(),
            event("response_item", {"type": "function_call", "call_id": "mcp-1",
                                     "name": "js", "namespace": "mcp__cua_repl", "arguments": "{}"}),
            event("response_item", {"type": "function_call", "call_id": "code-1",
                                     "name": "exec", "namespace": "functions", "arguments": "{}"}),
            event("response_item", {"type": "function_call", "call_id": "code-2",
                                     "name": "wait", "namespace": "functions", "arguments": "{}"}),
            event("response_item", {"type": "function_call", "call_id": "agent-1",
                                     "name": "wait_agent", "namespace": "collaboration", "arguments": "{}"}),
        ])
        self.assertEqual(record.tool_calls["mcp-1"].server, "cua-repl")
        self.assertEqual(record.tool_calls["mcp-1"].category, "mcp")
        self.assertEqual(record.tool_calls["code-1"].category, "code-mode")
        self.assertEqual(record.tool_calls["code-2"].category, "code-mode")
        self.assertEqual(record.tool_calls["agent-1"].category, "agent")

    def test_code_mode_cell_snapshots_count_nested_calls_once(self):
        calls = [{"name": "mcp__context7__query_docs", "arguments": {"query": "fixture"}},
                 {"name": "exec_command", "arguments": {"cmd": "read /skills/tdd-workflow/SKILL.md"}}]
        def output(call_id, captured):
            return event("response_item", {"type": "function_call_output", "call_id": call_id,
                "output": "fixture output", "internal_chat_message_metadata_passthrough": {
                    "cell_id": "fixture-cell", "executed_tool_calls": captured, "tool_calls_complete": True,
                }})
        record = self.parse([meta(),
            event("response_item", {"type": "function_call", "name": "exec", "namespace": "functions",
                                     "call_id": "exec-1", "arguments": "{}"}),
            output("exec-1", calls[:1]), output("wait-1", calls), output("wait-2", calls),
        ])
        nested = [call for call in record.tool_calls.values() if "executed-tool-metadata" in call.sources]
        self.assertEqual(len(nested), 2)
        self.assertEqual({call.category for call in nested}, {"mcp", "shell"})
        self.assertIn("tdd-workflow", record.skills)
        self.assertTrue(all(call.success is None for call in nested))

    def test_mcp_result_enum_and_output_errors_are_detected(self):
        for payload, expected in [
            ({"result": {"Err": "fixture failure"}}, False),
            ({"result": {"Ok": {"isError": True}}}, False),
            ({"result": {"Ok": {"isError": False, "content": []}}}, True),
            ({"output": {"success": False}}, False),
            ({"output": '{"isError": true}'}, False),
            ({"output": "A document discussing errors"}, None),
        ]:
            with self.subTest(payload=payload):
                self.assertEqual(insights.success_from(payload), expected)

    def test_malformed_and_unreadable_rollouts_have_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rollout-broken.jsonl"
            path.write_text(json.dumps(meta()) + '\nnot-json\n[]\n{"type":', encoding="utf-8")
            record = insights.parse_rollout(path, {})
            self.assertEqual(record.parse_errors, 3)
            self.assertTrue(record.warnings)
            missing = insights.parse_rollout(Path(directory) / "missing.jsonl", {})
            self.assertTrue(any("leitura" in warning for warning in missing.warnings))

    def test_invalid_usage_numbers_never_crash_analysis(self):
        value = insights.Usage.from_mapping({"input_tokens": float("nan"), "output_tokens": True,
                                            "total_tokens": float("inf")})
        self.assertEqual(value.total_tokens, 0)
        self.assertEqual(insights.Usage.from_mapping({"total_tokens": 10 ** 400}).total_tokens, 10 ** 400)


class Codex159ReportTests(unittest.TestCase):
    def test_current_model_family_retains_observed_astra_and_luna_variants(self):
        sessions = []
        for name in ("gpt-6.1-sol", "gpt-6-astra", "gpt-6-luna", "gpt-5.6-sol"):
            session = insights.SessionRecord(path="fictional")
            session.models[name] = 1
            sessions.append(session)
        selection = insights.select_profile_models(sessions, {})
        self.assertEqual(selection["daily"], "gpt-6.1-sol")
        self.assertEqual(selection["deep"], "gpt-6-astra")
        self.assertEqual(selection["volume"], "gpt-6-luna")
        self.assertIn("gpt-5.6-sol", selection["historical_ignored"])

    def test_report_exports_current_usage_and_preserves_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / ".codex"
            path = home / "sessions" / "rollout-fixture.jsonl"
            write_records(path, [meta(), event("turn_context", {"model": "gpt-6.1-sol", "effort": "high"}),
                                 usage_record("response-1", 100)])
            before = path.read_bytes()
            args = insights.build_parser().parse_args(["report", "--all-time", "--codex-home", str(home),
                                                      "--output-dir", str(Path(directory) / "out")])
            with mock.patch.object(insights, "discover_project_configs", return_value=[]), \
                 mock.patch.object(insights, "discover_skills", return_value={}), \
                 mock.patch.object(insights, "discover_agents_docs", return_value=[]):
                report, output = insights.make_report(args)
            self.assertEqual(report["summary"]["usage_root"]["total_tokens"], 100)
            self.assertEqual(report["summary"]["model_usage_events_root"], 1)
            self.assertEqual(report["coverage"]["compatibility_target"], insights.CODEX_COMPATIBILITY_TARGET)
            self.assertEqual(report["breakdowns"]["cli_versions"], {"0.159.2": 1})
            self.assertEqual(path.read_bytes(), before)
            saved = json.loads((output / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["sessions"][0]["usage_source"], "sum-token-usage-records")

    def test_generated_profiles_override_v2_and_quote_mcp_names(self):
        inventory = {"global": {"model": "gpt-6.1-sol", "mcp_servers": {"context7": {}, "fixture.server": {}}},
                     "standalone_profiles": {}, "legacy_nested_profiles": {}}
        with tempfile.TemporaryDirectory() as directory:
            profiles = insights.write_profile_files(Path(directory), [], inventory)
            for name, spec in profiles.items():
                with self.subTest(profile=name):
                    config = tomllib.loads(spec["content"])
                    self.assertEqual(config["features"]["multi_agent_v2"], False)
                    self.assertIn("fixture.server", config["mcp_servers"])
            parallel = tomllib.loads(profiles["parallel.config.toml"]["content"])
            self.assertEqual(parallel["agents"]["max_concurrent_threads_per_session"], 2)
            self.assertTrue(parallel["agents"]["enabled"])

    def test_all_generated_profiles_match_pinned_codex_schema(self):
        import jsonschema

        schema = json.loads((Path(__file__).parent / "fixtures" / "codex-0.159.2-profile-schema.json").read_text(encoding="utf-8"))
        inventory = {"global": {"model": "gpt-6.1-sol", "mcp_servers": {
            name: {} for name in ("context7", "exa", "playwright", "chrome-devtools", "vercel", "github", "fictional.server")
        }}}
        with tempfile.TemporaryDirectory() as directory:
            profiles = insights.write_profile_files(Path(directory), [], inventory)
            self.assertEqual(len(profiles), 9)
            for name, spec in profiles.items():
                with self.subTest(profile=name):
                    jsonschema.validate(tomllib.loads(spec["content"]), schema)

    def test_report_subcommand_preserves_options_given_before_it(self):
        args = insights.build_parser().parse_args([
            "--codex-home", "/fictional/codex", "--days", "7", "--include-archived", "report", "--top", "10",
        ])
        self.assertEqual(args.codex_home, "/fictional/codex")
        self.assertEqual(args.days, 7)
        self.assertTrue(args.include_archived)
        self.assertEqual(args.top, 10)

    def test_cli_rejects_invalid_day_and_ranking_sizes(self):
        for argv in (["report", "--days", "0"], ["--days", "-1"], ["report", "--top", "0"]):
            with self.subTest(argv=argv):
                with mock.patch("sys.stderr"), self.assertRaises(SystemExit) as raised:
                    insights.build_parser().parse_args(argv)
                self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
