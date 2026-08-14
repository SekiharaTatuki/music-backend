import time

from fastapi.testclient import TestClient

from media_backend.config import Settings
from media_backend.errors import MediaNotSupportedError
from media_backend.main import create_app
from media_backend.models import JobStatus


class ApiService:
    async def analyze(self, url):
        raise MediaNotSupportedError()

    async def process(self, request, job_id, progress):
        raise MediaNotSupportedError()


class SuccessfulApiService:
    def __init__(self, root):
        self.root = root

    async def analyze(self, url):
        raise AssertionError("not used")

    async def process(self, request, job_id, progress):
        job_dir = self.root / job_id
        job_dir.mkdir(parents=True)
        progress(JobStatus.downloading, 50)
        output = job_dir / "output.mp3"
        output.write_bytes(b"test-audio")
        return output, "track.mp3", "track", None


class SuccessfulApiServiceWithThumbnail(SuccessfulApiService):
    async def process(self, request, job_id, progress):
        job_dir = self.root / job_id
        job_dir.mkdir(parents=True)
        progress(JobStatus.downloading, 50)
        output = job_dir / "output.mp3"
        output.write_bytes(b"test-audio")
        thumbnail = job_dir / "thumbnail.jpg"
        thumbnail.write_bytes(b"test-image")
        return output, "track.mp3", "track", thumbnail

def test_health_and_public_error_shape(tmp_path):
    app = create_app(
        Settings(temp_dir=tmp_path, cleanup_interval_seconds=3600),
        service=ApiService(),
    )
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        response = client.post("/api/media/analyze", json={"url": "https://example.test"})
    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "MEDIA_NOT_SUPPORTED",
            "message": "このURLからメディアを取得できませんでした。",
        }
    }


def test_request_validation_does_not_leak_internal_details(tmp_path):
    app = create_app(Settings(temp_dir=tmp_path), service=ApiService())
    with TestClient(app) as client:
        response = client.post(
            "/api/download",
            json={"url": "", "format": "not-a-format", "quality": "high"},
        )
    assert response.status_code == 422
    assert response.json() == {
        "error": {"code": "INVALID_REQUEST", "message": "入力内容を確認してください。"}
    }


def test_download_job_api_completes_and_serves_audio_mime_type(tmp_path):
    app = create_app(
        Settings(temp_dir=tmp_path, cleanup_interval_seconds=3600),
        service=SuccessfulApiService(tmp_path),
    )
    with TestClient(app) as client:
        created = client.post(
            "/api/download",
            json={"url": "https://example.test/song.mp3", "format": "mp3", "quality": "high"},
        )
        assert created.status_code == 202
        job_id = created.json()["job_id"]
        for _ in range(100):
            status = client.get(f"/api/jobs/{job_id}").json()
            if status["status"] in {"completed", "failed"}:
                break
            time.sleep(0.01)
        assert status["status"] == "completed"
        assert status["progress"] == 100
        output = client.get(status["output_url"])
    assert output.status_code == 200
    assert output.headers["content-type"].startswith("audio/mpeg")
    assert output.content == b"test-audio"


def test_download_job_api_serves_thumbnail_when_available(tmp_path):
    app = create_app(
        Settings(temp_dir=tmp_path, cleanup_interval_seconds=3600),
        service=SuccessfulApiServiceWithThumbnail(tmp_path),
    )
    with TestClient(app) as client:
        created = client.post(
            "/api/download",
            json={"url": "https://example.test/song.mp3", "format": "mp3", "quality": "high"},
        )
        job_id = created.json()["job_id"]
        for _ in range(100):
            status = client.get(f"/api/jobs/{job_id}").json()
            if status["status"] in {"completed", "failed"}:
                break
            time.sleep(0.01)
        assert status["status"] == "completed"
        assert status["thumbnail_url"] == f"/api/jobs/{job_id}/thumbnail"
        thumbnail = client.get(status["thumbnail_url"])
    assert thumbnail.status_code == 200
    assert thumbnail.content == b"test-image"


def test_download_job_api_thumbnail_url_is_none_without_thumbnail(tmp_path):
    app = create_app(
        Settings(temp_dir=tmp_path, cleanup_interval_seconds=3600),
        service=SuccessfulApiService(tmp_path),
    )
    with TestClient(app) as client:
        created = client.post(
            "/api/download",
            json={"url": "https://example.test/song.mp3", "format": "mp3", "quality": "high"},
        )
        job_id = created.json()["job_id"]
        for _ in range(100):
            status = client.get(f"/api/jobs/{job_id}").json()
            if status["status"] in {"completed", "failed"}:
                break
            time.sleep(0.01)
        assert status["status"] == "completed"
        assert status["thumbnail_url"] is None
        missing = client.get(f"/api/jobs/{job_id}/thumbnail")
    assert missing.status_code == 409
