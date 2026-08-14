from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from ..models import AnalyzeResponse


@dataclass(frozen=True)
class ResolvedMedia:
    info: AnalyzeResponse
    adapter_name: str
    original_url: str
    download_url: Optional[str] = None
    extension: str = "bin"


class MediaAdapter(ABC):
    name: str

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def analyze(self, url: str) -> ResolvedMedia:
        raise NotImplementedError

