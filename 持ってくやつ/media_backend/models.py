from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, Field


class AudioFormat(str, Enum):
    mp3 = "mp3"
    aac = "aac"
    opus = "opus"
    wav = "wav"


class AudioQuality(str, Enum):
    low = "low"
    normal = "normal"
    high = "high"


class JobStatus(str, Enum):
    queued = "queued"
    analyzing = "analyzing"
    downloading = "downloading"
    processing = "processing"
    completed = "completed"
    failed = "failed"


class AnalyzeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=8192)


class DownloadRequest(AnalyzeRequest):
    format: AudioFormat = AudioFormat.mp3
    quality: AudioQuality = AudioQuality.high


class MediaFormat(BaseModel):
    format_id: str = ""
    ext: str = ""
    mime_type: Optional[str] = None
    filesize: Optional[int] = None
    acodec: Optional[str] = None
    vcodec: Optional[str] = None
    bitrate: Optional[float] = None


class AnalyzeResponse(BaseModel):
    title: str = ""
    artist: str = ""
    thumbnail: str = ""
    duration: float = 0
    source: str = ""
    formats: List[MediaFormat] = Field(default_factory=list)
    estimated_size: Optional[int] = None


class DownloadResponse(BaseModel):
    job_id: str


class ErrorBody(BaseModel):
    code: str
    message: str


class JobResponse(BaseModel):
    job_id: str
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    created_at: datetime
    updated_at: datetime
    title: Optional[str] = None
    output_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    error: Optional[ErrorBody] = None


class JobRecord:
    def __init__(self, job_id: str) -> None:
        now = datetime.now(timezone.utc)
        self.job_id = job_id
        self.status = JobStatus.queued
        self.progress = 0
        self.created_at = now
        self.updated_at = now
        self.title: Optional[str] = None
        self.output_path: Optional[Path] = None
        self.output_name: Optional[str] = None
        self.thumbnail_path: Optional[Path] = None
        self.error: Optional[ErrorBody] = None

    def update(self, status: JobStatus, progress: int) -> None:
        self.status = status
        self.progress = max(0, min(100, progress))
        self.updated_at = datetime.now(timezone.utc)

    def to_response(self) -> JobResponse:
        output_url = None
        if self.status == JobStatus.completed and self.output_path is not None:
            output_url = f"/api/jobs/{self.job_id}/file"
        thumbnail_url = f"/api/jobs/{self.job_id}/thumbnail" if self.thumbnail_path is not None else None
        return JobResponse(
            job_id=self.job_id,
            status=self.status,
            progress=self.progress,
            created_at=self.created_at,
            updated_at=self.updated_at,
            title=self.title,
            output_url=output_url,
            thumbnail_url=thumbnail_url,
            error=self.error,
        )
