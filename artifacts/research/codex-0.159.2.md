# Codex CLI 0.159.2 compatibility evidence

Verified on 2026-09-30. The installed CLI reports `codex-cli 0.159.2`.
Private prompt content and credentials were not used as fixtures.

The official [Codex changelog](https://learn.chatgpt.com/docs/changelog) did
not provide an exact `0.159.2` entry. Implementation decisions therefore use
the exact upstream `rust-v0.159.2` source obtained through the GitHub MCP,
plus local `codex --help` output:

- [Protocol](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/protocol/src/protocol.rs):
  `SessionMeta.id` identifies a thread; `session_id` identifies its root.
  `subagent_history_start_ordinal` separates inherited context from child work.
  `TokenUsageRecord` identifies the owner, response and directly observed
  response usage. `ThreadSettingsAppliedEvent.thread_id` preserves ownership.
- [History serialization](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/history/src/rollout_payload.rs):
  response items keep their payload with optional top-level harness metadata.
  The inherited-user flag prevents copied prompts becoming child-local input.
- [Executed tool metadata](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/protocol/src/models.rs):
  `internal_chat_message_metadata_passthrough` carries a Code Mode `cell_id`,
  cumulative `executed_tool_calls` and `tool_calls_complete`. Completeness
  measures inventory coverage, not success. Function calls can have namespaces.
- [Compression](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/rollout/src/compression.rs):
  cold rollout storage can use `.jsonl.zst`. The application must discover
  compressed representations rather than silently omitting them.
- [Configuration schema](https://github.com/openai/codex/blob/rust-v0.159.2/codex-rs/core/config.schema.json),
  blob `af8f05ee51c34ca281ad72b03e3fe22175a88579`: multi-agent V2 enablement
  overrides `agents.enabled`; `agents.max_depth` is ignored by V2.
  Generated profiles explicitly select V1 and retain the documented thread
  limit. An offline schema subset includes only generated fields and their
  referenced definitions; these definitions were not hand-written.

The local CLI describes `--profile` as layering
`$CODEX_HOME/<name>.config.toml`. It rejects `--strict-config` for the
`features` subcommand, so the validation suite uses the pinned config schema
instead of claiming a successful strict CLI validation.

Canonical and legacy usage streams can coexist after upgrade/resume. Without
a proven mapping between response IDs and legacy events, adding both would
risk duplication. Reports use canonical response measurements and warn if
legacy measurements suggest partial coverage. `history_base` references are
not replayed into processing totals.
