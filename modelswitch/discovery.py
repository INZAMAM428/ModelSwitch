"""Public catalog lookup and static project inventory. Never execute the target."""

import ast
import hashlib
import os
import re
import tempfile
from pathlib import Path

import httpx

from .schema import Card, Manifest, parse

IGNORE = {
    ".git",
    ".next",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    "vendor",
    "out",
    "target",
}
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./:-]{1,130}$")
LITERAL = re.compile(
    r"""\b(?:model|model_id|model_name|MODEL|MODEL_ID)\s*[:=]\s*["']([\w.:-]+(?:/[\w.:-]+)*)["']"""
)


def scan(root):
    root = Path(root).resolve(strict=True)
    rows = []

    def hit(p, line, value, kind):
        if (
            isinstance(value, str)
            and NAME.fullmatch(value)
            and not value.startswith(("sk-", "ghp_", "hf_"))
        ):
            rows.append(
                dict(
                    path=p.relative_to(root).as_posix(),
                    line=line,
                    model=value,
                    source=kind,
                )
            )

    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in IGNORE)
        for file in sorted(files):
            p = Path(folder) / file
            if (
                file.startswith(".")
                or p.is_symlink()
                or not p.is_file()
                or p.stat().st_size > 1000000
            ):
                continue
            if p.suffix not in (
                ".py",
                ".js",
                ".ts",
                ".tsx",
                ".jsx",
                ".json",
                ".yaml",
                ".yml",
                ".toml",
            ):
                continue
            text = p.read_text("utf8", errors="replace")
            if p.name == "modelswitch.json":
                m = Manifest.model_validate(parse(text))
                hit(p, 1, m.profile(m.active).model, "active")
            elif p.suffix == ".py":
                try:
                    tree = ast.parse(text)
                except (SyntaxError, RecursionError):
                    continue
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.keyword)
                        and node.arg in {"model", "model_id", "model_name"}
                        and isinstance(node.value, ast.Constant)
                    ):
                        hit(p, node.lineno, node.value.value, "argument")
                    if (
                        isinstance(node, ast.Assign)
                        and isinstance(node.value, ast.Constant)
                        and any(
                            getattr(t, "id", "").lower()
                            in {"model", "model_id", "model_name"}
                            for t in node.targets
                        )
                    ):
                        hit(p, node.lineno, node.value.value, "assignment")
                    if (
                        isinstance(node, ast.Call)
                        and getattr(node.func, "attr", "") == "from_pretrained"
                        and node.args
                        and isinstance(node.args[0], ast.Constant)
                    ):
                        hit(p, node.lineno, node.args[0].value, "transformers")
            elif p.suffix == ".json":
                if p.name in {"package-lock.json", "results.json"}:
                    continue
                try:
                    obj = parse(text)
                except (ValueError, RecursionError):
                    continue
                if isinstance(obj, dict):
                    for k in ("model", "model_name", "model_id"):
                        hit(p, 1, obj.get(k), "config")
            else:
                for n, line in enumerate(text.splitlines(), 1):
                    for v in LITERAL.findall(line):
                        hit(p, n, v, "literal")
    return rows


def lineage(repo, fetch=None):
    pending = [repo]
    cards = {}
    while pending:
        name = pending.pop(0)
        if name in cards:
            continue
        if len(cards) >= 24 or not re.fullmatch(r"[\w-][\w.-]*/[\w-][\w.-]*", name):
            raise ValueError("Invalid or oversized model lineage")
        if fetch:
            d = fetch(name)
        else:
            d = (
                httpx.get(
                    "https://huggingface.co/api/models/" + name,
                    timeout=20,
                    trust_env=False,
                )
                .raise_for_status()
                .json()
            )
        meta = d.get("cardData") or {}
        parent = meta.get("base_model") or []
        if isinstance(parent, str):
            parent = [parent]
        lic = meta.get("license")
        cards[name] = Card(
            repo=name,
            revision=d["sha"],
            license=lic if isinstance(lic, str) else None,
            bases=parent,
        )
        pending += parent
    return [c.model_dump() for c in cards.values()]


def discover(query, ollama=False):
    if ollama:
        d = (
            httpx.get("http://127.0.0.1:11434/api/tags", trust_env=False, timeout=8)
            .raise_for_status()
            .json()
        )
        return [
            {"model": v["name"], "bytes": v["size"]}
            for v in d["models"]
            if query.lower() in v["name"].lower()
        ]
    rows = (
        httpx.get(
            "https://huggingface.co/api/models",
            params={
                "search": query,
                "filter": "text-generation",
                "sort": "downloads",
                "direction": -1,
                "limit": 10,
                "full": "true",
            },
            timeout=25,
            trust_env=False,
        )
        .raise_for_status()
        .json()
    )
    return [
        {
            "model": v["id"],
            "license_tags": [t for t in v.get("tags", []) if t.startswith("license:")],
            "downloads": v.get("downloads"),
        }
        for v in rows
    ]


def download(m):
    folder = Path(
        os.environ.get("MODELSWITCH_WEIGHTS", Path.home() / ".cache" / "modelswitch")
    )
    folder.mkdir(parents=True, exist_ok=True)
    for p in m.profiles:
        if p.provider != "llama.cpp":
            continue
        card = p.cards[0]
        target = folder / p.model
        if target.exists():
            with target.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() == p.sha256:
                    continue
            raise ValueError(
                f"Unexpected contents in {target}. Move it aside before downloading."
            )
        if not re.fullmatch(r"[\w.-]+", p.model):
            raise ValueError("Unexpected GGUF filename")
        url = f"https://huggingface.co/{card.repo}/resolve/{card.revision}/{p.model}"
        print("Downloading", p.model, flush=True)
        with tempfile.NamedTemporaryFile(delete=False, dir=folder) as f:
            tmp = Path(f.name)
        try:
            with (
                httpx.stream(
                    "GET", url, follow_redirects=True, timeout=150, trust_env=False
                ) as response,
                tmp.open("wb") as file,
            ):
                response.raise_for_status()
                h = hashlib.sha256()
                for block in response.iter_bytes(1024 * 1024):
                    h.update(block)
                    file.write(block)
            if h.hexdigest() != p.sha256:
                raise ValueError("Downloaded weights failed verification")
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)


def shortlist(manifest, results):
    """Resolve upstream cards for a short list without downloading weights."""
    from .policy import license_issues
    from .schema import Profile

    known = {c.repo for p in manifest.profiles for c in p.cards}
    choices = []
    for item in results:
        repo = item["model"]
        if repo in known:
            continue
        candidate = Profile(id="candidate", model=repo, provider="ollama")
        try:
            candidate.cards = [Card.model_validate(c) for c in lineage(repo)]
            flags = license_issues(candidate, manifest.policy)
        except (ValueError, httpx.HTTPError, KeyError, TypeError):
            flags = ["Could not verify lineage"]
        choices.append(
            {
                **item,
                "review": flags,
                "cards": [c.model_dump() for c in candidate.cards],
            }
        )
    return sorted(choices, key=lambda c: (bool(c["review"]), -(c["downloads"] or 0)))
