import pytest

from media_backend.config import Settings
from media_backend.errors import InvalidUrlError
from media_backend.service import MediaService


class RejectingGuard:
    async def validate(self, url):
        raise InvalidUrlError("http:// または https:// のURLを指定してください。")


class ResolverThatMustNotRun:
    async def resolve(self, url):
        raise AssertionError("resolver must not run for invalid URLs")


@pytest.mark.asyncio
async def test_media_service_validates_url_before_resolution():
    service = MediaService(
        settings=Settings(),
        resolver=ResolverThatMustNotRun(),
        downloader=None,
        ffmpeg=None,
        ytdlp=None,
        guard=RejectingGuard(),
    )
    with pytest.raises(InvalidUrlError):
        await service.analyze("file:///etc/passwd")
