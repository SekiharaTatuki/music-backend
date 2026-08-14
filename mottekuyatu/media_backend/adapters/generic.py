from __future__ import annotations

import mimetypes
from urllib.parse import urlsplit

from ..errors import MediaNotSupportedError
from ..http_client import SafeHTTPClient
from ..models import AnalyzeResponse, MediaFormat
from .base import MediaAdapter, ResolvedMedia
from .direct import DIRECT_EXTENSIONS, extension_from_url, title_from_url


class GenericHTTPAdapter(MediaAdapter):
    name = "generic_http"

    def __init__(self, http: SafeHTTPClient) -> None:
        self.http = http

    def can_handle(self, url: str) -> bool:
        return urlsplit(url).scheme.lower() in {"http", "https"}

    async def analyze(self, url: str) -> ResolvedMedia:
        probe = await self.http.probe(url)
        if not (probe.content_type.startswith("audio/") or probe.content_type.startswith("video/")):
            raise MediaNotSupportedError()
        extension = extension_from_url(probe.final_url)
        if not extension:
            guessed = mimetypes.guess_extension(probe.content_type) or ".bin"
            extension = guessed.lstrip(".")
        if extension not in DIRECT_EXTENSIONS:
            extension = "bin"
        info = AnalyzeResponse(
            title=title_from_url(probe.final_url),
            source=self.name,
            formats=[
                MediaFormat(
                    format_id="http",
                    ext=extension,
                    mime_type=probe.content_type,
                    filesize=probe.content_length,
                )
            ],
            estimated_size=probe.content_length,
        )
        return ResolvedMedia(
            info=info,
            adapter_name=self.name,
            original_url=url,
            download_url=probe.final_url,
            extension=extension,
        )

