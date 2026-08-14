from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return value


@dataclass(frozen=True)
class Settings:
    max_file_bytes: int = 500 * 1024 * 1024
    max_duration_seconds: int = 4 * 60 * 60
    max_concurrent_jobs: int = 2
    timeout_seconds: int = 15 * 60
    http_timeout_seconds: int = 30
    temp_dir: Path = Path("./tmp")
    job_retention_seconds: int = 60 * 60
    cleanup_interval_seconds: int = 5 * 60
    cors_origins: Tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://jibun-music-player.pages.dev",
    )

    @classmethod
    def from_env(cls) -> "Settings":
        origins = tuple(
            item.strip()
            for item in os.getenv(
                "MEDIA_CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173,https://jibun-music-player.pages.dev",
            ).split(",")
            if item.strip()
        )
        return cls(
            max_file_bytes=_positive_int("MEDIA_MAX_FILE_BYTES", 500 * 1024 * 1024),
            max_duration_seconds=_positive_int("MEDIA_MAX_DURATION_SECONDS", 4 * 60 * 60),
            max_concurrent_jobs=_positive_int("MEDIA_MAX_CONCURRENT_JOBS", 2),
            timeout_seconds=_positive_int("MEDIA_TIMEOUT_SECONDS", 15 * 60),
            http_timeout_seconds=_positive_int("MEDIA_HTTP_TIMEOUT_SECONDS", 30),
            temp_dir=Path(os.getenv("MEDIA_TEMP_DIR", "./tmp")).expanduser(),
            job_retention_seconds=_positive_int("MEDIA_JOB_RETENTION_SECONDS", 60 * 60),
            cleanup_interval_seconds=_positive_int("MEDIA_CLEANUP_INTERVAL_SECONDS", 5 * 60),
            cors_origins=origins,
        )

