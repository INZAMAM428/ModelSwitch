"""Explicit input contracts. Never import or execute a scanned application."""

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,47}$")]
Repo = Annotated[str, Field(pattern=r"^[\w-][\w.-]*/[\w-][\w.-]*$")]
Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
Commit = Annotated[str, Field(pattern="^[a-f0-9]{40}$")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class Card(Record):
    repo: Repo
    revision: Commit
    license: str | None = None
    bases: list[Repo] = []


class Rates(Record):
    input: float = Field(ge=0)
    output: float = Field(ge=0)


class Profile(Record):
    id: Key
    provider: Literal["llama.cpp", "ollama", "openai", "transformers"]
    model: str = Field(min_length=1, max_length=160)
    url: str | None = None
    key_env: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]*$")
    sha256: Digest | None = None
    cards: list[Card] = []
    rates: Rates | None = None

    @model_validator(mode="after")
    def check(self):
        if self.provider == "llama.cpp":
            if (
                not self.sha256
                or not self.model.endswith(".gguf")
                or Path(self.model).name != self.model
                or "\\" in self.model
            ):
                raise ValueError("Use a single GGUF filename and a pinned sha256")
        if self.provider == "transformers" and (
            not self.cards or self.model != self.cards[0].repo
        ):
            raise ValueError("Transformers needs a matching pinned model card")
        if self.provider == "openai" and not self.url:
            raise ValueError("Set the API base URL including /v1")
        if self.url:
            u = urlsplit(self.url)
            local = u.hostname in ("127.0.0.1", "localhost", "::1")
            if (
                u.username
                or u.password
                or u.query
                or u.fragment
                or not u.hostname
                or (u.scheme != "https" and not (u.scheme == "http" and local))
            ):
                raise ValueError("Use a clean HTTPS or loopback URL")
        if len({c.repo for c in self.cards}) != len(self.cards):
            raise ValueError("Duplicate model cards")
        return self


class Policy(Record):
    max_loss_pp: float = Field(ge=0, le=100, default=3)
    max_regressions: int = Field(ge=0, default=1)
    max_p95_ms: float | None = Field(default=None, gt=0)
    memory_mib: float | None = Field(default=None, gt=0)
    max_monthly_usd: float | None = Field(default=None, ge=0)
    monthly_requests: int = Field(default=100000, ge=1, le=1000000000)
    objective: Literal["p95_ms", "memory_mib", "monthly_usd", "accuracy"] = "p95_ms"
    allowed_licenses: list[str] = ["apache-2.0", "mit"]
    block_critical: bool = True


class Manifest(Record):
    active: Key
    profiles: list[Profile] = Field(min_length=2, max_length=12)
    policy: Policy = Policy()
    system: str = Field(min_length=1, max_length=4000)
    labels: list[str] = Field(default=[], max_length=64)
    max_tokens: int = Field(default=32, ge=1, le=2048)

    @model_validator(mode="after")
    def check(self):
        names = [p.id for p in self.profiles]
        if len(set(names)) != len(names) or self.active not in names:
            raise ValueError("Provide unique IDs including active")
        if len(set(self.labels)) != len(self.labels) or any(
            not x.isascii() or not x.isalpha() for x in self.labels
        ):
            raise ValueError("Use unique alphabetic ASCII labels")
        return self

    def profile(self, key):
        return next(p for p in self.profiles if p.id == key)


class Task(Record):
    id: Key
    prompt: str = Field(min_length=1, max_length=12000)
    expected: str = Field(min_length=1, max_length=5000)
    critical: bool = False
    matcher: Literal["exact", "contains", "json"] = "exact"
    group: str = "general"


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return dict(pairs)


def parse(text):
    return json.loads(
        text,
        object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite number")),
    )


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def load(root):
    raw = (Path(root) / "modelswitch.json").read_bytes()
    cases = (Path(root) / "tasks.jsonl").read_bytes()
    m = Manifest.model_validate(parse(raw))
    tasks = [Task.model_validate(parse(s)) for s in cases.splitlines() if s.strip()]
    if not 1 <= len(tasks) <= 1000 or len({t.id for t in tasks}) != len(tasks):
        raise ValueError("Use 1–1000 unique task IDs")
    for t in tasks:
        if t.matcher == "json":
            parse(t.expected)
        if not t.expected.strip() or (m.labels and t.expected not in m.labels):
            raise ValueError(f"Invalid expected answer in {t.id}")
    return m, tasks, digest(raw), digest(cases)
