from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.error import HTTPError, URLError
from urllib.request import (
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from .errors import DownloadError, LimitExceededError, PublicError
from .security import SSRFGuard


@dataclass(frozen=True)
class HTTPProbe:
    final_url: str
    content_type: str
    content_length: Optional[int]


class _SafeRedirectHandler(HTTPRedirectHandler):
    def __init__(self, guard: SSRFGuard) -> None:
        super().__init__()
        self._guard = guard

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        self._guard.validate_sync(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class SafeHTTPClient:
    USER_AGENT = "AutoMusicMediaBackend/0.1"

    def __init__(
        self,
        guard: SSRFGuard,
        timeout_seconds: int,
        max_file_bytes: int,
    ) -> None:
        self.guard = guard
        self.timeout_seconds = timeout_seconds
        self.max_file_bytes = max_file_bytes

    def _opener(self):  # type: ignore[no-untyped-def]
        return build_opener(ProxyHandler({}), _SafeRedirectHandler(self.guard))

    @staticmethod
    def _length(value: Optional[str]) -> Optional[int]:
        if not value:
            return None
        try:
            return int(value)
        except ValueError:
            return None

    def _probe_sync(self, url: str) -> HTTPProbe:
        self.guard.validate_sync(url)
        opener = self._opener()
        headers = {"User-Agent": self.USER_AGENT, "Accept": "*/*"}
        request = Request(url, headers=headers, method="HEAD")
        try:
            response = opener.open(request, timeout=self.timeout_seconds)
        except HTTPError as exc:
            if exc.code not in {400, 403, 405, 501}:
                raise DownloadError() from exc
            request = Request(
                url,
                headers={**headers, "Range": "bytes=0-0"},
                method="GET",
            )
            try:
                response = opener.open(request, timeout=self.timeout_seconds)
            except (HTTPError, URLError, TimeoutError, PublicError) as fallback_exc:
                if isinstance(fallback_exc, PublicError):
                    raise
                raise DownloadError() from fallback_exc
        except PublicError:
            raise
        except (URLError, TimeoutError) as exc:
            raise DownloadError() from exc

        with response:
            content_type = response.headers.get_content_type() or "application/octet-stream"
            content_length = self._length(response.headers.get("Content-Length"))
            if content_length is not None and content_length > self.max_file_bytes:
                raise LimitExceededError("ファイル容量が上限を超えています。")
            return HTTPProbe(response.geturl(), content_type, content_length)

    async def probe(self, url: str) -> HTTPProbe:
        return await asyncio.to_thread(self._probe_sync, url)

    def _download_sync(
        self,
        url: str,
        destination: Path,
        progress: Callable[[float], None],
    ) -> Path:
        self.guard.validate_sync(url)
        request = Request(
            url,
            headers={"User-Agent": self.USER_AGENT, "Accept": "*/*"},
            method="GET",
        )
        try:
            response = self._opener().open(request, timeout=self.timeout_seconds)
        except PublicError:
            raise
        except (HTTPError, URLError, TimeoutError) as exc:
            raise DownloadError() from exc

        destination.parent.mkdir(parents=True, exist_ok=True)
        received = 0
        try:
            with response, destination.open("wb") as output:
                declared = self._length(response.headers.get("Content-Length"))
                if declared is not None and declared > self.max_file_bytes:
                    raise LimitExceededError("ファイル容量が上限を超えています。")
                while True:
                    chunk = response.read(256 * 1024)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > self.max_file_bytes:
                        raise LimitExceededError("ファイル容量が上限を超えています。")
                    output.write(chunk)
                    if declared:
                        progress(min(1.0, received / declared))
            progress(1.0)
            return destination
        except Exception:
            destination.unlink(missing_ok=True)
            raise

    async def download(
        self,
        url: str,
        destination: Path,
        progress: Callable[[float], None],
    ) -> Path:
        return await asyncio.to_thread(self._download_sync, url, destination, progress)
