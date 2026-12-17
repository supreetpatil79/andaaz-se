import re
import subprocess
from pathlib import Path

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi.testclient import TestClient

from api import bedrock, pipeline, store, vision, vision2
from api.schema import Call

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def tmp_store(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(bedrock, "_sleep", lambda s: None)
    yield tmp_path


def make_video(path: Path, seconds: float = 3, audio: str | None = "anullsrc=r=16000:cl=mono") -> Path:
    args = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=320x240:rate=10:duration={seconds}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"{audio}", "-shortest", "-c:a", "aac"]
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True, timeout=60)
    return path


def throttle():
    return ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow down"}}, "Converse")


# ---------------------------------------------------------------- retries and budgets


def test_retry_recovers_from_throttling_and_network_errors():
    errors = [throttle(), EndpointConnectionError(endpoint_url="x")]

    def flaky():
        if errors:
            raise errors.pop(0)
        return "ok"

    assert bedrock.with_retry(flaky, "t") == "ok" and not errors


def test_retry_gives_up_after_the_limit():
    calls = []

    def always():
        calls.append(1)
        raise throttle()

    with pytest.raises(ClientError):
        bedrock.with_retry(always, "t")
    assert len(calls) == bedrock.RETRY_ATTEMPTS


def test_validation_errors_are_not_retried():
    calls = []

    def bad():
        calls.append(1)
        raise ClientError({"Error": {"Code": "ValidationException", "Message": "no"}}, "Converse")

    with pytest.raises(ClientError):
        bedrock.with_retry(bad, "t")
    assert len(calls) == 1


def test_per_job_call_cap(monkeypatch):
    monkeypatch.setattr(bedrock, "MAX_CALLS_PER_JOB", 2)
    led = bedrock.Ledger("j")
    for _ in range(2):
        led.add(Call(stage="s", provider="bedrock", model="m", latency_ms=1))
    with pytest.raises(bedrock.BudgetExceeded):
        led.check()


def test_daily_spending_limit(monkeypatch):
    monkeypatch.setattr(bedrock, "MAX_DAILY_USD", 0.01)
    led = bedrock.Ledger("j")
    led.add(Call(stage="s", provider="bedrock", model="us.amazon.nova-pro-v1:0", latency_ms=1,
                 input_tokens=20_000, output_tokens=0))  # $0.016
    with pytest.raises(bedrock.BudgetExceeded, match="daily"):
        bedrock.Ledger("other").check()


# ---------------------------------------------------------------- API


@pytest.fixture
def client(monkeypatch):
    from api import main
    submitted = []
    monkeypatch.setattr(main.worker, "submit", lambda fn, *a: submitted.append(a))
    with TestClient(main.app) as c:
        c.submitted = submitted
        yield c


def test_duplicate_upload_maps_to_one_job(client, tmp_path):
    v = make_video(tmp_path / "a.mp4")
    a = client.post("/jobs", files={"video": ("a.mp4", v.read_bytes(), "video/mp4")}).json()
    b = client.post("/jobs", files={"video": ("b.mp4", v.read_bytes(), "video/mp4")}).json()
    assert a["id"] == b["id"] and b["reused"] and len(client.submitted) == 1


def test_rejects_non_video_silent_video_and_oversize(client, tmp_path, monkeypatch):
    r = client.post("/jobs", files={"video": ("x.mp4", b"not a video", "video/mp4")})
    assert r.status_code == 422
    silent = make_video(tmp_path / "s.mp4", audio=None)
    r = client.post("/jobs", files={"video": ("s.mp4", silent.read_bytes(), "video/mp4")})
    assert r.status_code == 422 and "no sound" in r.json()["detail"]
    from api import media
    monkeypatch.setattr(media, "MAX_BYTES", 1000)
    r = client.post("/jobs", files={"video": ("a.mp4", make_video(tmp_path / "b.mp4").read_bytes(), "video/mp4")})
    assert r.status_code == 413
    assert not list((store.DATA_DIR / "jobs").iterdir())  # rejected uploads leave nothing behind


def test_rejects_videos_over_90_seconds(client, tmp_path):
    long = make_video(tmp_path / "l.mp4", seconds=91)
    r = client.post("/jobs", files={"video": ("l.mp4", long.read_bytes(), "video/mp4")})
    assert r.status_code == 422 and "90 seconds" in r.json()["detail"]


