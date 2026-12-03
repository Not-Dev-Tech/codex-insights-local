# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.4.0] - 2026-12-03

### Added

- Tool usage and confirmed-success concentration, a measured 20/80 ranking,
  and a suggested config fragment for eligible global MCP tools.
- Installation-level skill advice with local locations, reversible disable
  snippets, and removal guidance for user, repository and plugin skills.
- `--no-latest` for reports written only to the chosen output directory.

### Changed

- Target Codex CLI 0.173.0 and validate suggested profiles, MCP filters and
  skill settings against the tagged schema. Keep older rollout support.
- Read durable paginated `item_completed` tool and skill records. Separate
  freeform Code Mode wrappers from calls used in the 20/80 ranking.
- Report JSON schema is now version 4.

## [0.3.0] - 2026-09-30

### Added

- Codex CLI 0.159.2 compatibility, JSON report schema 3, canonical per-response
  token usage, root thread identity, paginated history and inherited-context
  exclusion.
- Optional streaming Zstandard rollout support (`.[compressed]`), including
  truncated-frame diagnostics and explicit skipped-file coverage.
- Namespaced MCP tools and cumulative Code Mode execution metadata.
- Offline generated-profile validation against a pinned subset of the
  upstream 0.159.2 config schema; synthetic CLI and Windows launcher tests.

### Changed

- Local package version is 0.3.0. Canonical `token_usage_record.usage` takes
  precedence over legacy snapshots; potentially mixed coverage is reported.
- Profiles retain unversioned members of the current model family and
  explicitly disable V2 multi-agent precedence while using V1 thread limits.
- Session exports include version/history diagnostics and root-session IDs.

### Fixed

- Duplicate processing tokens from unchanged quota-refresh snapshots.
- Windows batch launcher failures and shell interpretation of prompt arguments;
  official npm installations now run through Node with `shell=False`.
- False launcher ledger entries on missing executables, prompt arguments stored
  in the ledger, missing child `CODEX_HOME`, and duplicated profile arguments.
- Global CLI options reset by the `report` subcommand, unquoted MCP table names,
  and non-finite/large numeric telemetry failures.

## [0.2.3] - 2026-07-30

### Added

- Separate model selection for daily, volume, deep, and subagent profiles.
- Root/subagent usage breakdowns, model event counts, uncached input totals,
  and expanded prompt-intent classification.
- Open-source project metadata, bilingual documentation, community health
  files, automated tests, and a sanitized MCP inventory example.

### Changed

- Profile suggestions use only the newest observed/configured GPT generation.
- Token labels now emphasize observed processing and clarify that values do not
  represent billing, subscription credits, or weekly allowances.
- Installers no longer copy any bundled MCP inventory.

### Fixed

- Historical models such as `gpt-5.3-codex-spark` are not selected for volume
  or subagent profiles when a newer generation is available.
- Short responses such as `pode` and isolated times are treated as control
  messages.

## [0.2.2]

### Changed

- Filtered additional automatic contexts.
- Normalized MCP server and tool names.
- Validated skills against the installed inventory.
- Preferred `last_token_usage` as the usage source.

[Unreleased]: https://github.com/Not-Dev-Tech/codex-insights-local/commits/main/
[0.4.0]: https://github.com/Not-Dev-Tech/codex-insights-local/compare/v0.2.3...main
[0.3.0]: https://github.com/Not-Dev-Tech/codex-insights-local/compare/v0.2.3...main
[0.2.3]: https://github.com/Not-Dev-Tech/codex-insights-local/releases/tag/v0.2.3
[0.2.2]: https://github.com/Not-Dev-Tech/codex-insights-local/releases/tag/v0.2.2
