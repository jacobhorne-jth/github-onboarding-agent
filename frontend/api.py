"""HTTP client for the backend. Every failure becomes a readable ApiError."""

import json
from collections.abc import Iterator

import requests


# Free hosting puts an idle server to sleep, and waking it can take over a minute.
WAKE_TIMEOUT_S = 180


class ApiError(Exception):
    pass


class Api:
    def __init__(self, base_url: str, headers: dict[str, str] | None = None):
        self._base_url = base_url.rstrip("/")
        self._headers = headers or {}

    def _send(self, method: str, path: str, timeout, **kwargs) -> requests.Response:
        try:
            response = requests.request(
                method, self._base_url + path, timeout=timeout, headers=self._headers, **kwargs
            )
        except requests.Timeout as exc:
            raise ApiError("The server took too long to respond. It may still be starting. Try again in a minute.") from exc
        except requests.RequestException as exc:
            raise ApiError(
                "The server is not reachable. If it was idle, it may need a minute to start."
            ) from exc
        if not response.ok:
            raise ApiError(self._message(response))
        return response

    @staticmethod
    def _message(response: requests.Response) -> str:
        fallback = f"The server returned an error ({response.status_code})."
        try:
            return response.json()["error"]["message"] or fallback
        except (ValueError, KeyError, TypeError):
            return fallback

    def _request(self, method: str, path: str, timeout: float, **kwargs):
        try:
            return self._send(method, path, timeout, **kwargs).json()
        except ValueError as exc:
            raise ApiError("The server sent an unreadable reply.") from exc

    def _stream(self, path: str, body: dict) -> Iterator[tuple[str, dict]]:
        """Yield ("event", ...) items and finally one ("result", ...)."""
        # The read timeout applies between lines, not to the whole reply.
        response = self._send("POST", path, (15, 150), json=body, stream=True)
        try:
            with response:
                for line in response.iter_lines():
                    if not line:
                        continue
                    item = json.loads(line)
                    if item["type"] == "error":
                        raise ApiError(item["data"]["message"])
                    yield item["type"], item["data"]
                    if item["type"] == "result":
                        return
        except (requests.RequestException, ValueError) as exc:
            raise ApiError("The connection to the server was lost. Try again.") from exc
        raise ApiError("The server stopped before finishing. Try again.")

    def demos(self) -> list[dict]:
        return self._request("GET", "/demos", timeout=WAKE_TIMEOUT_S)

    def public_ingest(self) -> bool:
        return self._request("GET", "/health", timeout=WAKE_TIMEOUT_S)["public_ingest"]

    def ask(self, repo_id: str, commit_sha: str, query: str) -> Iterator[tuple[str, dict]]:
        body = {"repo_id": repo_id, "commit_sha": commit_sha, "query": query}
        return self._stream("/chat/stream", body)

    def brief(self, repo_id: str, commit_sha: str, refresh: bool) -> Iterator[tuple[str, dict]]:
        body = {"repo_id": repo_id, "commit_sha": commit_sha, "refresh": refresh}
        return self._stream("/brief/stream", body)

    def start_ingest(self, repo_url: str, branch: str | None) -> dict:
        body = {"repo_url": repo_url, "branch": branch or None}
        return self._request("POST", "/ingest", timeout=60, json=body)

    def ingest_status(self, job_id: str) -> dict:
        return self._request("GET", f"/ingest/{job_id}", timeout=30)
