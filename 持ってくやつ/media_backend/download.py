from __future__ import annotations

from pathlib import Path
from typing import Callable

from .http_client import SafeHTTPClient


class DownloadService:
    def __init__(self, http: SafeHTTPClient) -> None:
        self.http = http

    async def download(
        self,
        url: str,
        destination: Path,
        progress: Callable[[float], None],
    ) -> Path:
        return await self.http.download(url, destination, progress)

