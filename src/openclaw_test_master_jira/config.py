from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_BASE_URL_ENV = "JIRA_BASE_URL"
DEFAULT_EMAIL_ENV = "JIRA_EMAIL"
DEFAULT_TOKEN_ENV = "JIRA_API_TOKEN"
DEFAULT_TOKEN_FILE_ENV = "JIRA_API_TOKEN_FILE"
DEFAULT_TOKEN_FILE = "~/.openclaw/credentials/jira_api_token.txt"

FORBIDDEN_INLINE_SECRET_KEYS = {
    "api_key",
    "api_token",
    "auth_token",
    "jira_api_key",
    "jira_api_token",
    "password",
    "secret",
    "token",
}


class ConfigurationError(ValueError):
    """Raised when runtime configuration is unsafe or incomplete."""


@dataclass(frozen=True)
class CredentialReport:
    kind: str
    source: str
    status: str

    def as_dict(self) -> dict[str, str]:
        result = {
            "kind": self.kind,
            "source": self.source,
            "status": self.status,
        }
        if self.status == "loaded":
            result["value"] = "<redacted>"
        return result


@dataclass
class JiraSettings:
    base_url: str | None
    email: str | None
    token: str | None = field(default=None, repr=False)
    credential_report: CredentialReport = field(
        default_factory=lambda: CredentialReport("none", "none", "missing")
    )
    attempted_credential_sources: list[CredentialReport] = field(default_factory=list)

    def redacted_report(self) -> dict[str, Any]:
        return {
            "base_url": self.base_url,
            "email": "<configured>" if self.email else None,
            "credential_source": self.credential_report.as_dict(),
            "attempted_credential_sources": [
                item.as_dict() for item in self.attempted_credential_sources
            ],
        }


def load_config_file(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    config_path = Path(path).expanduser()
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigurationError(f"config file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"config file is not valid JSON: {path}") from exc
    if not isinstance(data, dict):
        raise ConfigurationError("config file must contain a JSON object")
    forbidden = sorted(_find_forbidden_inline_secret_keys(data))
    if forbidden:
        names = ", ".join(forbidden)
        raise ConfigurationError(
            f"inline Jira secret fields are refused in config: {names}; "
            "use api_token_env or api_token_file instead"
        )
    return data


def load_settings(args: Any, issue_base_url: str | None = None) -> JiraSettings:
    config = load_config_file(getattr(args, "config", None))

    base_url = (
        getattr(args, "base_url", None)
        or config.get("base_url")
        or _env_from_config(config, "base_url_env", DEFAULT_BASE_URL_ENV)
        or issue_base_url
    )
    email = (
        getattr(args, "email", None)
        or config.get("email")
        or _env_from_config(config, "email_env", DEFAULT_EMAIL_ENV)
    )

    token, chosen, attempts = _load_api_token(args, config)

    return JiraSettings(
        base_url=_normalize_base_url(base_url),
        email=email.strip() if isinstance(email, str) and email.strip() else None,
        token=token,
        credential_report=chosen,
        attempted_credential_sources=attempts,
    )


def missing_live_requirements(settings: JiraSettings) -> list[str]:
    missing: list[str] = []
    if not settings.base_url:
        missing.append("jira_base_url")
    if not settings.email:
        missing.append("jira_email")
    if not settings.token:
        missing.append("jira_api_token")
    return missing


def _load_api_token(
    args: Any, config: dict[str, Any]
) -> tuple[str | None, CredentialReport, list[CredentialReport]]:
    attempts: list[CredentialReport] = []

    env_names = _dedupe(
        [
            getattr(args, "api_token_env", None),
            config.get("api_token_env"),
            DEFAULT_TOKEN_ENV,
        ]
    )
    file_paths = _dedupe(
        [
            getattr(args, "credential_file", None),
            config.get("api_token_file"),
            os.environ.get(DEFAULT_TOKEN_FILE_ENV),
            DEFAULT_TOKEN_FILE,
        ]
    )

    for env_name in env_names:
        if not env_name:
            continue
        value = os.environ.get(env_name)
        report = CredentialReport("env", env_name, "loaded" if value else "missing")
        attempts.append(report)
        if value:
            return value.strip(), report, attempts

    for raw_path in file_paths:
        if not raw_path:
            continue
        report_source = _redact_path(raw_path)
        path = Path(str(raw_path)).expanduser()
        if not path.exists():
            attempts.append(CredentialReport("file", report_source, "missing"))
            continue
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            attempts.append(CredentialReport("file", report_source, "unreadable"))
            continue
        report = CredentialReport("file", report_source, "loaded" if value else "empty")
        attempts.append(report)
        if value:
            return value, report, attempts

    chosen = attempts[-1] if attempts else CredentialReport("none", "none", "missing")
    return None, chosen, attempts


def _find_forbidden_inline_secret_keys(value: Any, prefix: str = "") -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            qualified = f"{prefix}.{key_text}" if prefix else key_text
            if key_text.lower() in FORBIDDEN_INLINE_SECRET_KEYS:
                found.add(qualified)
            found.update(_find_forbidden_inline_secret_keys(child, qualified))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.update(_find_forbidden_inline_secret_keys(child, f"{prefix}[{index}]"))
    return found


def _env_from_config(config: dict[str, Any], env_key: str, default_name: str) -> str | None:
    env_name = config.get(env_key) or default_name
    if not isinstance(env_name, str) or not env_name:
        return None
    value = os.environ.get(env_name)
    return value.strip() if value and value.strip() else None


def _normalize_base_url(value: str | None) -> str | None:
    if not value:
        return None
    return value.strip().rstrip("/")


def _redact_path(path: str | os.PathLike[str]) -> str:
    raw = str(path)
    expanded = Path(raw).expanduser()
    home = Path.home()
    try:
        return "~/" + expanded.relative_to(home).as_posix()
    except ValueError:
        return raw


def _dedupe(values: list[Any]) -> list[Any]:
    seen: set[str] = set()
    result: list[Any] = []
    for value in values:
        if value is None:
            continue
        key = str(value)
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result
