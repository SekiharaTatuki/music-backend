from __future__ import annotations

from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from ..errors import MediaNotSupportedError
from ..http_client import SafeHTTPClient
from ..models import AnalyzeResponse, MediaFormat
from .base import MediaAdapter, ResolvedMedia


DIRECT_EXTENSIONS = {"mp3", "m4a", "aac", "opus", "ogg", "wav", "flac", "mp4", "webm"}


def extension_from_url(url: str) -> str:
    suffix = PurePosixPath(unquote(urlsplit(url).path)).suffix.lower().lstrip(".")
    return suffix if suffix in DIRECT_EXTENSIONS else ""


def title_from_url(url: str) -> str:
    name = PurePosixPath(unquote(urlsplit(url).path)).stem.strip()
    return name or "media"


class DirectFileAdapter(MediaAdapter):
    name = "direct_file"

    def __init__(self, http: SafeHTTPClient) -> None:
        self.http = http

    def can_handle(self, url: str) -> bool:
        return bool(extension_from_url(url))

    async def analyze(self, url: str) -> ResolvedMedia:
        extension = extension_from_url(url)
        if not extension:
            raise MediaNotSupportedError()
        probe = await self.http.probe(url)
        if not (
            probe.content_type.startswith("audio/")
            or probe.content_type.startswith("video/")
            or probe.content_type in {"application/octet-stream", "binary/octet-stream"}
        ):
            raise MediaNotSupportedError()
        kind = "audio" if extension not in {"mp4", "webm"} else "video"
        info = AnalyzeResponse(
            title=title_from_url(probe.final_url),
            source=self.name,
            formats=[
                MediaFormat(
                    format_id="direct",
                    ext=extension,
                    mime_type=probe.content_type,
                    filesize=probe.content_length,
                    acodec=extension if kind == "audio" else None,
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

