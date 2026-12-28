"""Limits that make it safe to put the API on the internet."""

import hmac
import ipaddress
import threading
import time
from collections import deque

from fastapi import HTTPException, Request

from agent.config import Settings, get_settings
from agent.demos import load_demos

WINDOW_S = 3600
MAX_TRACKED = 10_000


class RateLimiter:
    """Counts requests per key over the past hour, in memory for one server process."""

    def __init__(self) -> None:
        self._seen: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def wait_time(self, key: str, limit: int) -> float:
        """Record a request and return 0, or return the seconds until one is allowed."""
        now = time.monotonic()
        with self._lock:
            if len(self._seen) >= MAX_TRACKED:
                self._seen = {k: t for k, t in self._seen.items() if t[-1] > now - WINDOW_S}
            times = self._seen.setdefault(key, deque())
            while times and times[0] <= now - WINDOW_S:
                times.popleft()
            if len(times) >= limit:
                return times[0] + WINDOW_S - now
            times.append(now)
            return 0


limiter = RateLimiter()


def require_public_ingest() -> None:
    if not get_settings().allow_public_ingest:
        raise HTTPException(403, "Indexing other repositories is turned off on this server.")


def check_query(request: Request, repo_id: str, commit_sha: str) -> None:
    """Allow a question or a brief, or explain why not."""
    settings = get_settings()
    if not settings.allow_public_ingest and not any(
        (demo.repo_id, demo.commit_sha) == (repo_id, commit_sha) for demo in load_demos()
    ):
        raise HTTPException(403, "This server only answers questions about its demo repositories.")
    if settings.rate_limit_per_hour <= 0:
        return
    wait = limiter.wait_time(visitor(request, settings), settings.rate_limit_per_hour)
    if wait:
        minutes = int(wait // 60) + 1
        raise HTTPException(
            429,
            f"You have reached the limit of {settings.rate_limit_per_hour} requests per hour. "
            f"Try again in {minutes} minute{'s' if minutes > 1 else ''}.",
            headers={"Retry-After": str(int(wait) + 1)},
        )


def visitor(request: Request, settings: Settings) -> str:
    """The address to count requests against.

    The UI calls the API from its own server, so it passes on the visitor's address.
    That is believed only with the shared secret, because anyone can send the header.
    """
    secret = request.headers.get("x-ui-secret", "")
    if settings.ui_secret and hmac.compare_digest(secret.encode(), settings.ui_secret.encode()):
        chain, proxies = request.headers.get("x-visitor-chain", ""), settings.ui_trusted_proxies
    else:
        peer = request.client.host if request.client else ""
        chain = f"{request.headers.get('x-forwarded-for', '')},{peer}"
        proxies = settings.trusted_proxies
    return _network(_pick(chain, proxies))


def _pick(chain: str, proxies: int) -> str:
    """Each proxy appends the address it saw, so only the last entries can be trusted."""
    addresses = [part.strip() for part in chain.split(",") if part.strip()]
    return addresses[-min(proxies + 1, len(addresses))] if addresses else "unknown"


def _network(address: str) -> str:
    """Group IPv6 by /64, because one household or server controls that many addresses."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return "unknown"
    if ip.version == 6:
        return str(ip.ipv4_mapped or ipaddress.ip_network((int(ip), 64), strict=False))
    return str(ip)
