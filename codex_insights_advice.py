"""Deterministic tool and skill recommendations from recorded local evidence."""

from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from functools import cmp_to_key
from pathlib import Path
from typing import Any, Protocol

CONFIG_FILENAME = "suggested-config.toml"


class ObservedCall(Protocol):
    name: str
    category: str
    raw_server: str | None
    raw_tool: str | None
    plugin_id: str | None
    environment_id: str | None
    success: bool | None


def toml_string(value: str) -> str:
    """Quote identifiers and paths without introducing TOML table separators."""
    return json.dumps(value, ensure_ascii=False).replace("\x7f", r"\u007f")


def _pareto(counts: Mapping[str, Counter[str]]) -> dict[str, Any]:
    ranked = sorted(counts, key=lambda name: (-counts[name].total(), name))
    total = sum(counts[name].total() for name in ranked)
    fifth = (len(ranked) + 4) // 5
    first_calls = sum(counts[name].total() for name in ranked[:fifth])
    cumulative = 0
    minimum = 0
    for name in ranked:
        cumulative += counts[name].total()
        minimum += 1
        if cumulative * 5 >= total * 4:
            break
    selected = max(fifth, minimum)
    successes = sum(counts[name]["successful"] for name in ranked)
    return {
        "distinct_tools": len(ranked),
        "total_calls": total,
        "top_20_count": fifth,
        "top_20_share": first_calls / total if total else None,
        "known_successes": successes,
        "top_20_success_share": sum(counts[name]["successful"] for name in ranked[:fifth]) / successes if successes else None,
        "minimum_for_80": minimum,
        "selected_count": selected,
        "selected_share": sum(counts[name].total() for name in ranked[:selected]) / total if total else None,
        "tools": [
            {"name": name, "calls": counts[name].total(), "successful": counts[name]["successful"],
             "failed": counts[name]["failed"], "unknown": counts[name]["unknown"],
             "top_20": index < fifth, "selected": index < selected}
            for index, name in enumerate(ranked)
        ],
    }


def _allowed(spec: Mapping[str, Any], tool: str) -> bool:
    allow = spec.get("enabled_tools")
    deny = spec.get("disabled_tools")
    return (spec.get("enabled") is not False
            and (not isinstance(allow, list) or tool in allow)
            and (not isinstance(deny, list) or tool not in deny))


def _tool_config(eligible: dict[str, Any], exact: Mapping[str, tuple[str, str]],
                 servers: Mapping[str, Any], preserve_servers: set[str]) -> str:
    selected: dict[str, list[str]] = defaultdict(list)
    observed_servers = set()
    for row in eligible["tools"]:
        server, tool = exact[row["name"]]
        observed_servers.add(server)
        if row["selected"]:
            selected[server].append(tool)
    lines = [
        "# Codex Insights: sugestão parcial para o config.toml global.",
        "# Mescle as chaves nas tabelas existentes ou use como um profile separado.",
        "# Preserve transporte, credenciais e demais políticas do config original.",
        "# Base: chamadas locais observadas a ferramentas MCP elegíveis.",
    ]
    for server in sorted(observed_servers):
        if server in selected:
            names = ", ".join(toml_string(name) for name in sorted(selected[server]))
            setting = f"enabled_tools = [{names}]"
        elif servers[server].get("required") is True or server in preserve_servers:
            continue
        else:
            setting = "enabled = false"
        lines.extend(["", f"[mcp_servers.{toml_string(server)}]", setting])
    if not observed_servers:
        lines.append("# Nenhuma ferramenta elegível com identidade exata suficiente.")
    return "\n".join(lines) + "\n"


def build_tool_advice(calls: Iterable[ObservedCall], servers: Mapping[str, Any]) -> dict[str, Any]:
    observed: dict[str, Counter[str]] = defaultdict(Counter)
    eligible: dict[str, Counter[str]] = defaultdict(Counter)
    exact: dict[str, tuple[str, str]] = {}
    preserve_servers: set[str] = set()
    excluded: Counter[str] = Counter()
    for call in calls:
        if call.name in {"unknown", "mcp-tool"} or call.category == "code-mode":
            excluded["wrapper_or_unknown"] += 1
            continue
        server, tool = call.raw_server, call.raw_tool
        name = f"{server}::{tool}" if server and tool else call.name
        if call.plugin_id or call.environment_id:
            name = f"{call.plugin_id or call.environment_id}/{name}"
        outcome = {True: "successful", False: "failed", None: "unknown"}[call.success]
        observed[name][outcome] += 1
        spec = servers.get(server) if server else None
        if call.plugin_id or call.environment_id or not server or not tool or not isinstance(spec, dict) or not _allowed(spec, tool):
            excluded["no_exact_global_mcp_match_or_blocked"] += 1
            if server and isinstance(spec, dict) and not tool:
                preserve_servers.add(server)
            continue
        if call.success is False:
            excluded["failed"] += 1
            continue
        eligible[name][outcome] += 1
        exact[name] = (server, tool)
    configurable = _pareto(eligible)
    return {
        "metric": "observed_calls",
        "observed": _pareto(observed),
        "configurable": configurable,
        "excluded": dict(excluded),
        "config_file": CONFIG_FILENAME,
        "config_toml": _tool_config(configurable, exact, servers, preserve_servers),
    }


