"""Offline tests of the actual job API and two plausible moments, without a model."""
import pytest
from fastapi.testclient import TestClient

from api import engine2, pipeline, store
from api.main import app
from api.schema import Provenance, Recipe
from .test_align import say
from .test_engine2 import fr

JOB = 'd' * 32
URL = '/jobs/' + JOB


def sample_recipe():
    words, utt = say("दाल को चलाते रहें", 4000)
    frames = [fr(ms, "stirring", ingredients=("dal",)) for ms in range(0, 3000, 1000)]
    frames += [fr(ms, "none", obj="lid") for ms in range(3000, 6000, 1000)]
    frames += [fr(ms, "stirring", ingredients=("dal",)) for ms in range(6000, 9000, 1000)]
    steps, evidence, ingredients, questions = engine2.run([utt], words, frames, 8100)
    return Recipe(job_id=JOB, title=None, excerpt=True, duration_ms=8100,
                  evidence=evidence, steps=steps, ingredients=ingredients, questions=questions,
                  frames=frames, words=words, utterances=[utt], notes=["Offline test with synthetic observations."],
                  provenance=Provenance(pipeline_version=pipeline.REVIEW_VERSION, media_sha256="fixture",
                                        language="hi", models={}))


def seed():
    recipe = sample_recipe()
    with store.db() as c:
        c.execute("insert into jobs values (?,?,?,?,?,?,?,?,?)",
                  (JOB, "fixture", "hi", pipeline.REVIEW_VERSION, "done", "done", None, store.now(), store.now()))
    store.stage_put(JOB, "recipe", recipe.model_dump(mode="json"))
    return next(q for q in recipe.questions if q.kind == "choose")


@pytest.fixture
def review(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "test.db")
    q = seed()
    with TestClient(app) as client:
        yield client, q


def submit(client, q, value, status="family_confirmed"):
    return client.post(URL + "/answers", json={"question_id": q.id, "value": value, "status": status})


def test_choice_survives_reload_and_can_be_changed(review):
    client, q = review
    original = client.get(URL).json()["recipe"]
    assert original["steps"][0]["status"] == "suggested"
    for fid in reversed(q.options):
        assert submit(client, q, fid).status_code == 200
        result = client.get(URL).json()["recipe"]
        ev, step = result["evidence"][0], result["steps"][0]
        assert ev["visual"]["best_frame_id"] == fid
        assert ev["level"] == "suggested" and step["status"] == "linked"
        assert ev["speech"] == original["evidence"][0]["speech"]
        assert ev["offset_ms"] == ev["visual"]["interval_ms"][0] - 4000
        lo, hi = step["clips"]["see_ms"]
        assert 0 <= lo < hi <= result["duration_ms"]
    assert submit(client, q, "none", "family_corrected").status_code == 200
    r = client.get(URL).json()["recipe"]
    assert r["steps"][0]["status"] == "needs_confirmation"
    assert r["steps"][0]["clips"]["see_ms"] is None
    assert r["evidence"][0]["visual"] is None and r["evidence"][0]["offset_ms"] is None
    assert store.stage_get(JOB, "recipe") == original


def test_only_offered_frames_and_consistent_answers(review):
    client, q = review
    assert submit(client, q, "f999999").status_code == 422
    assert submit(client, q, "none").status_code == 422
    assert submit(client, q, q.options[0], "family_corrected").status_code == 422
    assert not client.get(URL).json()["answers"]


def test_version_boundary_on_retry(review):
    client, _ = review
    with store.db() as c:
        c.execute("update jobs set state='failed', pipeline_key='old' where id=?", (JOB,))
    assert client.post(URL + "/retry").status_code == 409


def test_review_pipeline_skips_the_second_pass(tmp_path, monkeypatch):
    from api import vision2
    from .test_reliability import make_video, new_job

    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(pipeline, "ENGINE", pipeline.REVIEW_VERSION)
    monkeypatch.setattr(pipeline, "PIPELINE_VERSION", pipeline.REVIEW_VERSION)
    monkeypatch.setattr(pipeline, "V2", True)
    monkeypatch.setattr(engine2, "bedrock_verifier", lambda *a: pytest.fail("Unexpected second look"))
    monkeypatch.setattr(vision2, "observe", lambda paths, ledger: ([], []))
    job = new_job(make_video(tmp_path / "quiet.mp4"))
    pipeline.run(job)
    result = store.stage_get(job, "recipe")
    assert result["provenance"]["pipeline_version"] == "2.1.0"
    assert "verify" not in result["provenance"]["models"]


def test_shared_example_is_listed_read_only_and_kept(review, monkeypatch):
    from api import main
    client, q = review
    assert client.get('/sample').status_code == 404
    monkeypatch.setattr(main, "SAMPLE_JOB", JOB)
    assert client.get('/sample').json() == {"id": JOB}
    assert client.get(URL).status_code == 200
    assert client.post(URL + '/answers', json={"question_id": q.id, "status": "family_confirmed"}).status_code == 403
    assert client.post(URL + '/retry').status_code == 403
    assert client.delete(URL).status_code == 403
    assert pipeline.purge_older_than(-1, keep=JOB) == 0
    assert client.get(URL).status_code == 200
