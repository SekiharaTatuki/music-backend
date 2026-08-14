from __future__ import annotations


class PublicError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class InvalidUrlError(PublicError):
    def __init__(self, message: str = "有効なHTTP(S) URLを指定してください。") -> None:
        super().__init__("INVALID_URL", message, 400)


class UnsafeUrlError(PublicError):
    def __init__(self) -> None:
        super().__init__("UNSAFE_URL", "安全でない接続先のため処理できません。", 400)


class MediaNotSupportedError(PublicError):
    def __init__(self) -> None:
        super().__init__(
            "MEDIA_NOT_SUPPORTED",
            "このURLからメディアを取得できませんでした。",
            422,
        )


class DownloadError(PublicError):
    def __init__(self, message: str = "メディアの取得に失敗しました。") -> None:
        super().__init__("DOWNLOAD_FAILED", message, 502)


class LimitExceededError(PublicError):
    def __init__(self, message: str) -> None:
        super().__init__("LIMIT_EXCEEDED", message, 413)


class ProcessingError(PublicError):
    def __init__(self, message: str = "音声の変換に失敗しました。") -> None:
        super().__init__("PROCESSING_FAILED", message, 500)


class JobNotFoundError(PublicError):
    def __init__(self) -> None:
        super().__init__("JOB_NOT_FOUND", "指定されたJobが見つかりません。", 404)


class OutputNotReadyError(PublicError):
    def __init__(self) -> None:
        super().__init__("OUTPUT_NOT_READY", "出力ファイルはまだ利用できません。", 409)

