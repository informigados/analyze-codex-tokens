# 🔐 Security policy

The latest release receives security fixes. Upgrade to the latest release before testing whether an issue still applies.

## 🚨 Report a vulnerability privately

Use the repository's [private vulnerability reporting form](https://github.com/informigados/analyze-codex-tokens/security/advisories/new). Include the affected version, operating system, impact, and steps that reproduce the issue using synthetic data.

Keep credentials, private logs, and vulnerability details out of public issues and pull requests.

## 🛡️ Handling local data

The analyzer reads local Codex logs and writes local reports. The source logs and generated reports can contain sensitive data. `--redact-prompts` replaces extracted prompt text with character counts. Paths, project names, timestamps, and session identifiers can still appear. Review all generated files before sharing them.

Use an output directory you control. Use a fresh destination for an export you intend to share, especially if previous runs included raw prompts. Keep session logs and generated reports out of version control.
