from __future__ import annotations

from typing import Iterable, List

from .adapters.base import MediaAdapter, ResolvedMedia
from .errors import MediaNotSupportedError


class MediaResolver:
    def __init__(self, adapters: Iterable[MediaAdapter]) -> None:
        self.adapters: List[MediaAdapter] = list(adapters)

    async def resolve(self, url: str) -> ResolvedMedia:
        for adapter in self.adapters:
            if not adapter.can_handle(url):
                continue
            try:
                return await adapter.analyze(url)
            except MediaNotSupportedError:
                continue
        raise MediaNotSupportedError()
