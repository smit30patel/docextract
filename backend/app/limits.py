"""Rate limiting (slowapi) for endpoints that can trigger an LLM call."""

from fastapi import Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import get_settings


def client_ip(request: Request) -> str:
    """The visitor's IP, for per-IP limits.

    Behind a hosting proxy the socket peer is the proxy, so we read X-Forwarded-For. Proxies
    such as Render's append to that header rather than replace it, and a visitor can send their
    own fake entries first. So we never take the leftmost entry: we count TRUSTED_PROXY_HOPS
    entries from the right, the ones our own infrastructure added.
    """
    hops = get_settings().trusted_proxy_hops
    if hops > 0:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",")]
        chain = [p for p in chain if p]
        if len(chain) >= hops:
            return chain[-hops]
    return get_remote_address(request)


limiter = Limiter(key_func=client_ip)


def llm_rate_limit() -> str:
    return get_settings().llm_rate_limit
