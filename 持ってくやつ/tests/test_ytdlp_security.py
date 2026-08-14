import pytest

from media_backend.adapters.ytdlp import YtDlpAdapter
from media_backend.config import Settings
from media_backend.errors import UnsafeUrlError


class BlockingGuard:
    def __init__(self):
        self.urls = []

    def validate_sync(self, url):
        self.urls.append(url)
        raise UnsafeUrlError()


def test_ytdlp_client_validates_every_request_before_transport():
    guard = BlockingGuard()
    client_class = YtDlpAdapter(Settings(), guard)._client_class()
    with client_class({"quiet": True}) as client:
        with pytest.raises(UnsafeUrlError):
            client.urlopen("http://127.0.0.1/secret")
    assert guard.urls == ["http://127.0.0.1/secret"]


def test_ytdlp_options_disable_ambient_proxy_settings():
    adapter = YtDlpAdapter(Settings(), BlockingGuard())
    assert adapter._options()["proxy"] == ""
