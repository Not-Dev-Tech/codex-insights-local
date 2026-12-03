from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

import jsonschema

import codex_insights as insights
from codex_insights_advice import build_skill_advice, build_tool_advice, discover_skills

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "tests/fixtures/codex-0.173.0-config-schema.json").read_text(encoding="utf-8"))


def call(server, name, success=True):
    return insights.ToolCall(
        f"{server}/{name}", name=f"{server}::{name.lower()}", category="mcp",
        server=server, tool=name.lower(), raw_server=server, raw_tool=name, success=success,
    )


class ToolAdviceTests(unittest.TestCase):
    def test_top_fifth_can_reach_eighty_percent_without_adding_tools(self):
        counts = [call("server", "Main")] * 80
        counts += [call("server", tool) for tool in ("B", "C", "D", "E") for _ in range(5)]
        advice = build_tool_advice(counts, {"server": {"command": "example"}})
        self.assertEqual(advice["observed"]["top_20_count"], 1)
        self.assertEqual(advice["observed"]["top_20_share"], 0.8)
        self.assertEqual(advice["observed"]["top_20_success_share"], 0.8)
        self.assertEqual(advice["configurable"]["selected_count"], 1)
        self.assertEqual(tomllib.loads(advice["config_toml"])["mcp_servers"]["server"]["enabled_tools"], ["Main"])

    def test_flat_usage_reports_shortfall_and_minimal_prefix(self):
        calls = [call("server", tool) for tool in ("E", "D", "C", "B", "A")]
        advice = build_tool_advice(calls, {"server": {}})
        self.assertEqual(advice["observed"]["top_20_share"], 0.2)
        self.assertEqual(advice["configurable"]["selected_count"], 4)
        self.assertEqual(tomllib.loads(advice["config_toml"])["mcp_servers"]["server"]["enabled_tools"],
                         ["A", "B", "C", "D"])

    def test_overlay_preserves_policy_and_does_not_copy_configuration(self):
        calls = [call("QA_tools", "Do_Thing"), call("QA_tools", "Missing"), call("QA_tools", "Denied"),
                 call("off", "Example"), call("remote-only", "Example")]
        calls += [call("required", "Rare"), call("unseen", "Other", False)]
        config = {
            "QA_tools": {"command": "example", "env": {"PRIVATE_FIXTURE": "private-value"},
                         "enabled_tools": ["Do_Thing", "Denied"], "disabled_tools": ["Denied"]},
            "off": {"enabled": False},
            "required": {"required": True},
            "unseen": {},
        }
        advice = build_tool_advice(calls, config)
        subset = tomllib.loads(advice["config_toml"])["mcp_servers"]
        self.assertEqual(subset["QA_tools"], {"enabled_tools": ["Do_Thing"]})
        self.assertNotIn("off", subset)
        self.assertNotIn("remote-only", subset)
        self.assertNotIn("unseen", subset)
        self.assertNotIn("private-value", advice["config_toml"])
        self.assertEqual(advice["observed"]["total_calls"], 7)
        self.assertEqual(advice["observed"]["tools"][-1]["failed"], 1)

    def test_no_telemetry_does_not_change_existing_tool_policy(self):
        advice = build_tool_advice([], {"configured": {"command": "example"}})
        self.assertEqual(tomllib.loads(advice["config_toml"]), {})
        self.assertIsNone(advice["observed"]["top_20_share"])


