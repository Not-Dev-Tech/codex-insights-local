# Codex CLI 0.159.2 compatibility verification

Local package: **0.3.0**. Target CLI: **0.159.2**, verified with
`codex --version` on Windows and Python 3.11.3. All session fixtures are
synthetic. Runtime processing stays local; source sessions and configurations
are preserved.

## Test-first regressions

New tests failed against the previous implementation for canonical usage,
quota-refresh duplication, inherited ordinals, owning-thread settings,
namespaces, Code Mode inventories, malformed JSONL, invalid numbers and CLI
option precedence. The launcher first failed to import before implementation;
its security regression then reproduced shell injection in a synthetic batch
wrapper before the safe execution fix.

The final suite covers:

- Response-ID deduplication with canonical usage taking precedence; repeated
  quota snapshots and partial mixed-format coverage warnings.
- Root and child identity, inherited ordinal prefixes and response metadata,
  and copied settings/usage with another owning thread.
- Namespaced MCP calls, cumulative Code Mode call inventories and explicit
  tool failures without confusing inventory completeness with success.
- Plain/BOM JSONL and streamed Zstandard, concatenated frames, truncation,
  corrupted streams, missing decoder and skipped-file visibility.
- All nine suggested profiles against the pinned upstream schema subset,
  including dotted MCP names and explicit V1/V2 feature selection.
- Missing Codex, spawn failures, profile override, `CODEX_HOME`, `--cd`, and
  literal Windows argument forwarding through Node. Shell metacharacters,
  quotes, newlines and empty arguments remain data; no injected marker appears.
- A complete CLI subprocess run exporting HTML, Markdown, JSON and three CSVs
  while confirming input rollout/config bytes are unchanged.

## Results

| Check | Result |
|---|---|
| Unit, integration and CLI end-to-end suite | 50 tests passed |
| Combined statement coverage | 88%; minimum enforced: 80% |
| Main analyzer coverage | 87% |
| Launcher coverage | 94% |
| Rollout I/O coverage | 100% |
| Ruff | Passed |
| Pyright with the project virtual environment | 0 errors, 0 warnings |
| Python compilation | Passed for all three runtime modules |
| Wheel and source distribution build | Passed |
| Isolated wheel installation without dependencies | Imports and CLI version passed |
| Audit of coverage 7.16.2, zstandard 0.25.0, jsonschema 4.26.0 and resolved dependencies | No known vulnerabilities found |
| Diff whitespace check | Passed |

Reproduction from a clone:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m coverage run -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m coverage report
```

CI now defines Ubuntu and Windows jobs for Python 3.11, 3.12 and 3.13.
Those hosted jobs have not been run from this local change. The installed CLI
does not accept `--strict-config` for `features`; profile validation uses the
version-pinned schema, not that unsupported invocation.

## Remaining measurement limits

Canonical measurements cover observed response records. Mixed older/newer
streams may lack a reliable cross-format event mapping; the application
warns when legacy totals exceed canonical totals and never adds both streams.
Inherited `history_base` references are not replayed into processing totals.
Unknown custom Windows batch launchers are rejected; native Codex and the
official npm layout are supported. The optional decoder is required for
compressed rollouts.

## Self-evaluation

Overall: **4.2/5**. This records the `agent-self-evaluation` review of the
deliverable, separately from the automated quality gates.

| Axis | Score | Evidence and improvement |
|---|---:|---|
| Accuracy | 4 | Exact CLI/schema and synthetic regressions verified; real mixed-version history was not used. A sanitized upstream fixture could improve that evidence. |
| Completeness | 4 | Parser, launcher, packaging and docs updated; hosted OS/version matrix is defined but not yet executed. |
| Clarity | 4 | Bilingual compatibility and measurement notes explain the changes; the pre-existing main module remains large. Future structural work can split it by responsibility. |
| Actionability | 5 | Installable wheel, optional extra and reproduction commands are available; input-preservation and CLI tests pass. |
| Conciseness | 4 | Changes stay within compatibility and validation; a dedicated fixture schema is larger than a hand-written check but independently verifies the actual version. |

Highest-value follow-ups are running the existing hosted matrix after a
reviewed push and adding a sanitized upstream mixed-history fixture if one
becomes available. These are validation extensions, not unreported failures.
Self-check: the assessment matches the delivered code and explicitly avoids
claiming production sessions or hosted jobs were tested.
