"""Streaming readers for plain and Zstandard-compressed Codex rollouts."""

from __future__ import annotations

import io
import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO


class UnsupportedCompressionError(OSError):
    """The optional decoder for a compressed rollout is unavailable."""


@dataclass
class JsonlStatus:
    parse_errors: int = 0
    read_error: str | None = None


class _ZstandardReader(io.RawIOBase):
    """Validate frame endings; stream_reader alone accepts truncated frames."""

    def __init__(self, binary: Any, decoder: Any):
        self._binary = binary
        self._decoder = decoder
        self._frame = decoder.decompressobj()
        self._pending = b""
        self._started = False

    def readable(self) -> bool:
        return True

    def readinto(self, target: Any) -> int:
        while not self._pending:
            raw = self._binary.read(16384)
            if not raw:
                if not self._started or not self._frame.eof:
                    raise OSError("rollout Zstandard incompleto ou vazio")
                return 0
            self._started = True
            while raw:
                if self._frame.eof:
                    self._frame = self._decoder.decompressobj()
                self._pending += self._frame.decompress(raw)
                raw = self._frame.unused_data
        size = min(len(target), len(self._pending))
        target[:size] = self._pending[:size]
        self._pending = self._pending[size:]
        return size


@contextmanager
def open_jsonl(path: Path) -> Iterator[TextIO]:
    if path.name.endswith(".jsonl.zst"):
        try:
            import zstandard
        except ImportError as exc:
            raise UnsupportedCompressionError(
                'Instale o extra compressed: python -m pip install "codex-insights-local[compressed]"'
            ) from exc
        with (
            path.open("rb") as binary,
            io.BufferedReader(_ZstandardReader(binary, zstandard.ZstdDecompressor())) as stream,
            io.TextIOWrapper(stream, encoding="utf-8-sig", errors="replace") as text,
        ):
            try:
                yield text
            except zstandard.ZstdError as exc:
                raise OSError("rollout Zstandard inválido") from exc
    else:
        with path.open("r", encoding="utf-8-sig", errors="replace") as text:
            yield text


def iter_jsonl(path: Path, status: JsonlStatus | None = None) -> Iterator[tuple[int, dict[str, Any]]]:
    status = status if status is not None else JsonlStatus()
    try:
        with open_jsonl(path) as handle:
            for line_number, raw in enumerate(handle, 1):
                if not raw.strip():
                    continue
                try:
                    value = json.loads(raw)
                except (ValueError, RecursionError):
                    status.parse_errors += 1
                    continue
                if isinstance(value, dict):
                    yield line_number, value
                else:
                    status.parse_errors += 1
    except OSError as exc:
        # Never put a malformed line (which can contain secrets) in diagnostics.
        status.read_error = str(exc)


def discover_rollouts(roots: Iterable[Path]) -> list[Path]:
    found: set[Path] = set()
    for root in roots:
        if root.exists():
            found.update(root.rglob("*.jsonl"))
            found.update(root.rglob("*.jsonl.zst"))
    # During compression/materialization both representations may coexist.
    return sorted(path for path in found if not path.name.endswith(".zst") or path.with_suffix("") not in found)
