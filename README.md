# Codex Insights Local

[Português (Brasil)](README.pt-BR.md)

Local-first, read-only analytics for OpenAI Codex CLI sessions, models,
reasoning effort, subagents, MCP tools, skills, and repeated prompts.

> [!IMPORTANT]
> Codex Insights Local is an independent community project.
> It is not affiliated with, maintained by, sponsored by, or endorsed by
> OpenAI. “OpenAI” and “Codex” are trademarks of their respective owner.

Codex Insights Local turns local Codex CLI rollout files into deterministic
HTML, Markdown, JSON, and CSV reports. It helps you understand how you use
models, reasoning effort, profiles, subagents, MCP servers, tools, and skills
without uploading your sessions or asking another model to analyze them.

The canonical repository is
<https://github.com/Not-Dev-Tech/codex-insights-local>.

## Codex CLI 0.173.0 compatibility

Version 0.4.0 targets Codex CLI **0.173.0** and continues to read legacy rollouts.
It reads paginated `item_completed` events, root/child thread identity,
`token_usage_record`, namespaced tools, and recorded Code Mode tool calls.
Inherited subagent context is excluded using its ordinal boundary and record
owner. Repeated quota snapshots do not count as additional model responses.

Reports use JSON schema version **4**, include CLI/history-format breakdowns,
and show malformed, unreadable, or incomplete input coverage. References to
inherited `history_base` files are reported without replaying their work.
Mixed legacy/canonical token streams retain canonical measurements and warn
when the legacy stream indicates potentially incomplete coverage.

For compressed `.jsonl.zst` rollouts, install the optional decoder:

```bash
python -m pip install ".[compressed]"
```

Without it, plain JSONL analysis still works and compressed files are listed
as skipped. Compressed input is streamed and frame endings are checked.

## What it reports

- observed token processing for root sessions and subagents, reported
  separately;
- model, provider, reasoning-effort, project, and profile distributions;
- root and subagent turn counts and observed durations;
- MCP server/tool usage, generic tool usage, failures, and subagent launches;
- installed and observed Codex skills;
- tool usage concentration and a suggested MCP allowlist;
- skills to keep, review or consider removing, with paths and removal steps;
- repeated substantive prompts, control messages, inferred intent, and
  excluded automatic context;
- current Codex configuration inventory with credential-like fields redacted;
- deterministic, separately generated profile suggestions.

The analyzer does not modify Codex sessions or configuration files. It does not
call an LLM, an MCP server, the OpenAI API, or any other network service.

## Example

A generated Markdown summary begins with metrics like these:

```text
Sessions
  Root sessions:             24
  Subagent sessions:          8

Observed processed tokens
  Root sessions:        1,250,400
  Subagents:              318,900

Top models
  gpt-example-a                 18
  gpt-example-b                 14
```

Every report records its coverage, measurement source, and limitations. Values
shown above are fictional and are not bundled report data.

## Privacy and safety

Processing happens locally and the application has no network code. It reads
Codex rollout/configuration files and writes report files to disk.

By default, prompt text is represented by redacted previews. Even so, generated
reports can contain project names, local paths, configuration metadata, or
short excerpts from messages. Review every report before sharing it.

`--include-full-prompts` is deliberately opt-in. Reports created with it may
contain source code, local paths, project names, user messages, and other
sensitive information. Do not publish generated reports unless you have
inspected and sanitized them.

Codex Insights Local never ships an MCP inventory. The file under `examples/`
is synthetic. If older rollouts need MCP attribution, generate your own
`/mcp verbose` output and keep it local.

## Requirements

- Python 3.11 or newer (`tomllib` is used from the standard library);
- Codex CLI installed for normal use and for the optional profile launcher;
- no Python runtime dependencies.

The `compressed` extra adds `zstandard` only when compressed-rollout support
is needed. Development dependencies are installed with `.[test]`.

## Installation

### Windows PowerShell

```powershell
git clone https://github.com/Not-Dev-Tech/codex-insights-local.git
cd codex-insights-local
.\install.ps1
```

Add `%USERPROFILE%\.local\bin` to `PATH` if it is not already present.

### Linux, macOS, or WSL

```bash
git clone https://github.com/Not-Dev-Tech/codex-insights-local.git
cd codex-insights-local
chmod +x install.sh
./install.sh
```

Add `~/.local/bin` to `PATH` if needed.

### Python package

You can also install directly from a clone:

```bash
python -m pip install .
```

## Usage

Generate a report for the last 30 days:

```bash
codex-insights report --days 30
```

Common variants:

```bash
codex-insights report --days 90 --include-archived
codex-insights report --all-time
codex-insights report --days 30 --exclude-subagents
codex-insights report --days 30 --output-dir ./private-report
```

Inside Codex, after installing the bundled skill:

```text
$codex-insights days=30
```

Track the exact profile name for future reports:

```bash
codex-profile daily
codex-profile deep -C /path/to/project
codex-profile parallel
```

The launcher forwards `CODEX_HOME` and `-C`/`--cd`, records only timestamp,
effective profile and working directory, and never stores prompt arguments in
its ledger. On Windows it supports native `codex.exe` and the official npm
installation of `@openai/codex` with `node.exe`, bypassing the batch shim.
Unsupported custom batch wrappers produce an explicit error.

To override the home directory for a launch, place the wrapper option before
the profile name:

```bash
codex-insights launch --codex-home /private/codex daily -C /path/to/project
```

