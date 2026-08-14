from __future__ import annotations

import asyncio
import logging
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional, Tuple

from .config import Settings
from .errors import (
    JobNotFoundError,
    OutputNotReadyError,
    ProcessingError,
    PublicError,
)
from .models import DownloadRequest, ErrorBody, JobRecord, JobResponse, JobStatus
from .service import MediaService

logger = logging.getLogger(__name__)


def cleanup_stale_temp_dirs(
    root: Path,
    older_than_seconds: int,
    excluded_names: Optional[set[str]] = None,
) -> int:
    root.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - older_than_seconds
    removed = 0
    excluded = excluded_names or set()
    for child in root.iterdir():
        try:
            if child.name not in excluded and child.is_dir() and child.stat().st_mtime < cutoff:
                shutil.rmtree(child)
                removed += 1
        except FileNotFoundError:
            continue
    return removed


class JobManager:
    def __init__(self, settings: Settings, service: MediaService) -> None:
        self.settings = settings
        self.service = service
        self.jobs: Dict[str, JobRecord] = {}
        self._tasks: Dict[str, asyncio.Task[None]] = {}
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_jobs)
        self._cleanup_task: Optional[asyncio.Task[None]] = None

    async def start(self) -> None:
        removed = await asyncio.to_thread(
            cleanup_stale_temp_dirs,
            self.settings.temp_dir,
            self.settings.job_retention_seconds,
        )
        if removed:
            logger.info("cleanup removed=%s", removed)
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())

    async def close(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._cleanup_task:
            self._cleanup_task.cancel()
            await asyncio.gather(self._cleanup_task, return_exceptions=True)

    async def _cleanup_loop(self) -> None:
        while True:
            await asyncio.sleep(self.settings.cleanup_interval_seconds)
            await asyncio.to_thread(
                cleanup_stale_temp_dirs,
                self.settings.temp_dir,
                self.settings.job_retention_seconds,
                set(self._tasks),
            )
            now = datetime.now(timezone.utc)
            expired = [
                job_id
                for job_id, job in self.jobs.items()
                if job.status in {JobStatus.completed, JobStatus.failed}
                and (now - job.updated_at).total_seconds() > self.settings.job_retention_seconds
            ]
            for job_id in expired:
                self.jobs.pop(job_id, None)

    def create(self, request: DownloadRequest) -> str:
        job_id = str(uuid.uuid4())
        self.jobs[job_id] = JobRecord(job_id)
        self._tasks[job_id] = asyncio.create_task(self._run(job_id, request))
        return job_id

    async def _run(self, job_id: str, request: DownloadRequest) -> None:
        record = self.jobs[job_id]
        started = time.monotonic()

        def progress(status: JobStatus, value: int) -> None:
            record.update(status, value)

        try:
            async with self._semaphore:
                output, output_name, title, thumbnail_path = await asyncio.wait_for(
                    self.service.process(request, job_id, progress),
                    timeout=self.settings.timeout_seconds,
                )
                record.output_path = output
                record.output_name = output_name
                record.title = title
                record.thumbnail_path = thumbnail_path
                record.update(JobStatus.completed, 100)
        except asyncio.CancelledError:
            shutil.rmtree(self.settings.temp_dir / job_id, ignore_errors=True)
            raise
        except asyncio.TimeoutError:
            self._fail(record, PublicError("TIMEOUT", "処理がタイムアウトしました。", 504))
            shutil.rmtree(self.settings.temp_dir / job_id, ignore_errors=True)
        except PublicError as exc:
            self._fail(record, exc)
            shutil.rmtree(self.settings.temp_dir / job_id, ignore_errors=True)
        except Exception:
            logger.exception("job=%s error", job_id)
            self._fail(record, ProcessingError("メディア処理中にエラーが発生しました。"))
            shutil.rmtree(self.settings.temp_dir / job_id, ignore_errors=True)
        finally:
            logger.info("job=%s elapsed=%.3fs status=%s", job_id, time.monotonic() - started, record.status.value)
            self._tasks.pop(job_id, None)

    @staticmethod
    def _fail(record: JobRecord, error: PublicError) -> None:
        record.error = ErrorBody(code=error.code, message=error.message)
        record.update(JobStatus.failed, record.progress)

    def get(self, job_id: str) -> JobResponse:
        record = self.jobs.get(job_id)
        if record is None:
            raise JobNotFoundError()
        return record.to_response()

    def get_file(self, job_id: str) -> Tuple[Path, str]:
        record = self.jobs.get(job_id)
        if record is None:
            raise JobNotFoundError()
        if (
            record.status != JobStatus.completed
            or record.output_path is None
            or not record.output_path.is_file()
        ):
            raise OutputNotReadyError()
        return record.output_path, record.output_name or record.output_path.name

    def get_thumbnail(self, job_id: str) -> Tuple[Path, str]:
        record = self.jobs.get(job_id)
        if record is None:
            raise JobNotFoundError()
        if record.thumbnail_path is None or not record.thumbnail_path.is_file():
            raise OutputNotReadyError()
        return record.thumbnail_path, record.thumbnail_path.name
