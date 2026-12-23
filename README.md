# 🧠 Analyze Codex Tokens

Analyze token usage, prompts, and subagent activity from local Codex session logs. The analyzer runs offline and uses only the Python standard library.

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Tests](https://img.shields.io/badge/tests-passing-brightgreen.svg)](#-tests)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![DeepWiki](docs/assets/deepwiki.svg)](https://deepwiki.com/informigados/analyze-codex-tokens)

This project is an independent analyzer for OpenAI Codex.

## ▶️ Quick start

Download [v1.1.0](https://github.com/informigados/analyze-codex-tokens/releases/tag/v1.1.0) or clone the repository. Run the script with Python 3.10 or newer.

```sh
python analyze-codex-tokens.py --since-days 7 --redact-prompts
```

On Windows PowerShell:

```powershell
py analyze-codex-tokens.py --since-days 7 --lang pt-br --redact-prompts
```

The script recursively scans `sessions/` and `archived_sessions/` in the Codex home directory, which defaults to `~/.codex`. It reads JSONL session logs and includes sessions with positive recorded token usage. If a session appears in both directories, the report counts it once using the copy with the highest recorded total. Date filters select sessions by their start time in UTC and count each included session's full recorded usage.

## 📂 Reports

By default, each run writes to a new folder under `./reports/<lang>-YYYY-MM-DD_HHMMSS/`. Passing `./reports` or `./reports/<lang>` also creates a timestamped folder. Other output paths are used as given and must be free of existing report files and the `prompts/` folder.

| Output | Contents |
| --- | --- |
| `token_report.md` | Totals, project breakdowns, session rankings, subagent usage, and instruction size estimates |
| `token_report.json` | Structured totals, breakdowns, rankings, and report metadata |
| `prompts/*.md` | Recorded user prompts from included sessions, grouped by project and ordered by time |

Rankings use token counts. Cached input and reasoning output are separate breakdowns of input and output. The tool reads recorded usage and estimates instruction tokens from character counts.

Prompt text is included by default. Use `--redact-prompts` to replace it with character counts in console output and all reports. Reports can still contain project names, paths, session identifiers, and timestamps. Review them before sharing and keep local JSONL logs out of version control. See [SECURITY.md](SECURITY.md).

## 🧩 Options

Command-line options take precedence over their environment fallbacks. Use one date filter per run. When both date variables are set, `SINCE_DATE` takes precedence.

| Flag | Environment variable | Behavior |
| --- | --- | --- |
| `--since-days N` | `SINCE_DAYS` | Include sessions started in the last N days. Use `0` for all time. |
| `--since-date YYYY-MM-DD` | `SINCE_DATE` | Include sessions started on or after midnight UTC on that date. |
| `--codex-home PATH` | `CODEX_HOME` | Select the directory containing the session folders. |
| `--output-dir PATH` | `OUTPUT_DIR` | Select the report destination. |
| `--lang en\|pt-br\|pt-pt\|es` | `REPORT_LANG` | Choose the report language. The default is `en`. |
| `--redact-prompts` / `--no-redact-prompts` | `REDACT_PROMPTS` | Hide or include prompt text. |
| `--json` / `--no-json` | `WRITE_JSON` | Enable or disable JSON output. JSON is enabled by default. |
| `--version` | | Print the installed version. |
| `--help` | | Show command-line usage. |

For Boolean environment variables, use `true` or `false`.

## ✅ Tests

```sh
python -m unittest discover -s tests -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidance on test fixtures and bug reports.

## 📝 Changelog

### 1.1.0

- Count duplicate session IDs once and handle incomplete records without discarding valid usage already read.
- Apply date filters consistently across CLI flags, environment variables, and timestamps with or without an offset.
- Write UTF-8 reports and keep prompt files distinct across projects, including Windows filename collisions.
- Protect prior exports when a destination is reused and add `--version`.

### 1.0.0

- Initial release.

## 👥 Authors and license

- [Alex Brito](https://github.com/alexbritodev)
- [INformigados](https://github.com/informigados)

Licensed under the [MIT License](LICENSE).
