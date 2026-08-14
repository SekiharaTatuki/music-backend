from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Callable, Iterable, Tuple
from urllib.parse import SplitResult, urlsplit, urlunsplit

from .errors import InvalidUrlError, UnsafeUrlError

Resolver = Callable[..., Iterable[Tuple[object, ...]]]


class SSRFGuard:
    """Validates schemes, host names, and every DNS result before a request."""

    def __init__(self, resolver: Resolver = socket.getaddrinfo) -> None:
        self._resolver = resolver

    @staticmethod
    def parse(url: str) -> SplitResult:
        try:
            parsed = urlsplit(url)
            port = parsed.port
        except (TypeError, ValueError) as exc:
            raise InvalidUrlError() from exc
        if parsed.scheme.lower() not in {"http", "https"}:
            raise InvalidUrlError("http:// または https:// のURLを指定してください。")
        if not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise InvalidUrlError()
        if port is not None and not 1 <= port <= 65535:
            raise InvalidUrlError()
        return parsed

    @staticmethod
    def _ensure_public(addresses: Iterable[str]) -> None:
        found = False
        for value in addresses:
            found = True
            try:
                address = ipaddress.ip_address(value.split("%", 1)[0])
            except ValueError as exc:
                raise UnsafeUrlError() from exc
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            if not address.is_global:
                raise UnsafeUrlError()
        if not found:
            raise InvalidUrlError("URLのホスト名を解決できませんでした。")

    def validate_sync(self, url: str) -> str:
        parsed = self.parse(url)
        hostname = parsed.hostname or ""
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        try:
            literal = ipaddress.ip_address(hostname.split("%", 1)[0])
        except ValueError:
            literal = None

        if literal is not None:
            self._ensure_public([str(literal)])
        else:
            try:
                records = self._resolver(hostname, port, type=socket.SOCK_STREAM)
            except (OSError, socket.gaierror) as exc:
                raise InvalidUrlError("URLのホスト名を解決できませんでした。") from exc
            self._ensure_public(str(record[4][0]) for record in records)
        return url

    async def validate(self, url: str) -> str:
        return await asyncio.to_thread(self.validate_sync, url)


def redact_url(url: str) -> str:
    """Returns a log-safe origin without credentials, path, query, or fragment."""

    try:
        parsed = urlsplit(url)
        host = parsed.hostname or "invalid-host"
        if parsed.port:
            host = f"{host}:{parsed.port}"
        return urlunsplit((parsed.scheme, host, "", "", ""))
    except (TypeError, ValueError):
        return "<invalid-url>"
