import socket

import pytest

from media_backend.errors import InvalidUrlError, UnsafeUrlError
from media_backend.security import SSRFGuard, redact_url


def resolver_for(*addresses):
    def resolve(host, port, type=socket.SOCK_STREAM):
        return [(socket.AF_INET6 if ":" in address else socket.AF_INET, type, 6, "", (address, port)) for address in addresses]

    return resolve


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file.mp3",
        "https://user:secret@example.com/file.mp3",
        "not-a-url",
    ],
)
def test_rejects_invalid_urls(url):
    with pytest.raises(InvalidUrlError):
        SSRFGuard(resolver_for("93.184.216.34")).validate_sync(url)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "172.16.1.1",
        "192.168.1.1",
        "169.254.1.1",
        "::1",
        "fd00::1",
        "::ffff:127.0.0.1",
    ],
)
def test_rejects_non_public_dns_results(address):
    guard = SSRFGuard(resolver_for(address))
    with pytest.raises(UnsafeUrlError):
        guard.validate_sync("https://example.test/audio.mp3")


def test_rejects_host_if_any_dns_answer_is_private():
    guard = SSRFGuard(resolver_for("93.184.216.34", "10.0.0.5"))
    with pytest.raises(UnsafeUrlError):
        guard.validate_sync("https://example.test/audio.mp3")


def test_accepts_public_address_and_redacts_all_sensitive_url_parts():
    guard = SSRFGuard(resolver_for("93.184.216.34"))
    url = "https://media.example.test/private/token/audio.mp3?signature=secret#fragment"
    assert guard.validate_sync(url) == url
    assert redact_url(url) == "https://media.example.test"

