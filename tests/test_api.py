import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from modelswitch import jobs
from modelswitch.api import create_app
from modelswitch.schema import parse


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.delenv("MODELSWITCH_DATABASE_URL", raising=False)
    monkeypatch.delenv("MODELSWITCH_BROKER", raising=False)
    return shutil.copytree(
        Path(__file__).parents[1] / "examples/upgrade",
        tmp_path / "app",
        ignore=shutil.ignore_patterns(".modelswitch"),
    )


def test_exclusive_job(root):
    store = jobs.Store(root)
    key = store.create()
    assert not store.create()
    assert store.stop(key)
    jobs.execute(root, key)
    assert store.history()[0]["status"] == "cancelled"
    assert store.create()


def test_dashboard_api(root, monkeypatch):
    def measure(root, notify):
        notify(96, 96, "mock")
        return parse((root / "results.json").read_bytes())

    monkeypatch.setattr(jobs, "measure", measure)
    h = {"X-ModelSwitch": "1"}
    with TestClient(create_app(root)) as client:
        assert client.get("/api/runs/sample/patch").json()["to"] == "qwen-1-5b"
        assert client.post("/api/runs").status_code == 403
        assert (
            client.post(
                "/api/runs", headers={**h, "Origin": "https://example.org"}
            ).status_code
            == 403
        )
        assert client.get("/api/runs/bad").status_code == 404
        assert (
            client.post(
                "/api/runs/sample/simulate", headers=h, json={"max_regressions": 0}
            ).json()["status"]
            == "review"
        )
        key = client.post("/api/runs", headers=h).json()["id"]
        for _ in range(100):
            if client.get("/api/runs").json()[0]["status"] == "completed":
                break
            time.sleep(0.04)
        assert (
            client.get("/api/runs/" + key).json()["decision"]["winner"] == "qwen-1-5b"
        )
        assert client.post("/api/runs/" + key + "/stop", headers=h).status_code == 409


def test_errors_not_scored_or_leaked(root, monkeypatch):
    def bad(*a):
        raise ValueError("private details")

    monkeypatch.setattr(jobs, "measure", bad)
    store = jobs.Store(root)
    key = store.create()
    with pytest.raises(ValueError):
        jobs.execute(root, key)
    assert store.history()[0]["status"] == "failed"
    assert "private details" not in str(store.history())
    with pytest.raises(KeyError):
        store.get(key)
