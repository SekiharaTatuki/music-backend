from dataclasses import dataclass

import pytest

from media_backend.adapters.base import MediaAdapter, ResolvedMedia
from media_backend.adapters.direct import DirectFileAdapter
from media_backend.errors import MediaNotSupportedError
from media_backend.http_client import HTTPProbe
from media_backend.models import AnalyzeResponse
from media_backend.resolver import MediaResolver


class FakeHTTP:
    def __init__(self, probe):
        self.result = probe
        self.urls = []

    async def probe(self, url):
        self.urls.append(url)
        return self.result


@pytest.mark.asyncio
async def test_direct_file_adapter_uses_content_type_and_size():
    http = FakeHTTP(HTTPProbe("https://cdn.example/song.mp3", "audio/mpeg", 4321))
    adapter = DirectFileAdapter(http)
    result = await adapter.analyze("https://cdn.example/song.mp3?token=secret")
    assert result.adapter_name == "direct_file"
    assert result.extension == "mp3"
    assert result.info.title == "song"
    assert result.info.estimated_size == 4321
    assert result.info.formats[0].mime_type == "audio/mpeg"


@pytest.mark.asyncio
async def test_direct_file_adapter_rejects_non_media_content_type():
    adapter = DirectFileAdapter(FakeHTTP(HTTPProbe("https://example/file.mp3", "text/html", 5)))
    with pytest.raises(MediaNotSupportedError):
        await adapter.analyze("https://example/file.mp3")


class StubAdapter(MediaAdapter):
    def __init__(self, name, handles=True, error=False):
        self.name = name
        self.handles = handles
        self.error = error
        self.calls = 0

    def can_handle(self, url):
        return self.handles

    async def analyze(self, url):
        self.calls += 1
        if self.error:
            raise MediaNotSupportedError()
        return ResolvedMedia(AnalyzeResponse(title=self.name), self.name, url)


@pytest.mark.asyncio
async def test_media_resolver_falls_back_in_order():
    skipped = StubAdapter("skipped", handles=False)
    failed = StubAdapter("failed", error=True)
    success = StubAdapter("success")
    result = await MediaResolver([skipped, failed, success]).resolve("https://example.test")
    assert result.adapter_name == "success"
    assert skipped.calls == 0
    assert failed.calls == 1
    assert success.calls == 1


@pytest.mark.asyncio
async def test_media_resolver_reports_unsupported_when_all_fail():
    with pytest.raises(MediaNotSupportedError):
        await MediaResolver([StubAdapter("failed", error=True)]).resolve("https://example.test")

