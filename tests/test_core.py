import json
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest

from modelswitch.benchmark import matches, measure
from modelswitch.discovery import lineage, scan
from modelswitch.migrate import apply, draft, plan, rollback
from modelswitch.policy import decide, license_issues
from modelswitch.providers import HTTPModel, weights
from modelswitch.schema import Policy, Profile, Task, load, parse

ROOT = Path(__file__).parents[1] / "examples"


@pytest.fixture
def app(tmp_path):
    return shutil.copytree(
        ROOT / "upgrade",
        tmp_path / "app",
        ignore=shutil.ignore_patterns(".modelswitch"),
    )


def report(root):
    return parse((root / "results.json").read_bytes())


@pytest.mark.parametrize("folder,status", [("upgrade", "switch"), ("support", "keep")])
def test_actual_recordings(folder, status):
    r = report(ROOT / folder)
    decision = decide(r)
    assert decision["status"] == status
    assert decision["winner"] == "qwen-1-5b"
    assert [len(s["passed"]) for s in decision["metrics"]] == [28, 16, 13]
    assert all(s["monthly_usd"] is None for s in decision["metrics"])
    if folder == "upgrade":
        assert decision["metrics"][0]["regressions"] == ["ticket-09"]
        assert len(decision["metrics"][0]["gains"]) == 13
    else:
        with pytest.raises(ValueError):
            plan(ROOT / folder, r)


@pytest.mark.parametrize(
    "field",
    ["missing", "score", "answer", "latency", "usage", "task", "profile", "memory"],
)
def test_reject_invalid_evidence(app, field):
    data = report(app)
    run = data["runs"][0]
    row = run["rows"][0]
    if field == "missing":
        run["rows"].pop()
    if field == "score":
        row["correct"] = not row["correct"]
    if field == "answer":
        row["answer"] = "other"
    if field == "latency":
        row["ms"] = -1
    if field == "usage":
        row["output"] = -5
    if field == "task":
        row["task"] = "unknown"
    if field == "profile":
        run["id"] = "other"
    if field == "memory":
        run["memory_mib"] = 0
    with pytest.raises(ValueError):
        decide(data)


@pytest.mark.parametrize(
    "opts",
    [
        {"memory_mib": 1},
        {"max_regressions": 0},
        {"allowed_licenses": []},
        {"objective": "monthly_usd"},
        {"max_monthly_usd": 1},
        {"max_p95_ms": 2},
    ],
)
def test_blocked_review(app, opts):
    assert decide(report(app), Policy(**opts))["winner"] is None


def test_prices_measured_usage_and_missing(app):
    r = report(app)
    for profile in r["manifest"]["profiles"]:
        profile["rates"] = {"input": 1.5, "output": 2.5}
    policy = Policy(objective="monthly_usd", monthly_requests=1000000)
    a = decide(r, policy)["metrics"][0]
    assert a["monthly_usd"] == pytest.approx(
        sum(x["input"] * 1.5 + x["output"] * 2.5 for x in r["runs"][0]["rows"]) / 32
    )
    r["runs"][0]["rows"][0]["output"] = None
    assert decide(r, policy)["metrics"][0]["monthly_usd"] is None
    assert decide(r, policy)["winner"] is None


@pytest.mark.parametrize(
    ("how", "expected", "actual", "yes"),
    [
        ("exact", "yes", " YES\n", True),
        ("exact", "2", "20", False),
        ("contains", "red blue", "red   BLUE green", True),
        ("json", '{"a":1,"b":2}', '{"b":2,"a":1}', True),
        ("json", "true", "1", False),
        ("json", "{}", "bad", False),
        ("json", '{"a":1}', '{"a":2,"a":1}', False),
    ],
)
def test_matchers(how, expected, actual, yes):
    assert (
        matches(Task(id="a", expected=expected, matcher=how, prompt="?"), actual) is yes
    )


def test_one_warmup_no_answer_injection(app):
    calls = []

    @contextmanager
    def provider(p, m):
        def chat(prompt):
            calls.append(prompt)
            return "Access", 2, 1

        yield chat

    r = measure(app, provider=provider)
    assert len(calls) == 99
    assert calls[1:33] == [t["prompt"] for t in r["tasks"]]
    assert all(r["memory_mib"] is None for r in r["runs"])
    assert decide(r)["winner"] is None


