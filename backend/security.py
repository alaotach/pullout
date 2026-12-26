"""URL validation, SSRF protection, filename sanitization, and lightweight rate limiting."""

from __future__ import annotations

import ipaddress
import re
import socket
import threading
import time
from collections import defaultdict, deque
from urllib.parse import urlparse

from backend.config import ALLOW_PRIVATE_NETWORKS, RATE_LIMIT_PER_MINUTE

_FILENAME_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]+')
_WHITESPACE_RUN = re.compile(r"\s+")
_MAX_FILENAME_LEN = 120


def validate_url(raw_url: str) -> str:
    """Validate that a user-supplied URL is HTTP(S) and does not target internal/cloud-metadata IPs."""
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("Please enter a video URL.")

    if len(url) > 2048:
        raise ValueError("URL is too long.")

    parsed = urlparse(url)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Only http:// and https:// URLs are supported.")

    hostname = parsed.hostname
    if not hostname:
        raise ValueError("URL must include a valid hostname.")

    if hostname.lower() in {"localhost", "metadata.google.internal"}:
        if not ALLOW_PRIVATE_NETWORKS:
            raise ValueError("Local or internal URLs are not allowed.")

    if not ALLOW_PRIVATE_NETWORKS:
        _assert_public_host(hostname)

    return url


def _assert_public_host(hostname: str) -> None:
    """Block loopback, RFC1918 private ranges, link-local (AWS IMDS 169.254.169.254), and multicast."""
    # First check if hostname is already an IP literal
    try:
        ip = ipaddress.ip_address(hostname)
        _check_ip_allowed(ip)
        return
    except ValueError:
        pass

    try:
        addr_info = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve hostname: {hostname}") from exc

    if not addr_info:
        raise ValueError(f"Could not resolve hostname: {hostname}")

    for info in addr_info:
        sockaddr = info[4]
        if not sockaddr:
            continue
        ip_str = sockaddr[0]
        try:
            ip = ipaddress.ip_address(ip_str)
            _check_ip_allowed(ip)
        except ValueError as exc:
            raise ValueError(f"Blocked non-public address for {hostname}") from exc


def _check_ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise ValueError("Requests to private, loopback, or metadata IP addresses are blocked.")


def sanitize_filename(name: str, fallback: str = "video") -> str:
    """Produce a safe, cross-platform download filename stem."""
    cleaned = _FILENAME_UNSAFE.sub(" ", name or "")
    cleaned = _WHITESPACE_RUN.sub(" ", cleaned).strip(" ._-")
    if not cleaned:
        cleaned = fallback
    if len(cleaned) > _MAX_FILENAME_LEN:
        cleaned = cleaned[:_MAX_FILENAME_LEN].rstrip(" ._-")
    return cleaned or fallback


class SlidingWindowRateLimiter:
    """Thread-safe in-memory per-IP rate limiter for API endpoints."""

    def __init__(self, limit: int = RATE_LIMIT_PER_MINUTE, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if self.limit <= 0:
            return True
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


rate_limiter = SlidingWindowRateLimiter()
