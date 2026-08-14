from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlsplit

from ..config import Settings
from ..errors import DownloadError, LimitExceededError, MediaNotSupportedError
from ..models import AnalyzeResponse, MediaFormat
from ..security import SSRFGuard
from .base import MediaAdapter, ResolvedMedia


class YtDlpAdapter(MediaAdapter):
    name = "yt_dlp"

    def __init__(self, settings: Settings, guard: SSRFGuard) -> None:
        self.settings = settings
        self.guard = guard

    def can_handle(self, url: str) -> bool:
        return urlsplit(url).scheme.lower() in {"http", "https"}

    def _options(self) -> Dict[str, Any]:
        return {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "skip_download": True,
            # Do not inherit ambient proxies; all network destinations must be
            # validated by this service's own SSRF policy.
            "proxy": "",
            "socket_timeout": self.settings.http_timeout_seconds,
            "max_filesize": self.settings.max_file_bytes,
            # YouTubeのWebクライアント向けシグネチャ抽出が失敗する時期があるため、
            # 公開動画への通常アクセスに使えるAndroidクライアントを併用する。
            "extractor_args": {"youtube": {"player_client": ["android", "web"]}},
        }

    @staticmethod
    def _import_ytdlp():  # type: ignore[no-untyped-def]
        try:
            import yt_dlp
        except ImportError as exc:
            raise MediaNotSupportedError() from exc
        return yt_dlp

    def _client_class(self):  # type: ignore[no-untyped-def]
        """Builds a yt-dlp client whose every request and redirect is SSRF-checked."""

        yt_dlp = self._import_ytdlp()
        guard = self.guard
        from yt_dlp.networking._urllib import (
            DataHandler,
            HTTPDefaultErrorHandler,
            HTTPErrorProcessor,
            HTTPHandler,
            HTTPCookieProcessor,
            ProxyHandler,
            RedirectHandler,
            UnknownHandler,
            UrllibRH,
        )

        class SafeRedirectHandler(RedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
                guard.validate_sync(newurl)
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        class SafeUrllibRH(UrllibRH):
            _SUPPORTED_URL_SCHEMES = ("http", "https")

            def _create_instance(self, proxies, cookiejar, legacy_ssl_support=None):  # type: ignore[no-untyped-def]
                import urllib.request

                opener = urllib.request.OpenerDirector()
                handlers = [
                    ProxyHandler(proxies),
                    HTTPHandler(
                        debuglevel=int(bool(self.verbose)),
                        context=self._make_sslcontext(legacy_ssl_support=legacy_ssl_support),
                        source_address=self.source_address,
                    ),
                    HTTPCookieProcessor(cookiejar),
                    DataHandler(),
                    UnknownHandler(),
                    HTTPDefaultErrorHandler(),
                    HTTPErrorProcessor(),
                    SafeRedirectHandler(),
                ]
                for handler in handlers:
                    opener.add_handler(handler)
                opener.addheaders = []
                return opener

        class SafeYoutubeDL(yt_dlp.YoutubeDL):
            def urlopen(self, request):  # type: ignore[no-untyped-def]
                request_url = request if isinstance(request, str) else request.url
                guard.validate_sync(request_url)
                return super().urlopen(request)

            def build_request_director(self, handlers, preferences=None):  # type: ignore[no-untyped-def]
                # Deliberately use one audited transport even if optional handlers
                # happen to be installed in the runtime environment.
                return super().build_request_director([SafeUrllibRH], preferences)

        return SafeYoutubeDL

    def _extract_sync(self, url: str) -> Dict[str, Any]:
        client_class = self._client_class()
        try:
            with client_class(self._options()) as client:
                result = client.extract_info(url, download=False)
        except Exception as exc:
            raise MediaNotSupportedError() from exc
        if not isinstance(result, dict):
            raise MediaNotSupportedError()
        if result.get("_type") == "playlist":
            entries = result.get("entries") or []
            result = next((entry for entry in entries if isinstance(entry, dict)), None)
            if result is None:
                raise MediaNotSupportedError()
        return result

    @staticmethod
    def _size(info: Dict[str, Any]) -> Optional[int]:
        direct = info.get("filesize") or info.get("filesize_approx")
        if isinstance(direct, (int, float)):
            return int(direct)
        sizes = [
            item.get("filesize") or item.get("filesize_approx")
            for item in info.get("formats") or []
            if isinstance(item, dict)
        ]
        valid = [int(value) for value in sizes if isinstance(value, (int, float))]
        return max(valid) if valid else None

    @staticmethod
    def _formats(info: Dict[str, Any]) -> List[MediaFormat]:
        output: List[MediaFormat] = []
        for item in info.get("formats") or []:
            if not isinstance(item, dict):
                continue
            output.append(
                MediaFormat(
                    format_id=str(item.get("format_id") or ""),
                    ext=str(item.get("ext") or ""),
                    mime_type=item.get("mime_type"),
                    filesize=item.get("filesize") or item.get("filesize_approx"),
                    acodec=item.get("acodec"),
                    vcodec=item.get("vcodec"),
                    bitrate=item.get("abr") or item.get("tbr"),
                )
            )
        return output

    async def analyze(self, url: str) -> ResolvedMedia:
        await self.guard.validate(url)
        info = await asyncio.to_thread(self._extract_sync, url)
        duration = float(info.get("duration") or 0)
        if duration > self.settings.max_duration_seconds:
            raise LimitExceededError("動画の長さが上限を超えています。")
        size = self._size(info)
        if size is not None and size > self.settings.max_file_bytes:
            raise LimitExceededError("ファイル容量が上限を超えています。")
        response = AnalyzeResponse(
            title=str(info.get("title") or ""),
            artist=str(info.get("artist") or info.get("uploader") or ""),
            thumbnail=str(info.get("thumbnail") or ""),
            duration=duration,
            source=str(info.get("extractor_key") or info.get("extractor") or self.name),
            formats=self._formats(info),
            estimated_size=size,
        )
        return ResolvedMedia(
            info=response,
            adapter_name=self.name,
            original_url=url,
            extension=str(info.get("ext") or "bin"),
        )

    def _download_sync(
        self,
        url: str,
        job_dir: Path,
        progress: Callable[[float], None],
    ) -> Path:
        client_class = self._client_class()

        def progress_hook(data: Dict[str, Any]) -> None:
            if data.get("status") != "downloading":
                return
            total = data.get("total_bytes") or data.get("total_bytes_estimate")
            downloaded = data.get("downloaded_bytes") or 0
            if total:
                progress(min(1.0, float(downloaded) / float(total)))

        options = self._options()
        options.update(
            {
                "skip_download": False,
                "format": "bestaudio/best",
                "outtmpl": str(job_dir / "source.%(ext)s"),
                "progress_hooks": [progress_hook],
            }
        )
        try:
            with client_class(options) as client:
                info = client.extract_info(url, download=True)
                prepared = Path(client.prepare_filename(info))
        except Exception as exc:
            raise DownloadError() from exc
        candidates = [prepared] + sorted(job_dir.glob("source.*"))
        result = next((path for path in candidates if path.is_file() and path.suffix != ".part"), None)
        if result is None:
            raise DownloadError()
        if result.stat().st_size > self.settings.max_file_bytes:
            result.unlink(missing_ok=True)
            raise LimitExceededError("ファイル容量が上限を超えています。")
        progress(1.0)
        return result

    async def download(
        self,
        url: str,
        job_dir: Path,
        progress: Callable[[float], None],
    ) -> Path:
        await self.guard.validate(url)
        return await asyncio.to_thread(self._download_sync, url, job_dir, progress)