def test_known_and_unknown_licenses(app):
    m = load(app)[0]
    p = m.profiles[0]
    assert not license_issues(p, m.policy)
    top = p.cards[0]
    p.cards[-1].license = None
    assert "unknown" in license_issues(p, m.policy)[0]
    p.cards.pop()
    assert "unknown" in license_issues(p, m.policy)[0]
    top.bases = [top.repo]
    assert "Cyclic" in license_issues(p, m.policy)[0]
    p.cards = []
    assert license_issues(p, m.policy)


def test_card_lookup_cycle():
    def fetch(name):
        return {
            "sha": "a" * 40,
            "cardData": {"license": "apache-2.0", "base_model": "owner/b"},
        }

    assert len(lineage("owner/a", fetch)) == 2
    with pytest.raises(ValueError):
        lineage("../../other", fetch)


def test_scanner_ignores_dynamic_and_hidden_files(tmp_path):
    (tmp_path / "x.py").write_text(
        'raise RuntimeError()\nf(model="sample-a")\nx.from_pretrained("org/sample")\nf(model=dynamic)'
    )
    (tmp_path / ".env").write_text("MODEL=SECRET")
    (tmp_path / "app.ts").write_text('model: "sample-b"')
    assert {x["model"] for x in scan(tmp_path)} == {
        "sample-a",
        "org/sample",
        "sample-b",
    }


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org",
        "https://user:password@example.org",
        "https://a.com?token=x",
        "file:///etc",
    ],
)
def test_bad_urls(url):
    with pytest.raises(ValueError):
        Profile(id="x", model="m", provider="openai", url=url)


@pytest.mark.parametrize("provider", ["openai", "ollama"])
def test_wire_contract(app, provider, monkeypatch):
    monkeypatch.setenv("TEST_KEY", "secret")
    p = Profile(
        id="x",
        model="engine",
        url="http://localhost:11434",
        provider=provider,
        key_env="TEST_KEY",
    )
    m = load(app)[0]

    def handle(req):
        body = json.loads(req.content)
        assert req.headers["authorization"] == "Bearer secret"
        assert "secret" not in req.content.decode()
        assert body["messages"][-1]["content"] == "test"
        if provider == "ollama":
            assert req.url.path == "/api/chat"
            return httpx.Response(
                200,
                json={
                    "message": {"content": "ok"},
                    "prompt_eval_count": 5,
                    "eval_count": 1,
                },
            )
        assert req.url.path == "/chat/completions"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 1},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert HTTPModel(p, m, client, p.url)("test") == ("ok", 5, 1)


def test_checksum_mismatch(app, monkeypatch):
    p = load(app)[0].profiles[0]
    monkeypatch.setenv("MODELSWITCH_WEIGHTS", str(app))
    (app / p.model).write_bytes(b"invalid")
    with pytest.raises(ValueError, match="Checksum"):
        weights(p)


def test_roundtrip_and_drift(app):
    data = report(app)
    f = app / "modelswitch.json"
    before = f.read_bytes()
    assert "qwen-1-5b" in plan(app, data)["patch"]
    with pytest.raises(ValueError):
        apply(app, data, "smol-360m")
    backup = apply(app, data)
    assert load(app)[0].active == "qwen-1-5b"
    with pytest.raises(ValueError):
        apply(app, data)
    after = f.read_bytes()
    f.write_bytes(after + b"  ")
    with pytest.raises(ValueError):
        rollback(app, backup)
    f.write_bytes(after)
    rollback(app, backup)
    assert f.read_bytes() == before
    with (app / "tasks.jsonl").open("a") as handle:
        handle.write("\n")
    with pytest.raises(ValueError):
        plan(app, data)


def test_preview_pull_request_and_git_patch(app):
    def git(*args):
        return subprocess.run(["git", *args], cwd=app, capture_output=True, check=True)

    git("init", "-b", "main")
    git("add", "modelswitch.json", "tasks.jsonl")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-m",
        "demo",
    )
    result = draft(app, report(app))
    assert "ticket-09" in result and "diff --git" not in result
    patch = app / "change.patch"
    patch.write_bytes(plan(app, report(app))["patch"].encode())
    git("apply", "--check", "change.patch")
    assert load(app)[0].active == "qwen-0-5b"
