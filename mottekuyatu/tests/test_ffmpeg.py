from pathlib import Path

import pytest

from media_backend.ffmpeg import FFmpegService
from media_backend.models import AudioFormat, AudioQuality


def test_mp3_command_generation_uses_central_quality_preset(tmp_path):
    service = FFmpegService(max_file_bytes=999999, timeout_seconds=10)
    command = service.build_command(
        tmp_path / "video.mp4",
        tmp_path / "audio.mp3",
        AudioFormat.mp3,
        AudioQuality.high,
    )
    assert command[0] == "ffmpeg"
    assert ["-c:a", "libmp3lame"] == command[command.index("-c:a") : command.index("-c:a") + 2]
    assert command[command.index("-b:a") + 1] == "320k"
    assert command[command.index("-fs") + 1] == "1000000"
    assert "-vn" in command


@pytest.mark.parametrize(
    ("target", "codec"),
    [
        (AudioFormat.aac, "aac"),
        (AudioFormat.opus, "libopus"),
        (AudioFormat.wav, "pcm_s16le"),
    ],
)
def test_command_generation_for_all_output_formats(tmp_path, target, codec):
    command = FFmpegService(10_000, 10).build_command(
        tmp_path / "input.webm", tmp_path / f"output.{target.value}", target, AudioQuality.normal
    )
    assert command[command.index("-c:a") + 1] == codec


def test_raw_aac_is_remuxed_without_quality_loss(tmp_path):
    command = FFmpegService(10_000, 10).build_command(
        tmp_path / "input.aac", tmp_path / "output.m4a", AudioFormat.aac, AudioQuality.high
    )
    assert command[command.index("-c:a") + 1] == "copy"


@pytest.mark.asyncio
async def test_same_audio_format_is_copied_without_ffmpeg(tmp_path):
    source = tmp_path / "source.mp3"
    output = tmp_path / "output.mp3"
    source.write_bytes(b"fake mp3 data")
    result = await FFmpegService(1000, 1).convert(source, output, AudioFormat.mp3, AudioQuality.high)
    assert result == output
    assert output.read_bytes() == source.read_bytes()
