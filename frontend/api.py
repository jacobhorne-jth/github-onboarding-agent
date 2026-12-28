"""HTTP client for the backend. Every failure becomes a readable ApiError."""

import requests


class ApiError(Exception):
    pass


class Api:
    def __init__(self, base_url: str):
        self._base_url = base_url.rstrip("/")

    def _request(self, method: str, path: str, timeout: float, **kwargs):
        try:
            response = requests.request(method, self._base_url + path, timeout=timeout, **kwargs)
        except requests.Timeout as exc:
            raise ApiError("The server took too long to respond. Try again.") from exc
        except requests.RequestException as exc:
            raise ApiError(
                "The server is not reachable. If it was idle, it may need a minute to start."
            ) from exc
        try:
            body = response.json()
        except ValueError as exc:
            raise ApiError(f"The server returned an error ({response.status_code}).") from exc
        if not response.ok:
            detail = body.get("error", {}) if isinstance(body, dict) else {}
            raise ApiError(
                detail.get("message") or f"The server returned an error ({response.status_code})."
            )
        return body

    def demos(self) -> list[dict]:
        return self._request("GET", "/demos", timeout=60)

    def ask(self, repo_id: str, commit_sha: str, query: str) -> dict:
        body = {"repo_id": repo_id, "commit_sha": commit_sha, "query": query}
        return self._request("POST", "/chat", timeout=150, json=body)

    def start_ingest(self, repo_url: str, branch: str | None) -> dict:
        body = {"repo_url": repo_url, "branch": branch or None}
        return self._request("POST", "/ingest", timeout=60, json=body)

    def ingest_status(self, job_id: str) -> dict:
        return self._request("GET", f"/ingest/{job_id}", timeout=30)
