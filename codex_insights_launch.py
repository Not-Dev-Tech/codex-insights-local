"""Launch Codex and record the profile used for local session attribution."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path


def _option_value(argv: list[str], long_name: str, short_name: str) -> tuple[bool, str | None]:
    """Return the last explicit value for a Codex option before its `--` marker."""
    seen = False
    value = None
    for index, arg in enumerate(argv):
        if arg == "--":
            break
        if arg in (long_name, short_name):
            seen = True
            value = argv[index + 1] if index + 1 < len(argv) else None
        elif arg.startswith(long_name + "="):
            seen = True
            value = arg[len(long_name) + 1 :]
        elif arg.startswith(short_name + "="):
            seen = True
            value = arg[len(short_name) + 1 :]
    return seen, value


def _working_root(argv: list[str]) -> Path | None:
    _, configured = _option_value(argv, "--cd", "-C")
    if not configured:
        return None
    return Path(configured).expanduser().resolve()


def _record_launch(home: Path, profile: str, cwd: Path, started_at: str) -> None:
    ledger = home / "usage-data" / "profile-ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    # The report needs only these fields. Never persist raw argv: prompts and
    # -c/--config values can contain credentials or other private text.
    event = {"timestamp": started_at, "profile": profile, "cwd": str(cwd)}
    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def _command_prefix(executable: str) -> list[str]:
    """Bypass npm's Windows batch shim without giving prompt text to cmd.exe."""
    path = Path(executable)
    if os.name != "nt" or path.suffix.lower() not in {".cmd", ".bat"}:
        return [executable]
    native = path.with_name("codex.exe")
    if native.is_file():
        return [str(native)]
    entry = path.parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
    if path.name.lower() == "codex.cmd" and entry.is_file():
        local_node = path.with_name("node.exe")
        node = str(local_node) if local_node.is_file() else shutil.which("node.exe")
        if node and Path(node).suffix.lower() == ".exe":
            return [node, str(entry)]
    raise OSError(
        "Shim batch do Codex não suportado com segurança. Use codex.exe ou a instalação "
        "npm oficial de @openai/codex com node.exe no PATH."
    )


def launch_profile(args: argparse.Namespace) -> int:
    """Run Codex once with the requested profile and return its exit status."""
    home = Path(args.codex_home or os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    home = home.expanduser().resolve()
    codex_args = list(args.codex_args or [])
    if codex_args[:1] == ["--"]:
        codex_args = codex_args[1:]

    override_seen, override_profile = _option_value(codex_args, "--profile", "-p")
    profile = override_profile if override_seen else args.profile
    argv = []
    if not override_seen and args.profile not in {"default", "none", "-"}:
        argv.extend(["--profile", args.profile])
    argv.extend(codex_args)

    executable = shutil.which("codex")
    if not executable:
        print("Erro: executável 'codex' não encontrado no PATH.", file=sys.stderr)
        return 127

    child_env = os.environ.copy()
    child_env["CODEX_HOME"] = str(home)
    started_at = datetime.now(UTC).isoformat()
    try:
        process = subprocess.Popen([*_command_prefix(executable), *argv], env=child_env, shell=False)
    except OSError as exc:
        print(f"Erro ao iniciar Codex: {exc}", file=sys.stderr)
        return 127

    if profile:
        try:
            _record_launch(home, profile, _working_root(codex_args) or Path.cwd(), started_at)
        except OSError as exc:
            print(f"Aviso: não foi possível registrar o profile do Codex: {exc}", file=sys.stderr)
    return process.wait()
