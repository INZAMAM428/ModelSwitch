"""ModelSwitch CLI. All remote writes require a separate explicit command."""

import argparse
import json
import subprocess
from pathlib import Path

import httpx

from . import __version__
from .benchmark import measure, save
from .discovery import discover, download, lineage, scan, shortlist
from .migrate import apply, draft, plan, rollback
from .policy import decide
from .schema import load, parse


def show(value):
    print(json.dumps(value, indent=2, ensure_ascii=False))


def execute():
    parser = argparse.ArgumentParser(prog="modelswitch", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--root", type=Path, default=Path("."), help="Trusted application directory"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scan", help="Find model literals without executing source")
    q = sub.add_parser(
        "discover", help="Search Hugging Face or list installed Ollama models"
    )
    q.add_argument("query", nargs="?", default="")
    q.add_argument("--ollama", action="store_true")
    q.add_argument(
        "--review",
        action="store_true",
        help="Resolve licenses and prioritize new text models that match project policy",
    )
    sub.add_parser("licenses", help="Resolve model cards and base models").add_argument(
        "repo"
    )
    sub.add_parser("fetch", help="Fetch pinned GGUF files and verify checksums")
    sub.add_parser("eval", help="Evaluate the application workload").add_argument(
        "--out", type=Path
    )
    sub.add_parser("serve", help="Start the local dashboard and API").add_argument(
        "--port", type=int, default=8123
    )
    sub.add_parser("rollback", help="Restore a matching backup").add_argument(
        "backup", type=Path
    )
    for name, help in [
        ("score", "Recompute the decision"),
        ("plan", "Generate a patch"),
        ("apply", "Change the active model with a rollback record"),
        ("pr", "Preview or open a GitHub draft PR"),
    ]:
        p = sub.add_parser(name, help=help)
        p.add_argument("results", type=Path)
        if name != "score":
            p.add_argument("--target", help="Select another eligible candidate")
        if name == "pr":
            p.add_argument("--publish", action="store_true")
    opts = parser.parse_args()
    root = opts.root.resolve(strict=True)
    cmd = opts.cmd
    if cmd == "scan":
        return show(scan(root))
    if cmd == "licenses":
        return show(lineage(opts.repo))
    if cmd == "discover":
        if opts.review and opts.ollama:
            parser.error("Use --review for Hugging Face results only.")
        found = discover(opts.query, opts.ollama)
        return show(shortlist(load(root)[0], found) if opts.review else found)
    if cmd == "fetch":
        return download(load(root)[0])
    if cmd == "serve":
        import uvicorn

        from .api import create_app

        return uvicorn.run(create_app(root), host="127.0.0.1", port=opts.port)
    if cmd == "eval":
        report = measure(root, lambda i, n, k: print(f"{i}/{n} {k}", flush=True))
        path = opts.out or root / ".modelswitch" / (report["id"] + ".json")
        if path.exists():
            raise ValueError("Output exists. Use a new filename.")
        save(report, path)
        print("Saved", path)
        return show(decide(report))
    if cmd == "rollback":
        rollback(root, opts.backup)
        print("Restored original active profile")
        return
    report = parse(opts.results.read_bytes())
    if cmd == "score":
        show(decide(report))
    elif cmd == "plan":
        print(plan(root, report, opts.target)["patch"], end="")
    elif cmd == "apply":
        print("Rollback file:", apply(root, report, opts.target))
    elif cmd == "pr":
        print(draft(root, report, opts.target, execute=opts.publish))


def main():
    try:
        execute()
    except (
        OSError,
        ValueError,
        KeyError,
        RuntimeError,
        subprocess.SubprocessError,
        httpx.HTTPError,
    ) as exc:
        if isinstance(exc, httpx.HTTPError):
            raise SystemExit(
                f"Request failed ({type(exc).__name__}). Check endpoint, credentials and availability."
            ) from None
        raise SystemExit(f"ModelSwitch: {exc}") from None