### Commands and options

| Command or option | Purpose |
|---|---|
| `report` | Generate reports; this is the default command |
| `launch PROFILE` | Start Codex with a profile and record its exact name locally |
| `--days N` | Analyze the last `N` days; default is 30 |
| `--all-time` | Analyze all available sessions |
| `--include-archived` | Include archived session directories |
| `--exclude-subagents` | Exclude detected subagent rollouts |
| `--include-full-prompts` | Include full redacted prompt text; use with care |
| `--mcp-verbose-file PATH` | Read an optional user-provided `/mcp verbose` file |
| `--codex-home PATH` | Override the Codex home directory |
| `--output-dir PATH` | Select the report output directory |
| `--no-latest` | Skip convenience copies in `CODEX_HOME/usage-data` |
| `--top N` | Limit ranking tables; default is 30 |

Run `codex-insights --help` for the complete CLI help.

## Optional MCP inventory

Modern rollouts can identify many MCP calls directly. Older rollouts may need a
local inventory:

1. Run `/mcp verbose` in Codex.
2. Save the output outside the repository, for example at
   `~/.codex/usage-data/mcp-verbose.txt`.
3. Either let Codex Insights discover that default path or pass it explicitly:

```bash
codex-insights report --days 90 --mcp-verbose-file /private/path/mcp-verbose.txt
```

The installer never copies or creates this inventory.

## Outputs

Unless `--output-dir` is supplied, reports are written under:

```text
~/.codex/usage-data/local-insights-<timestamp>/
├── report.html
├── report.md
├── report.json
├── sessions.csv
├── prompts.csv
├── tools.csv
├── suggested-config.toml
└── suggested-profiles/
    ├── daily.config.toml
    ├── volume.config.toml
    ├── deep.config.toml
    └── parallel.config.toml
```

Convenience copies named `latest-report.*` and `latest-*.csv` are also written
under the local usage-data directory. These files are ignored by this
repository because they may contain sensitive data.

## Tool selection and skill cleanup

The 20/80 section ranks identified tools by recorded calls in the sessions
included in the report. It rounds the top fifth up, shows its actual share
of calls and confirmed successes, and shows the smallest group reaching 80%
of calls. Tool success and frequency are distinct from task outcomes.

`suggested-config.toml` applies this selection to tools with exact names that
match the global MCP configuration. It keeps at least the top fifth and
extends the list only as needed to reach 80% of eligible calls. It excludes
explicit failures, keeps calls whose result is unknown, and respects existing
allow/deny lists. Built-in tools, plugin and remote registrations, and
unresolved names stay outside the TOML selection. Review the fragment and
merge its keys into the existing tables, preserving transport, authentication
and approval settings. See the
[Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference).

Skill advice lists each discovered installation and its `SKILL.md` location.
It recommends keeping skills with recorded evidence, reviewing ambiguous or
managed installs, and considering removal for user/repo skills with no usage
in a covered scope. To trial a removal, use the report's `[[skills.config]]`
entry for the exact path and restart Codex. If a custom skill is no longer
needed, move its directory outside the skill roots. For a plugin's individual
skill, use the path-based setting. To uninstall the entire plugin, use
`codex plugin remove PLUGIN@MARKETPLACE` with its actual ID. See
[where Codex finds local skills](https://learn.chatgpt.com/docs/build-skills#where-codex-loads-local-skills).

## Interpreting token data

The preferred source is `token_usage_record.usage`, deduplicated by
`response_id` and attributed to its owning thread. Legacy logs fall back to
`last_token_usage`, excluding repeated identical cumulative/last snapshots.
When those fields are unavailable, the largest
`total_token_usage` value is reported as a cumulative snapshot upper bound,
not as exact consumption.

`cached_input_tokens` is a subset of input tokens.
`reasoning_output_tokens` is normally a subset of output tokens and is not
added to the total again.

Root sessions and subagents are shown separately. Their combined value may
overlap when a root session already aggregates subagent work. The report is not
an invoice and is not guaranteed to match subscription credits, rate limits,
or weekly allowances.

## Limitations

- Codex CLI versions and execution modes do not all persist the same telemetry.
- Sessions without canonical usage records or usable `token_count` snapshots
  are reported as unavailable.
- Historical profile names are exact only when launched through
  `codex-profile`; other matches are inferred from resolved settings.
- Prompt intent and objective labels are local heuristics, not model judgments.
- Automatic context and skill execution formats can change between Codex
  versions.
- Old MCP calls may remain unattributed without a user-provided inventory.
- Nested Code Mode calls depend on recorded `executed_tool_calls` metadata.
  A complete call inventory does not imply that the calls succeeded.
- Suggested profiles explicitly disable `multi_agent_v2`; the parallel
  profile uses V1 so its configured thread and depth limits remain meaningful.

## Development

```bash
python -m py_compile codex_insights.py
python -m pip install -e ".[test]"
python -m coverage run -m unittest discover -s tests -v
python -m coverage report
python codex_insights.py --version
```

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Report
suspected vulnerabilities privately as described in [SECURITY.md](SECURITY.md).
Community participation is governed by
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## License

Codex Insights Local is available under the [MIT License](LICENSE).

## Trademark notice

This project uses the terms “OpenAI” and “Codex” only to describe
compatibility. It does not use OpenAI logos and does not claim an official
partnership, sponsorship, or endorsement.