class AdviceCliTests(unittest.TestCase):
    def test_partial_rollout_keeps_unused_skills_in_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            skill = home / "skills" / "unused" / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text("---\nname: unused\ndescription: Fixture\n---\n", encoding="utf-8")
            path = home / "sessions" / "rollout-partial.jsonl"
            path.parent.mkdir()
            path.write_text('{"type":"session_meta","payload":{"id":"fixture"}}\n{', encoding="utf-8")
            args = insights.build_parser().parse_args(
                ["report", "--all-time", "--codex-home", str(home), "--output-dir", str(root / "out"), "--no-latest"]
            )
            report, _ = insights.make_report(args)
            recommendation = next(entry for entry in report["skill_recommendations"] if entry["path"] == str(skill))
            self.assertEqual(recommendation["decision"], "review")

    def test_cli_exports_config_and_skill_locations_without_touching_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root / "home"
            repo = root / "repo"
            nested = repo / "src"
            nested.mkdir(parents=True)
            (repo / ".git").mkdir()
            locations = {}
            for name, folder in (("used-skill", repo / ".agents" / "skills"),
                                 ("unused-skill", home / "skills"),
                                 ("bundled-skill", home / "skills" / ".system")):
                skill = folder / name / "SKILL.md"
                skill.parent.mkdir(parents=True)
                skill.write_text(f"---\nname: {name}\ndescription: Fixture\n---\n", encoding="utf-8")
                locations[name] = skill
            config = home / "config.toml"
            config.write_text('[mcp_servers.QA_tools]\ncommand = "example"\n', encoding="utf-8")
            path = home / "sessions" / "rollout-fixture.jsonl"
            path.parent.mkdir()
            rows = [
                ("session_meta", {"id": "fixture", "cli_version": "0.173.0", "cwd": str(nested),
                                  "history_mode": "paginated"}),
                ("event_msg", {"type": "item_completed", "thread_id": "fixture", "item": {
                    "type": "UserMessage", "id": "u1", "content": [
                        {"type": "text", "text": "Use the report workflow"},
                        {"type": "skill", "name": "used-skill", "path": str(locations["used-skill"])},
                    ],
                }}),
                ("response_item", {"type": "function_call", "namespace": "mcp__QA_tools",
                                   "name": "query_data", "call_id": "m1"}),
                ("event_msg", {"type": "item_completed", "thread_id": "fixture", "item": {
                    "type": "McpToolCall", "id": "m1", "server": "QA_tools", "tool": "Query_Data",
                    "status": "completed", "result": {"content": [], "isError": False},
                }}),
                ("event_msg", {"type": "item_completed", "thread_id": "different", "item": {
                    "type": "McpToolCall", "id": "inherited", "server": "QA_tools", "tool": "Ignore_This",
                    "status": "completed",
                }}),
                ("response_item", {"type": "custom_tool_call", "name": "exec", "call_id": "code-mode",
                                   "input": "const x = 1;"}),
            ]
            path.write_text("\n".join(json.dumps({"type": kind, "payload": payload,
                                                  "timestamp": "2026-12-02T00:00:00Z"})
                                      for kind, payload in rows), encoding="utf-8")
            output = root / "report"
            result = subprocess.run(
                [sys.executable, str(ROOT / "codex_insights.py"), "report", "--all-time",
                 "--codex-home", str(home), "--output-dir", str(output)],
                cwd=nested, capture_output=True, check=False, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            report = json.loads((output / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["coverage"]["compatibility_target"], "0.173.0")
            self.assertEqual(report["summary"]["human_prompts"], 1)
            self.assertEqual(report["summary"]["tool_calls_all"], 2)
            self.assertEqual(report["tool_pareto"]["observed"]["total_calls"], 1)
            self.assertEqual(report["tool_pareto"]["observed"]["tools"][0]["successful"], 1)
            proposed = tomllib.loads((output / "suggested-config.toml").read_text(encoding="utf-8"))
            jsonschema.validate(proposed, SCHEMA)
            self.assertEqual(proposed["mcp_servers"]["QA_tools"]["enabled_tools"], ["Query_Data"])
            by_name = {item["name"]: item for item in report["skill_recommendations"]}
            self.assertEqual(by_name["used-skill"]["decision"], "keep")
            unused = by_name["unused-skill"]
            self.assertEqual(unused["decision"], "remove_candidate")
            self.assertEqual(unused["path"], str(locations["unused-skill"]))
            selector = tomllib.loads(unused["disable_toml"])["skills"]["config"][0]
            jsonschema.validate(tomllib.loads(unused["disable_toml"]), SCHEMA)
            self.assertEqual(selector, {"path": str(locations["unused-skill"]), "enabled": False})
            self.assertIn(str(locations["unused-skill"].parent), unused["action"])
            self.assertEqual(by_name["bundled-skill"]["decision"], "review")
            self.assertIn("unused-skill", (output / "report.html").read_text(encoding="utf-8"))
            self.assertIn("suggested-config.toml", (output / "report.md").read_text(encoding="utf-8"))
            self.assertEqual(config.read_text(encoding="utf-8"), '[mcp_servers.QA_tools]\ncommand = "example"\n')
            self.assertTrue(all(skill.is_file() for skill in locations.values()))

    def test_suggested_profiles_match_codex_173(self):
        servers = {name: {} for name in ("context7", "exa", "playwright", "chrome-devtools", "vercel", "github")}
        with tempfile.TemporaryDirectory() as directory:
            profiles = insights.write_profile_files(Path(directory), [], {
                "global": {"model": "gpt-6.2-sol", "mcp_servers": servers},
            })
            self.assertEqual(len(profiles), 9)
            for name, spec in profiles.items():
                with self.subTest(profile=name):
                    jsonschema.validate(tomllib.loads(spec["content"]), SCHEMA)

    def test_suggested_profiles_respect_global_disabled_required_and_project_only_servers(self):
        global_config = {"model": "gpt-6.2-sol", "mcp_servers": {
            "github": {"enabled": False}, "context7": {"required": True}, "QA_tools": {},
        }}
        with tempfile.TemporaryDirectory() as directory:
            inventory = {
                "global": global_config, "mcp_servers": {
                    "github": {}, "context7": {}, "playwright": {}, "qa-tools": {"names": ["QA_tools"]},
                },
            }
            profiles = insights.write_profile_files(Path(directory), [], inventory)
            self.assertNotIn("remote-git.config.toml", profiles)
            self.assertNotIn("browser.config.toml", profiles)
            config = tomllib.loads(profiles["daily.config.toml"]["content"])
            self.assertEqual(config["mcp_servers"], {"QA_tools": {"enabled": False}})


class SkillAdviceTests(unittest.TestCase):
    def test_duplicates_without_path_evidence_and_empty_samples_stay_in_review(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            first = home / "skills" / "first" / "SKILL.md"
            second = home / "skills" / "second" / "SKILL.md"
            inventory = {"shared": [str(first), str(second)]}
            ambiguous = build_skill_advice(inventory, {"shared": 1}, {}, [str(home)], home, {}, partial=False)
            self.assertEqual({entry["decision"] for entry in ambiguous}, {"review"})
            exact = build_skill_advice(inventory, {}, {first: 1}, [str(home)], home, {}, partial=False)
            self.assertEqual({entry["path"]: entry["decision"] for entry in exact},
                             {str(first): "keep", str(second): "remove_candidate"})
            alias = first.parent / ".." / first.parent.name / first.name
            resolved = build_skill_advice(
                {"first": [str(first)]}, {}, {alias: 1}, [str(home)], home, {}, partial=False
            )
            self.assertEqual(resolved[0]["decision"], "keep")
            self.assertEqual(resolved[0]["path_evidence"], 1)
            for sample, partial in (([], False), ([str(home)], True)):
                with self.subTest(sample=sample):
                    advice = build_skill_advice(inventory, {}, {}, sample, home, {}, partial=partial)
                    self.assertEqual({entry["decision"] for entry in advice}, {"review"})

    def test_plugin_manifest_only_scans_installed_version_and_reports_owner(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            base = home / "plugins" / "cache" / "market" / "example"
            for version in ("1.9.0", "1.10.0"):
                root = base / version
                file = root / "custom" / "demo" / "SKILL.md"
                file.parent.mkdir(parents=True)
                manifest = root / ".codex-plugin" / "plugin.json"
                manifest.parent.mkdir()
                manifest.write_text('{"skills":"./custom"}', encoding="utf-8")
                file.write_text("---\nname: plugin-demo\ndescription: Fixture\n---\n", encoding="utf-8")
            installed = discover_skills(home, [], home)
            self.assertEqual(installed["plugin-demo"], [str(base / "1.10.0" / "custom" / "demo" / "SKILL.md")])
            advice = build_skill_advice({"plugin-demo": installed["plugin-demo"]}, {}, {}, [str(home)], home, {},
                                        partial=False)
            self.assertEqual(advice[0]["decision"], "review")
            self.assertEqual(advice[0]["plugin_id"], "example@market")
            self.assertIn("codex plugin remove", advice[0]["action"])