def test_unknown_ids_and_path_tricks_are_404(client, tmp_path):
    assert client.get("/jobs/nope").status_code == 404
    v = make_video(tmp_path / "a.mp4")
    jid = client.post("/jobs", files={"video": ("a.mp4", v.read_bytes(), "video/mp4")}).json()["id"]
    assert client.get(f"/jobs/{jid}/frames/..%2Finput.mp4").status_code == 404
    assert client.post(f"/jobs/{jid}/answers", json={"question_id": "q99", "status": "family_confirmed"}).status_code == 404


def test_delete_removes_media_and_records(client, tmp_path):
    v = make_video(tmp_path / "a.mp4")
    jid = client.post("/jobs", files={"video": ("a.mp4", v.read_bytes(), "video/mp4")}).json()["id"]
    assert (store.DATA_DIR / "jobs" / jid / "input.mp4").exists()
    assert client.delete(f"/jobs/{jid}").status_code == 204
    assert not (store.DATA_DIR / "jobs" / jid).exists() and client.get(f"/jobs/{jid}").status_code == 404


# ---------------------------------------------------------------- pipeline


def new_job(video: Path) -> str:
    jid = "a" * 32
    d = pipeline.job_dir(jid)
    d.mkdir(parents=True)
    (d / "input.mp4").write_bytes(video.read_bytes())
    with store.db() as c:
        c.execute("insert into jobs values (?,?,?,?,?,?,?,?,?)", (jid, "0", "hi", "k", "queued", None, None, store.now(), store.now()))
    return jid


def test_video_without_speech_finishes_with_a_note_and_no_speech_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(vision, "observe", lambda paths, ledger: ([], []))
    monkeypatch.setattr(vision2, "observe", lambda paths, ledger: ([], []))
    jid = new_job(make_video(tmp_path / "q.mp4", seconds=4))  # silent audio track
    pipeline.run(jid)
    with store.db() as c:
        assert c.execute("select state from jobs where id = ?", (jid,)).fetchone()["state"] == "done"
    r = store.stage_get(jid, "recipe")
    assert r["steps"] == [] and "No speech" in r["notes"][0]
    assert not [c for c in r["provenance"]["calls"] if not c["cached"]]


def test_failed_stage_resumes_without_redoing_finished_stages(tmp_path, monkeypatch):
    def boom(paths, ledger):
        raise EndpointConnectionError(endpoint_url="x")

    monkeypatch.setattr(vision, "observe", boom)
    monkeypatch.setattr(vision2, "observe", boom)
    jid = new_job(make_video(tmp_path / "q.mp4", seconds=3))
    pipeline.run(jid)
    with store.db() as c:
        row = c.execute("select state, error from jobs where id = ?", (jid,)).fetchone()
    assert row["state"] == "failed" and "retry" in row["error"] and "x" not in row["error"]
    assert store.stage_get(jid, "speech") is not None

    monkeypatch.setattr(vision, "observe", lambda paths, ledger: ([], []))
    monkeypatch.setattr(vision2, "observe", lambda paths, ledger: ([], []))
    pipeline.run(jid)
    stages = {s["name"]: s["cached"] for s in store.stage_get(jid, "recipe")["provenance"]["stages"]}
    assert stages["speech"] is True and stages["vision2" if pipeline.V2 else "vision"] is False


def test_purge_deletes_old_jobs_only(tmp_path):
    jid = new_job(make_video(tmp_path / "q.mp4"))
    with store.db() as c:
        c.execute("update jobs set updated_at = '2000-01-01T00:00:00+00:00' where id = ?", (jid,))
    assert pipeline.purge_older_than(7) == 1 and not pipeline.job_dir(jid).exists()


# ---------------------------------------------------------------- repository hygiene


def test_no_credentials_or_media_in_git():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    media = [f for f in files if re.search(r"\.(mp4|mov|webm|wav|mp3|m4a)$", f, re.I)]
    assert not media, media
    key = re.compile(r"AKIA[0-9A-Z]{16}|aws_secret_access_key\s*=|-----BEGIN [A-Z ]*PRIVATE KEY")
    account = re.compile(r"\b\d{12}\b")
    for f in files:
        p = ROOT / f
        if p.suffix in (".json", ".py", ".md", ".ts", ".tsx", ".toml", ".txt", ".yml", ".yaml", ".example") and "lock" not in f:
            text = p.read_text(errors="ignore")
            assert not key.search(text), f
            assert not account.search(text) or f.endswith(("package-lock.json",)), f
