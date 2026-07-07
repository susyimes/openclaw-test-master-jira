# OpenClaw Agent Package

name: `openclaw-test-master-jira`

entrypoint:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m openclaw_test_master_jira --issue-url "<jira issue url>"
```

mission:

Given a Jira issue URL, fetch the issue read-only, verify it is a requirement/story/需求 item, generate structured test cases, and post them as a Jira comment unless `--dry-run` is set.

boundaries:

- Do not read issue data without a user-provided issue URL.
- Do not post comments in `--dry-run`.
- Do not generate test cases for non-requirement issues.
- Do not print or write credential values.
- Do not accept inline Jira tokens in config.
- Keep credential lookup target-machine local and portable.

recommended dry-run:

```powershell
$env:PYTHONPATH = "$PWD\src"
python -m openclaw_test_master_jira --issue-url "<jira issue url>" --dry-run --preview-dir .\out
```
