from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


ISSUE_KEY_RE = re.compile(r"(?<![A-Z0-9])([A-Z][A-Z0-9]+-\d+)(?![A-Z0-9])", re.I)


class JiraUrlError(ValueError):
    """Raised when an issue URL is missing or cannot be parsed."""


class JiraApiError(RuntimeError):
    """Raised when Jira API access fails."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class IssueRef:
    key: str
    base_url: str
    browse_url: str


class JiraClient:
    def __init__(self, base_url: str, email: str, api_token: str):
        self.base_url = base_url.rstrip("/")
        self.email = email
        self.api_token = api_token

    def fetch_issue(self, key: str) -> dict[str, Any]:
        fields = "summary,description,issuetype,labels,components,status,priority"
        path = f"/rest/api/3/issue/{urllib.parse.quote(key)}"
        query = urllib.parse.urlencode({"fields": fields})
        return self._request("GET", f"{path}?{query}")

    def post_comment(self, key: str, payload: dict[str, Any]) -> dict[str, Any]:
        path = f"/rest/api/3/issue/{urllib.parse.quote(key)}/comment"
        return self._request("POST", path, payload)

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        body = None
        headers = {
            "Accept": "application/json",
            "User-Agent": "openclaw-test-master-jira/0.1",
            "Authorization": _basic_auth(self.email, self.api_token),
        }
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = _safe_error_body(exc)
            raise JiraApiError(
                f"Jira API {method} failed with HTTP {exc.code}: {detail}",
                status=exc.code,
            ) from exc
        except urllib.error.URLError as exc:
            raise JiraApiError(f"Jira API {method} failed: {exc.reason}") from exc
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise JiraApiError("Jira API returned non-JSON response") from exc
        if not isinstance(parsed, dict):
            raise JiraApiError("Jira API returned unexpected JSON shape")
        return parsed


def parse_issue_url(issue_url: str | None) -> IssueRef:
    if not issue_url or not issue_url.strip():
        raise JiraUrlError("missing Jira issue URL")
    parsed = urllib.parse.urlparse(issue_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise JiraUrlError("Jira issue URL must be an http(s) URL")

    key_match = ISSUE_KEY_RE.search(parsed.path)
    if not key_match:
        key_match = ISSUE_KEY_RE.search(parsed.query)
    if not key_match:
        raise JiraUrlError("could not find Jira issue key in URL")
    key = key_match.group(1).upper()

    path_segments = [segment for segment in parsed.path.split("/") if segment]
    base_segments: list[str] = []
    lower_segments = [segment.lower() for segment in path_segments]
    if "browse" in lower_segments:
        browse_index = lower_segments.index("browse")
        base_segments = path_segments[:browse_index]
    base_path = "/" + "/".join(base_segments) if base_segments else ""
    base_url = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, base_path, "", "", ""))
    browse_url = urllib.parse.urlunparse(
        (parsed.scheme, parsed.netloc, f"{base_path}/browse/{key}", "", "", "")
    )
    return IssueRef(key=key, base_url=base_url.rstrip("/"), browse_url=browse_url)


def _basic_auth(email: str, api_token: str) -> str:
    raw = f"{email}:{api_token}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def _safe_error_body(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception:
        return exc.reason
    if not raw:
        return exc.reason
    return raw[:500]
