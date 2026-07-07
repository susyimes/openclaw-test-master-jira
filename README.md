# OpenClaw Test Master Jira

Portable OpenClaw agent package for turning a Jira requirement/story/需求 issue into structured test cases.

The first slice is intentionally bounded:

- Parses a Jira issue URL and fetches the issue read-only.
- Classifies only requirement/story/需求 issues.
- Refuses missing URL, missing API setup, missing credentials, Jira fetch errors, and non-requirement issues.
- Generates deterministic structured test cases only after classification passes.
- Defaults to posting the generated cases as a Jira issue comment.
- `--dry-run` writes a local preview artifact and performs no Jira mutation.
- Never writes credential values to output or preview artifacts.

## Credential Sources

Credential values must come from the target machine at runtime. Do not put token values in config files or commit them.

Lookup order:

1. API token environment variable selected by `--api-token-env`.
2. Credential file selected by `--credential-file`.
3. Config `api_token_env`.
4. Config `api_token_file`.
5. `JIRA_API_TOKEN`.
6. File named by `JIRA_API_TOKEN_FILE`.
7. Optional target-machine default file `~/.openclaw/credentials/jira_api_token.txt`.

The source report is redacted. It reports source kind/name/path and status, never the token value.

Required non-secret settings:

- `JIRA_EMAIL`, `--email`, or config `email`.
- `JIRA_BASE_URL`, `--base-url`, config `base_url`, or a parseable base URL from the issue URL.

## Dry Run

PowerShell:

```powershell
cd D:\openclaw-test-master-jira
$env:PYTHONPATH = "$PWD\src"
$env:JIRA_BASE_URL = "https://your-domain.atlassian.net"
$env:JIRA_EMAIL = "you@example.com"
$env:JIRA_API_TOKEN = "<set on target machine only>"
python -m openclaw_test_master_jira --issue-url "https://your-domain.atlassian.net/browse/PROJ-123" --dry-run --preview-dir .\out
```

Dry-run output writes:

```text
out/PROJ-123-test-cases-preview.json
```

The preview contains classification, generated cases, and the exact Jira comment payload that would be posted.

## Post Comment

Non-dry-run is the default. On a remote target with credentials configured:

```powershell
cd D:\openclaw-test-master-jira
$env:PYTHONPATH = "$PWD\src"
python -m openclaw_test_master_jira --issue-url "https://your-domain.atlassian.net/browse/PROJ-123"
```

This posts generated test cases to:

```text
POST /rest/api/3/issue/PROJ-123/comment
```

If classification fails, no comment is posted and no test cases are fabricated.

## Config File

Use `config.example.json` as a template. Config may define source names and paths, but not token values.

```powershell
python -m openclaw_test_master_jira --config .\config.example.json --issue-url "https://your-domain.atlassian.net/browse/PROJ-123" --dry-run
```

## Offline Smoke Test

No live Jira is required:

```powershell
cd D:\openclaw-test-master-jira
$env:PYTHONPATH = "$PWD\src"
python -m unittest discover -s tests
```

The smoke test uses a mocked Jira response and proves URL parsing, classification, secret redaction, test generation, and Jira comment payload format.

## Exit Codes

- `0`: success, dry-run preview written or Jira comment posted.
- `2`: blocker/refusal, no mutation and no fabricated tests.
- `1`: unexpected local execution error.
