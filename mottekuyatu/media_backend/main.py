from __future__ import annotations

import logging
import mimetypes
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .adapters import DirectFileAdapter, GenericHTTPAdapter, YtDlpAdapter
from .config import Settings
from .download import DownloadService
from .errors import PublicError
from .ffmpeg import FFmpegService
from .http_client import SafeHTTPClient
from .jobs import JobManager
from .models import (
    AnalyzeRequest,
    AnalyzeResponse,
    DownloadRequest,
    DownloadResponse,
    JobResponse,
)
from .resolver import MediaResolver
from .security import SSRFGuard
from .service import MediaService

logger = logging.getLogger(__name__)


def build_service(settings: Settings) -> MediaService:
    guard = SSRFGuard()
    http = SafeHTTPClient(
        guard=guard,
        timeout_seconds=settings.http_timeout_seconds,
        max_file_bytes=settings.max_file_bytes,
    )
    direct = DirectFileAdapter(http)
    generic = GenericHTTPAdapter(http)
    ytdlp = YtDlpAdapter(settings, guard)
    resolver = MediaResolver([direct, generic, ytdlp])
    return MediaService(
        settings=settings,
        resolver=resolver,
        downloader=DownloadService(http),
        ffmpeg=FFmpegService(settings.max_file_bytes, settings.timeout_seconds),
        ytdlp=ytdlp,
        guard=guard,
    )


def create_app(
    settings: Optional[Settings] = None,
    service: Optional[MediaService] = None,
) -> FastAPI:
    active_settings = settings or Settings.from_env()
    active_service = service or build_service(active_settings)
    jobs = JobManager(active_settings, active_service)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        active_settings.temp_dir.mkdir(parents=True, exist_ok=True)
        await jobs.start()
        try:
            yield
        finally:
            await jobs.close()

    application = FastAPI(
        title="Auto Music Media Backend",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.job_manager = jobs
    application.state.media_service = active_service
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(active_settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @application.exception_handler(PublicError)
    async def public_error_handler(_: Request, exc: PublicError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        logger.info("request_validation_error count=%s", len(exc.errors()))
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "INVALID_REQUEST",
                    "message": "入力内容を確認してください。",
                }
            },
        )

    @application.exception_handler(Exception)
    async def unexpected_error_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_api_error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "内部エラーが発生しました。",
                }
            },
        )

    @application.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.post("/api/media/analyze", response_model=AnalyzeResponse)
    async def analyze(payload: AnalyzeRequest) -> AnalyzeResponse:
        return await active_service.analyze(payload.url)

    @application.post("/api/download", response_model=DownloadResponse, status_code=202)
    async def download(payload: DownloadRequest) -> DownloadResponse:
        return DownloadResponse(job_id=jobs.create(payload))

    @application.get("/api/jobs/{job_id}", response_model=JobResponse)
    async def job(job_id: str) -> JobResponse:
        return jobs.get(job_id)

    @application.get("/api/jobs/{job_id}/file", response_class=FileResponse)
    async def job_file(job_id: str) -> FileResponse:
        path, filename = jobs.get_file(job_id)
        media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(path, filename=filename, media_type=media_type)

    @application.get("/api/jobs/{job_id}/thumbnail", response_class=FileResponse)
    async def job_thumbnail(job_id: str) -> FileResponse:
        path, filename = jobs.get_thumbnail(job_id)
        media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(path, filename=filename, media_type=media_type)

    return application


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
app = create_app()
