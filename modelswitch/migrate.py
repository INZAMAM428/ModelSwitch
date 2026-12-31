"""Only migrate the active profile of a ModelSwitch-aware application."""

import difflib
import json
import re
import shutil
import stat
import subprocess
import tempfile
import uuid
from pathlib import Path

from .policy import decide
from .schema import digest, load, parse

CONFIG = "modelswitch.json"


def validate_source(root, report):
    m, tasks, mhash, thash = load(root)
    if (
        mhash != report["manifest_sha256"]
        or thash != report["tasks_sha256"]
        or m.model_dump() != report["manifest"]
        or [t.model_dump() for t in tasks] != report["tasks"]
    ):
        raise ValueError(
            "Stale results. The manifest or tasks changed. Evaluate again."
        )
    return m


def plan(root, report, target=None):
    m = validate_source(root, report)
    decision = decide(report)
    key = target or decision["winner"]
    candidate = next((s for s in decision["metrics"] if s["id"] == key), None)
    if not candidate or key == m.active or candidate["reasons"]:
        raise ValueError(
            "No eligible replacement selected. Keep the current configuration."
        )
    path = Path(root) / CONFIG
    if path.is_symlink():
        raise ValueError("Refusing symlinked configuration")
    old = path.read_bytes().decode("utf8")
    updated, count = re.subn(
        r'("active"\s*:\s*")' + re.escape(m.active) + '"',
        lambda x: x[1] + key + '"',
        old,
    )
    if count != 1 or parse(updated) != {**parse(old), "active": key}:
        raise ValueError("Expected one literal active key")
    if digest(old.encode()) != report["manifest_sha256"]:
        raise ValueError("Configuration changed during planning")
    diff = "".join(
        difflib.unified_diff(
            old.splitlines(True), updated.splitlines(True), "a/" + CONFIG, "b/" + CONFIG
        )
    )
    if not old.endswith("\n"):
        diff = "".join(
            s if s.endswith("\n") else s + "\n\\ No newline at end of file\n"
            for s in difflib.unified_diff(
                old.splitlines(True),
                updated.splitlines(True),
                "a/" + CONFIG,
                "b/" + CONFIG,
            )
        )
    return {
        "from": m.active,
        "to": key,
        "before": old,
        "after": updated,
        "input_sha256": report["manifest_sha256"],
        "output_sha256": digest(updated.encode()),
        "patch": diff,
        "details": candidate,
    }


def replace(path, before, after):
    if path.is_symlink() or path.read_bytes() != before:
        raise ValueError("Local edits detected. No changes made.")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(after)
    try:
        tmp.chmod(stat.S_IMODE(path.stat().st_mode))
        if path.read_bytes() != before:
            raise ValueError("Concurrent edit detected")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def apply(root, report, target=None):
    change = plan(root, report, target)
    path = Path(root) / CONFIG
    folder = path.parent / ".modelswitch"
    if folder.is_symlink():
        raise ValueError("Refusing symlinked state directory")
    folder.mkdir(exist_ok=True, mode=0o700)
    backup = folder / ("rollback-" + uuid.uuid4().hex + ".json")
    with backup.open("x", encoding="utf8") as f:
        json.dump(change, f)
    replace(path, change["before"].encode(), change["after"].encode())
    return backup


def rollback(root, backup):
    record = parse(Path(backup).read_bytes())
    before = record["before"].encode()
    after = record["after"].encode()
    if (
        digest(before) != record["input_sha256"]
        or digest(after) != record["output_sha256"]
        or parse(before) != {**parse(after), "active": record["from"]}
    ):
        raise ValueError("Bad rollback snapshot")
    replace(Path(root) / CONFIG, after, before)


def draft(root, report, target=None, remote="origin", execute=False):
    change = plan(root, report, target)
    root = Path(root).resolve()

    def git(*args, cwd=root):
        return subprocess.run(
            ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
        ).stdout.strip()

    base = git("branch", "--show-current")
    if not base or git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Use a clean, named branch")
    repo = Path(git("rev-parse", "--show-toplevel")).resolve()
    sub = root.relative_to(repo)
    title = f"Switch {change['from']} to {change['to']}"
    r = change["details"]
    body = f"""## ModelSwitch evaluation

Switch the active profile in `{sub / CONFIG}` from {change["from"]} to {change["to"]}. The measured candidate passed {len(r["passed"])}/{len(report["tasks"])} tasks. Its p95 latency was {r["p95_ms"]:.2f} ms.

- Regressions: {", ".join(r["regressions"]) or "none"}
- Recovered cases: {", ".join(r["gains"]) or "none"}
- Dataset SHA-256: {report["tasks_sha256"]}
- Objective: {report["manifest"]["policy"]["objective"]}

Check declared licenses, the target deployment and all regressions before merging. To roll back, revert the migration commit and redeploy the original profile.
"""
    if not execute:
        return body + "\n" + change["patch"]
    if remote != "origin":
        raise ValueError("Only the origin remote is supported")
    if not shutil.which("gh"):
        raise ValueError("Install GitHub CLI and authenticate first")
    url = git("remote", "get-url", "origin")
    if not re.fullmatch(r"(https://github.com/|git@github.com:)[\w.-]+/[\w.-]+", url):
        raise ValueError("Use a GitHub origin without embedded credentials")
    branch = "modelswitch/" + change["to"] + "-" + uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory() as tmp:
        checkout = Path(tmp) / "candidate"
        git("worktree", "add", "--detach", str(checkout), "HEAD")
        try:
            work = checkout / sub
            validate_source(work, report)
            replace(work / CONFIG, change["before"].encode(), change["after"].encode())
            git("add", "--", CONFIG, cwd=work)
            git("commit", "-m", title, "--", CONFIG, cwd=work)
            git("push", "origin", "HEAD:refs/heads/" + branch, cwd=work)
            return subprocess.run(
                [
                    "gh",
                    "pr",
                    "create",
                    "--draft",
                    "--head",
                    branch,
                    "--base",
                    base,
                    "--title",
                    title,
                    "--body",
                    body,
                ],
                cwd=work,
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
        finally:
            git("worktree", "remove", "--force", str(checkout))
