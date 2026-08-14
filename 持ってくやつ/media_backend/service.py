from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Callable, Optional, Tuple
from urllib.parse import urlsplit

from .adapters.base import ResolvedMedia
from .adapters.ytdlp import YtDlpAdapter
from .config import Settings
from .download import DownloadService
from .errors import DownloadError, LimitExceededError
from .ffmpeg import FFmpegService
from .models import AnalyzeResponse, DownloadRequest, JobStatus
from .resolver import MediaResolver
from .security import SSRFGuard, redact_url

logger = logging.getLogger(__name__)
ProgressCallback = Callable[[JobStatus, int], None]


def safe_filename(value: str, fallback: str = "audio") -> str:
    cleaned = re.sub(r"[^\w\-. ]+", "_", value, flags=re.UNICODE).strip(" ._")
    return (cleaned[:120] or fallback)


IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


def guess_image_extension(url: str) -> str:
    suffix = Path(urlsplit(url).path).suffix.lower().lstrip(".")
    return suffix if suffix in IMAGE_EXTENSIONS else "jpg"


class MediaService:
    def __init__(
        self,
        settings: Settings,
        resolver: MediaResolver,
        downloader: DownloadService,
        ffmpeg: FFmpegService,
        ytdlp: YtDlpAdapter,
        guard: SSRFGuard,
    ) -> None:
        self.settings = settings
        self.resolver = resolver
        self.downloader = downloader
        self.ffmpeg = ffmpeg
        self.ytdlp = ytdlp
        self.guard = guard

    async def analyze(self, url: str) -> AnalyzeResponse:
        await self.guard.validate(url)
        resolved = await self.resolver.resolve(url)
        self._check_limits(resolved)
        return resolved.info

    def _check_limits(self, resolved: ResolvedMedia) -> None:
        if resolved.info.duration > self.settings.max_duration_seconds:
            raise LimitExceededError("動画の長さが上限を超えています。")
        if (
            resolved.info.estimated_size is not None
            and resolved.info.estimated_size > self.settings.max_file_bytes
        ):
            raise LimitExceededError("ファイル容量が上限を超えています。")

    async def process(
        self,
        request: DownloadRequest,
        job_id: str,
        progress: ProgressCallback,
    ) -> Tuple[Path, str, str, Optional[Path]]:
        job_dir = self.settings.temp_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=False)
        source_path: Path | None = None
        output_path: Path | None = None

        progress(JobStatus.analyzing, 5)
        await self.guard.validate(request.url)
        resolved = await self.resolver.resolve(request.url)
        self._check_limits(resolved)
        logger.info(
            "job=%s source=%s media=%s",
            job_id,
            resolved.adapter_name,
            redact_url(request.url),
        )

        thumbnail_path: Optional[Path] = None
        if resolved.info.thumbnail:
            try:
                candidate = job_dir / f"thumbnail.{guess_image_extension(resolved.info.thumbnail)}"
                await self.downloader.download(resolved.info.thumbnail, candidate, lambda _fraction: None)
                thumbnail_path = candidate
            except Exception:
                logger.warning("job=%s thumbnail_fetch_failed", job_id)

        try:
            progress(JobStatus.downloading, 10)
            logger.info("job=%s download_start source=%s", job_id, resolved.adapter_name)

            def download_progress(fraction: float) -> None:
                progress(JobStatus.downloading, 10 + int(max(0.0, min(1.0, fraction)) * 60))

            if resolved.adapter_name == self.ytdlp.name:
                source_path = await self.ytdlp.download(
                    request.url, job_dir, download_progress
                )
            else:
                if not resolved.download_url:
                    raise DownloadError()
                source_path = await self.downloader.download(
                    resolved.download_url,
                    job_dir / f"source.{resolved.extension}",
                    download_progress,
                )
            logger.info("job=%s download_end bytes=%s", job_id, source_path.stat().st_size)

            progress(JobStatus.processing, 75)
            logger.info("job=%s ffmpeg_start format=%s", job_id, request.format.value)
            output_path = job_dir / f"output{self.ffmpeg.output_extension(request.format)}"
            output_path = await self.ffmpeg.convert(
                source_path, output_path, request.format, request.quality
            )
            progress(JobStatus.processing, 95)
            logger.info("job=%s ffmpeg_end bytes=%s", job_id, output_path.stat().st_size)

            output_name = safe_filename(resolved.info.title) + output_path.suffix
            return output_path, output_name, resolved.info.title, thumbnail_path
        finally:
            if source_path is not None and source_path != output_path:
                source_path.unlink(missing_ok=True)
