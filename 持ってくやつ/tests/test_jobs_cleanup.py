import asyncio
import os
import time
from pathlib import Path

import pytest

from media_backend.config import Settings
from media_backend.errors import MediaNotSupportedError
from media_backend.jobs import JobManager, cleanup_stale_temp_dirs
from media_backend.models import DownloadRequest, JobStatus


class SuccessfulService:
    def __init__(self, root):
        self.root = root

    async def process(self, request, job_id, progress):
        job_dir = self.root / job_id
        job_dir.mkdir(parents=True)
        progress(JobStatus.analyzing, 5)
        await asyncio.sleep(0)
        progress(JobStatus.downloading, 50)
        output = job_dir / "output.mp3"
        output.write_bytes(b"audio")
        progress(JobStatus.processing, 95)
        return output, "song.mp3", "song", None


class FailingService:
    async def process(self, request, job_id, progress):
        progress(JobStatus.analyzing, 5)
        raise MediaNotSupportedError()


def settings(tmp_path):
    return Settings(
        temp_dir=tmp_path,
        max_concurrent_jobs=1,
        timeout_seconds=2,
        cleanup_interval_seconds=3600,
        job_retention_seconds=3600,
    )


async def wait_finished(manager, job_id):
    for _ in range(100):
        result = manager.get(job_id)
        if result.status in {JobStatus.completed, JobStatus.failed}:
            return result
        await asyncio.sleep(0.01)
    raise AssertionError("job did not finish")


@pytest.mark.asyncio
async def test_job_lifecycle_and_output(tmp_path):
    manager = JobManager(settings(tmp_path), SuccessfulService(tmp_path))
    job_id = manager.create(DownloadRequest(url="https://example.test/song.mp3"))
    assert manager.get(job_id).status == JobStatus.queued
    result = await wait_finished(manager, job_id)
    assert result.status == JobStatus.completed
    assert result.progress == 100
    assert result.output_url == f"/api/jobs/{job_id}/file"
    path, filename = manager.get_file(job_id)
    assert path.read_bytes() == b"audio"
    assert filename == "song.mp3"
    await manager.close()


@pytest.mark.asyncio
async def test_job_failure_has_public_error_and_removes_temp_dir(tmp_path):
    manager = JobManager(settings(tmp_path), FailingService())
    job_id = manager.create(DownloadRequest(url="https://example.test/page"))
    result = await wait_finished(manager, job_id)
    assert result.status == JobStatus.failed
    assert result.error.code == "MEDIA_NOT_SUPPORTED"
    assert "yt-dlp" not in result.error.message
    assert not (tmp_path / job_id).exists()
    await manager.close()


def test_cleanup_removes_only_stale_job_directories(tmp_path):
    old_dir = tmp_path / "old"
    fresh_dir = tmp_path / "fresh"
    old_dir.mkdir()
    fresh_dir.mkdir()
    old_time = time.time() - 1000
    os.utime(old_dir, (old_time, old_time))
    assert cleanup_stale_temp_dirs(tmp_path, older_than_seconds=100) == 1
    assert not old_dir.exists()
    assert fresh_dir.exists()


def test_cleanup_never_removes_active_job_directory(tmp_path):
    active_dir = tmp_path / "active-job"
    active_dir.mkdir()
    old_time = time.time() - 1000
    os.utime(active_dir, (old_time, old_time))
    assert cleanup_stale_temp_dirs(tmp_path, 100, {"active-job"}) == 0
    assert active_dir.exists()

