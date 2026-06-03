from __future__ import annotations

import socket
import time
from collections.abc import Callable
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, TypeVar
from urllib.parse import urlparse

from parallel import APIConnectionError, APIStatusError, Parallel

from ln_monitor.config import Settings

T = TypeVar("T")


def build_parallel_client(settings: Settings) -> Parallel:
    settings.require_parallel()
    return Parallel(
        api_key=settings.parallel_api_key,
        base_url=settings.parallel_base_url,
        timeout=settings.parallel_timeout_seconds,
    )


def with_parallel_retry(
    operation: Callable[[], T],
    *,
    settings: Settings,
    action: str,
) -> T:
    last_error: Exception | None = None
    attempts = max(1, settings.parallel_request_retries + 1)

    for attempt in range(1, attempts + 1):
        try:
            with _parallel_dns_fallback(settings):
                _ensure_parallel_host_resolves(settings)
                return operation()
        except APIStatusError:
            raise
        except (APIConnectionError, OSError) as exc:
            last_error = exc
            if attempt >= attempts:
                break
            time.sleep(
                _retry_delay_seconds(
                    settings.parallel_retry_backoff_seconds,
                    settings.parallel_retry_max_delay_seconds,
                    attempt,
                )
            )

    if last_error is None:
        raise RuntimeError(f"Parallel API request failed before {action} could start.")
    raise RuntimeError(
        f"Parallel API request failed after {attempts} attempts while {action}. "
        f"Could not consistently reach {settings.parallel_base_url}. "
        "This usually means transient DNS or outbound network instability."
    ) from last_error


def _retry_delay_seconds(base_delay: float, max_delay: float, attempt: int) -> float:
    delay = max(0.0, base_delay) * (2 ** (attempt - 1))
    return min(delay, max(0.0, max_delay))


def _ensure_parallel_host_resolves(settings: Settings) -> None:
    host = _parallel_host(settings)
    if not host:
        raise RuntimeError(f"PARALLEL_BASE_URL must include a hostname: {settings.parallel_base_url!r}")
    socket.getaddrinfo(host, 443)


def _parallel_host(settings: Settings) -> str | None:
    return urlparse(settings.parallel_base_url).hostname


@contextmanager
def _parallel_dns_fallback(settings: Settings) -> Iterator[None]:
    host = _parallel_host(settings)
    fallback_ips = settings.parallel_host_fallback_ips
    if not host or not fallback_ips:
        yield
        return

    original_getaddrinfo = socket.getaddrinfo

    def fallback_getaddrinfo(
        request_host: str,
        port: int | str | None,
        family: int = 0,
        type: int = 0,
        proto: int = 0,
        flags: int = 0,
    ) -> list[tuple[int, int, int, str, Any]]:
        try:
            return original_getaddrinfo(request_host, port, family, type, proto, flags)
        except OSError:
            if request_host != host:
                raise
            return [
                _fallback_addrinfo(ip, port, family=family, socktype=type, proto=proto)
                for ip in fallback_ips
            ]

    socket.getaddrinfo = fallback_getaddrinfo
    try:
        yield
    finally:
        socket.getaddrinfo = original_getaddrinfo


def _fallback_addrinfo(
    ip: str,
    port: int | str | None,
    *,
    family: int,
    socktype: int,
    proto: int,
) -> tuple[int, int, int, str, Any]:
    resolved_family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    return (
        resolved_family,
        socktype or socket.SOCK_STREAM,
        proto or socket.IPPROTO_TCP,
        "",
        (ip, int(port or 443)),
    )
