"""Send approved data onward with a webhook (an HTTP POST to a URL the user gave).

The demo is public, so a webhook URL is untrusted input: without checks, anyone could
make our server POST to internal addresses (SSRF). We only allow http(s) URLs whose host
resolves to public IP addresses, and we never follow redirects.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import get_settings


class WebhookURLError(ValueError):
    pass


def _is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def validate_webhook_url(url: str, allow_private: bool | None = None) -> str:
    """Return the URL if it is safe to call, else raise WebhookURLError."""
    allow = get_settings().webhook_allow_private if allow_private is None else allow_private
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise WebhookURLError("Webhook URL must start with http:// or https://")
    if len(url) > 1024:
        raise WebhookURLError("Webhook URL is too long")
    if allow:
        return url
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise WebhookURLError(f"Webhook host {parsed.hostname!r} does not resolve") from exc
    if not infos or not all(_is_public(str(info[4][0])) for info in infos):
        raise WebhookURLError("Webhook URL must point to a public internet address")
    return url


@dataclass
class WebhookResult:
    status_code: int | None
    error: str | None


def send_webhook(url: str, payload: dict[str, Any]) -> WebhookResult:
    settings = get_settings()
    try:
        validate_webhook_url(url)  # re-check at send time: DNS can change after upload
        response = httpx.post(
            url,
            json=payload,
            timeout=settings.webhook_timeout_s,
            follow_redirects=False,
            headers={"User-Agent": "DocExtract-Webhook/1.0"},
        )
        return WebhookResult(response.status_code, None)
    except (httpx.HTTPError, WebhookURLError) as exc:
        return WebhookResult(None, f"{type(exc).__name__}: {exc}")
