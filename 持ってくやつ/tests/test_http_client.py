from email.message import Message

import pytest

from media_backend.errors import UnsafeUrlError
from media_backend.http_client import SafeHTTPClient, _SafeRedirectHandler


class RecordingGuard:
    def __init__(self, blocked=None):
        self.urls = []
        self.blocked = blocked

    def validate_sync(self, url):
        self.urls.append(url)
        if url == self.blocked:
            raise UnsafeUrlError()
        return url


def test_redirect_handler_revalidates_destination_before_following():
    blocked = "http://127.0.0.1/secret"
    guard = RecordingGuard(blocked=blocked)
    handler = _SafeRedirectHandler(guard)
    headers = Message()
    with pytest.raises(UnsafeUrlError):
        handler.redirect_request(None, None, 302, "Found", headers, blocked)
    assert guard.urls == [blocked]


def test_content_length_parser_is_defensive():
    client = SafeHTTPClient(RecordingGuard(), timeout_seconds=1, max_file_bytes=10)
    assert client._length("123") == 123
    assert client._length("invalid") is None
    assert client._length(None) is None

