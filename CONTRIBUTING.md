# 🤝 Contributing to Analyze Codex Tokens

## 🧰 Run locally

Use Python 3.10 or newer and Git. The analyzer and test suite use the Python standard library. On Windows, you can substitute `py` for `python`.

```sh
python analyze-codex-tokens.py --help
python -m unittest discover -s tests -v
```

## 🧭 Make a change

- Keep pull requests focused and cover behavior changes with a regression test. Use a temporary directory and synthetic JSONL when testing file discovery, parsing, or reports.
- For CLI changes, exercise the script through its command-line entry point and check affected output formats. Update the README when flags or defaults change.
- Check `git diff --cached --name-only` and `git diff --cached` before committing. Keep local Codex logs, generated reports, prompts, credentials, and temporary files out of commits.

## 🐞 Report a bug

Include the operating system, Python version, analyzer version, the command with private paths removed, and the expected and observed behavior. Use a small synthetic log if the issue depends on a particular event format.

Report security issues privately using [SECURITY.md](SECURITY.md).