def skill_disable_toml(path: str) -> str:
    return f"[[skills.config]]\npath = {toml_string(path)}\nenabled = false"


def skill_name(value: str) -> str:
    return value.strip().casefold().replace("_", "-")


def _children(path: Path) -> list[Path]:
    try:
        return sorted(path.iterdir())
    except OSError:
        return []


def _skill_files(root: Path) -> Iterable[Path]:
    pending = [(root, frozenset())]
    while pending:
        directory, ancestors = pending.pop()
        try:
            target = directory.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if target in ancestors or not target.is_dir():
            continue
        skill = directory / "SKILL.md"
        if skill.is_file():
            yield skill
            continue
        pending.extend((child, ancestors | {target}) for child in reversed(_children(directory))
                       if not child.name.startswith(".") and child.is_dir())


def _compare_versions(left: Path, right: Path) -> int:
    def key(path: Path) -> tuple[Any, ...] | None:
        match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-([\w.-]+))?(?:\+[\w.-]+)?", path.name)
        if not match:
            return None
        suffix = match[4]
        parts = tuple((0, int(p)) if p.isdecimal() else (1, p) for p in suffix.split(".")) if suffix else ()
        return int(match[1]), int(match[2]), int(match[3]), not suffix, parts

    first, second = key(left), key(right)
    if first is not None and second is not None:
        return (first > second) - (first < second)
    return (left.name > right.name) - (left.name < right.name)


def _plugin_roots(codex_home: Path) -> Iterable[Path]:
    cache = codex_home / "plugins" / "cache"
    for market in _children(cache):
        for plugin in _children(market):
            versions = [path for path in _children(plugin) if not path.is_symlink() and path.is_dir()
                        and re.fullmatch(r"[A-Za-z0-9._+-]+", path.name)]
            if not versions:
                continue
            active = next((path for path in versions if path.name == "local"), None)
            active = active or max(versions, key=cmp_to_key(_compare_versions))
            yield from _plugin_manifest_roots(active)


def _plugin_manifest_roots(active: Path) -> Iterable[Path]:
    # Codex accepts both the Agent Plugins manifest and the older Codex manifest.
    manifests = (active / "plugin.json", active / ".codex-plugin" / "plugin.json", active / ".claude-plugin" / "plugin.json")
    manifest = next((path for path in manifests if path.is_file()), None)
    if manifest is not None:
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            data = {}
        if isinstance(data, dict):
            roots = [data.get("skills")]
            extensions = data.get("extensions")
            if isinstance(extensions, dict) and isinstance(extensions.get("com.openai"), dict):
                roots.append(extensions["com.openai"].get("skills"))
            for value in roots:
                for entry in value if isinstance(value, list) else [value]:
                    if isinstance(entry, str) and entry.startswith("./") and ".." not in Path(entry).parts:
                        candidate = active / entry
                        try:
                            if candidate.resolve().is_relative_to(active.resolve()):
                                yield candidate
                        except (OSError, RuntimeError):
                            continue
    yield active / ".codex-plugin" / "migrated-command-skills"


def _repo_directories(start: Path) -> Iterable[Path]:
    yield start
    if (start / ".git").exists():
        return
    for parent in start.parents:
        if (parent / ".git").exists():
            yield from (item for item in start.parents if item == parent or item.is_relative_to(parent))
            return


def discover_skills(codex_home: Path, cwds: Iterable[str | None], current: Path) -> dict[str, list[str]]:
    roots = {codex_home / "skills", codex_home / "skills" / ".system"}
    try:
        roots.add(Path.home() / ".agents" / "skills")
    except RuntimeError:
        pass
    if os.name != "nt":
        roots.add(Path("/etc/codex/skills"))
    roots.update(_plugin_roots(codex_home))
    for value in {str(current), *(cwd for cwd in cwds if cwd)}:
        try:
            start = Path(value).resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        for directory in _repo_directories(start):
            roots.update((directory / ".agents" / "skills", directory / ".codex" / "skills"))
    found: dict[str, set[str]] = defaultdict(set)
    for root in sorted(roots):
        for file in _skill_files(root):
            try:
                with file.open(encoding="utf-8-sig", errors="replace") as handle:
                    head = handle.read(8192)
            except OSError:
                continue
            parts = head.splitlines()
            if not parts or parts[0].strip() != "---":
                continue
            end = next((i for i, line in enumerate(parts[1:], 1) if line.strip() == "---"), 1)
            match = re.search(r"(?m)^name:[ \t]*([^\n]+)", "\n".join(parts[1:end]))
            if match:
                found[match[1].strip().strip("'\"")].add(str(file.absolute()))
    return {name: sorted(paths) for name, paths in sorted(found.items()) if name}


