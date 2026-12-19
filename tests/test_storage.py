"""S3 media serving, with the S3 calls replaced (no network)."""
import pytest
from fastapi.testclient import TestClient

from api import pipeline, storage, store
from api.main import app

JOB = 'e' * 32


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "test.db")
    with store.db() as c:
        c.execute("insert into jobs values (?,?,?,?,?,?,?,?,?)",
                  (JOB, "fixture", "hi", pipeline.PIPELINE_VERSION, "done", "done", None, store.now(), store.now()))
    d = pipeline.job_dir(JOB)
    (d / "frames").mkdir(parents=True)
    (d / "input.mp4").write_bytes(b"video")
    (d / "frames" / "f001000.jpg").write_bytes(b"jpeg")
    with TestClient(app) as client:
        yield client


def test_media_comes_from_disk_without_a_bucket(api, monkeypatch):
    monkeypatch.setattr(storage, "BUCKET", "")
    r = api.get(f"/jobs/{JOB}/frames/f001000")
    assert r.status_code == 200 and r.content == b"jpeg"


def test_stored_media_redirects_to_a_signed_link(api, monkeypatch):
    monkeypatch.setattr(storage, "BUCKET", "bucket")
    monkeypatch.setattr(storage, "signed_url", lambda job, rel: f"https://s3.example/{job}/{rel}?sig")
    store.stage_put(JOB, "s3", {"files": ["input.mp4", "frames/f001000.jpg"]})
    r = api.get(f"/jobs/{JOB}/video", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == f"https://s3.example/{JOB}/input.mp4?sig"
    r = api.get(f"/jobs/{JOB}/frames/f001000", follow_redirects=False)
    assert r.headers["location"].endswith("frames/f001000.jpg?sig")


def test_media_not_copied_to_s3_is_served_from_disk(api, monkeypatch):
    monkeypatch.setattr(storage, "BUCKET", "bucket")
    store.stage_put(JOB, "s3", {"files": ["input.mp4"]})
    r = api.get(f"/jobs/{JOB}/frames/f001000", follow_redirects=False)
    assert r.status_code == 200 and r.content == b"jpeg"


def test_deleting_a_job_deletes_its_objects(api, monkeypatch):
    deleted = []
    monkeypatch.setattr(storage, "BUCKET", "bucket")
    monkeypatch.setattr(storage, "delete_job", deleted.append)
    assert api.delete(f"/jobs/{JOB}").status_code == 204
    assert deleted == [JOB] and not pipeline.job_dir(JOB).exists()


def test_upload_lists_the_video_and_frames(tmp_path, monkeypatch):
    sent = []

    class S3:
        def upload_file(self, path, bucket, key, ExtraArgs):
            sent.append((key, ExtraArgs["ContentType"], ExtraArgs["ServerSideEncryption"]))

    monkeypatch.setattr(storage, "BUCKET", "bucket")
    monkeypatch.setattr(storage, "_client", S3)
    (tmp_path / "frames").mkdir()
    (tmp_path / "input.mp4").write_bytes(b"v")
    (tmp_path / "frames" / "f000500.jpg").write_bytes(b"j")
    assert storage.upload_job(JOB, tmp_path) == ["input.mp4", "frames/f000500.jpg"]
    assert sent[0] == (f"jobs/{JOB}/input.mp4", "video/mp4", "AES256")
