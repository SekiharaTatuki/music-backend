from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Dict, List, Set

from .errors import LimitExceededError, ProcessingError
from .models import AudioFormat, AudioQuality


BITRATES: Dict[AudioFormat, Dict[AudioQuality, str]] = {
    AudioFormat.mp3: {
        AudioQuality.low: "96k",
        AudioQuality.normal: "192k",
        AudioQuality.high: "320k",
    },
    AudioFormat.aac: {
        AudioQuality.low: "96k",
        AudioQuality.normal: "160k",
        AudioQuality.high: "256k",
    },
    AudioFormat.opus: {
        AudioQuality.low: "64k",
        AudioQuality.normal: "128k",
        AudioQuality.high: "192k",
    },
}

PASSTHROUGH_EXTENSIONS: Dict[AudioFormat, Set[str]] = {
    AudioFormat.mp3: {".mp3"},
    AudioFormat.aac: {".m4a"},
    AudioFormat.opus: {".opus"},
    AudioFormat.wav: {".wav"},
}

OUTPUT_EXTENSIONS: Dict[AudioFormat, str] = {
    AudioFormat.mp3: ".mp3",
    AudioFormat.aac: ".m4a",
    AudioFormat.opus: ".opus",
    AudioFormat.wav: ".wav",
}


class FFmpegService:
    def __init__(self, max_file_bytes: int, timeout_seconds: int) -> None:
        self.max_file_bytes = max_file_bytes
        self.timeout_seconds = timeout_seconds

    @staticmethod
    def output_extension(target: AudioFormat) -> str:
        return OUTPUT_EXTENSIONS[target]

    @staticmethod
    def can_passthrough(source: Path, target: AudioFormat) -> bool:
        return source.suffix.lower() in PASSTHROUGH_EXTENSIONS[target]

    def build_command(
        self,
        source: Path,
        destination: Path,
        target: AudioFormat,
        quality: AudioQuality,
    ) -> List[str]:
        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-vn",
            "-fs",
            str(self.max_file_bytes + 1),
        ]
        if target == AudioFormat.mp3:
            command += ["-c:a", "libmp3lame", "-b:a", BITRATES[target][quality]]
        elif target == AudioFormat.aac:
            if source.suffix.lower() == ".aac":
                command += ["-c:a", "copy", "-movflags", "+faststart"]
            else:
                command += ["-c:a", "aac", "-b:a", BITRATES[target][quality], "-movflags", "+faststart"]
        elif target == AudioFormat.opus:
            command += ["-c:a", "libopus", "-b:a", BITRATES[target][quality]]
        elif target == AudioFormat.wav:
            command += ["-c:a", "pcm_s16le"]
        command.append(str(destination))
        return command

    async def convert(
        self,
        source: Path,
        destination: Path,
        target: AudioFormat,
        quality: AudioQuality,
    ) -> Path:
        if self.can_passthrough(source, target):
            await asyncio.to_thread(shutil.copy2, source, destination)
        else:
            command = self.build_command(source, destination, target, quality)
            try:
                process = await asyncio.create_subprocess_exec(
                    *command,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                )
                _, stderr = await asyncio.wait_for(
                    process.communicate(), timeout=self.timeout_seconds
                )
            except FileNotFoundError as exc:
                raise ProcessingError("FFmpegが利用できません。") from exc
            except asyncio.TimeoutError as exc:
                if "process" in locals() and process.returncode is None:
                    process.kill()
                    await process.wait()
                raise ProcessingError("音声変換がタイムアウトしました。") from exc
            if process.returncode != 0:
                detail = stderr.decode("utf-8", errors="replace")[-2000:]
                raise ProcessingError() from RuntimeError(detail)

        if not destination.is_file() or destination.stat().st_size == 0:
            raise ProcessingError()
        if destination.stat().st_size > self.max_file_bytes:
            destination.unlink(missing_ok=True)
            raise LimitExceededError("変換後のファイル容量が上限を超えています。")
        return destination