def _skill_origin(path: Path, codex_home: Path) -> tuple[str, Path | None]:
    if path.is_relative_to(codex_home / "plugins"):
        return "plugin", None
    if path.is_relative_to(codex_home / "skills" / ".system"):
        return "system", None
    if path.is_relative_to(codex_home / "skills"):
        return "user", None
    if os.name != "nt" and path.is_relative_to("/etc/codex/skills"):
        return "admin", None
    try:
        if path.is_relative_to(Path.home() / ".agents" / "skills"):
            return "user", None
    except RuntimeError:
        pass
    for ancestor in path.parents:
        if ancestor.name == "skills" and ancestor.parent.name in {".agents", ".codex"}:
            return "repo", ancestor.parent.parent
    return "unknown", None


def _plugin_id(path: Path, codex_home: Path) -> str | None:
    cache = codex_home / "plugins" / "cache"
    if path.is_relative_to(cache):
        parts = path.relative_to(cache).parts
        if len(parts) >= 4 and all(re.fullmatch(r"[A-Za-z0-9._-]+", name) for name in parts[:2]):
            return f"{parts[1]}@{parts[0]}"
    return None


def _effective_skill_setting(name: str, path: Path, config: Mapping[str, Any]) -> bool | None:
    skills = config.get("skills")
    entries = skills.get("config") if isinstance(skills, dict) else None
    if not isinstance(entries, list):
        return None
    for entry in reversed(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get("enabled"), bool):
            continue
        path_value = entry.get("path")
        if entry.get("name") == name or isinstance(path_value, str) and Path(path_value) == path:
            return entry["enabled"]
    return None


def _resolved_path(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        return path


def _skill_decision(*, used: int, named: int, sample: int, scope: str, enabled: bool | None,
                    partial: bool, path: Path) -> tuple[str, str, str]:
    if used:
        return "keep", "Uso observado para esta instalação.", "Mantenha esta instalação."
    if named:
        return "review", "Uso pelo nome pode pertencer a outra instalação.", "Confirme qual cópia é usada."
    if enabled is False:
        return "review", "Já desativada no config.toml global.", "Confirme se ainda precisa dos arquivos locais."
    if scope in {"plugin", "system", "admin", "unknown"}:
        actions = {
            "plugin": "Use o seletor por caminho para desativar só a skill. Para remover o plugin inteiro, use /plugins.",
            "system": "Use o seletor por caminho para desativar. Mantenha os arquivos gerenciados pelo Codex.",
            "admin": "Peça ao administrador para revisar esta instalação compartilhada.",
            "unknown": "Identifique quem gerencia esta instalação antes de alterá-la.",
        }
        return "review", "Instalação gerenciada ou de origem indeterminada.", actions[scope]
    if not sample or partial:
        return "review", "Cobertura insuficiente no período para sugerir remoção.", "Amplie a janela e revise os arquivos ignorados."
    action = (
        f"Desative primeiro. Se não fizer falta, mova a pasta {path.parent} para fora da raiz de skills. "
        "Se estiver versionada, revise a remoção com a equipe."
    )
    return "remove_candidate", "Nenhum uso observado na janela.", action


def build_skill_advice(
    inventory: Mapping[str, list[str]], name_uses: Mapping[str, int], path_uses: Mapping[Path, int],
    session_cwds: Iterable[str | None], codex_home: Path, config: Mapping[str, Any], *, partial: bool,
) -> list[dict[str, Any]]:
    locations: Counter[str] = Counter()
    resolved_path_uses: Counter[Path] = Counter()
    for used_path, count in path_uses.items():
        resolved_path_uses[_resolved_path(used_path)] += count
    for name, paths in inventory.items():
        locations[skill_name(name)] += len(paths)
    cwds = [Path(cwd) if cwd else None for cwd in session_cwds]
    results = []
    for name, paths in sorted(inventory.items()):
        named = name_uses.get(skill_name(name), 0)
        for value in sorted(paths):
            path = Path(value)
            scope, project = _skill_origin(path, codex_home)
            sample = sum(1 for cwd in cwds if project is None or cwd is not None and cwd.is_relative_to(project))
            direct = resolved_path_uses.get(_resolved_path(path), 0)
            named_is_unique = locations[skill_name(name)] == 1
            enabled = _effective_skill_setting(name, path, config)
            decision, reason, action = _skill_decision(
                used=direct or (named if named_is_unique else 0), named=named, sample=sample,
                scope=scope, enabled=enabled, partial=partial, path=path,
            )
            plugin = _plugin_id(path, codex_home)
            if plugin and decision == "review":
                action += f" Para desinstalar o pacote completo pelo CLI, execute codex plugin remove {plugin}."
            results.append({
                "name": name, "path": value, "scope": scope, "decision": decision, "reason": reason,
                "action": action, "sessions_in_scope": sample, "path_evidence": direct, "name_evidence": named,
                "global_enabled_override": enabled, "plugin_id": plugin,
                "disable_toml": skill_disable_toml(value) if decision != "keep" and enabled is not False else None,
            })
    return sorted(results, key=lambda item: (item["decision"], item["name"], item["path"]))
