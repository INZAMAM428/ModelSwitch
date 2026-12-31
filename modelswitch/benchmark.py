"""Run the same ordered dataset on one warm model at a time."""

import json
import platform
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .providers import memory_sampler, session
from .schema import load, parse


def matches(t, answer):
    if not isinstance(answer, str):
        raise ValueError("No text returned")
    if t.matcher == "json":
        try:
            return json.dumps(parse(answer), sort_keys=True) == json.dumps(
                parse(t.expected), sort_keys=True
            )
        except (ValueError, RecursionError):
            return False
    norm = lambda x: " ".join(x.casefold().split())
    return (
        norm(t.expected) in norm(answer)
        if t.matcher == "contains"
        else norm(answer) == norm(t.expected)
    )


def measure(root, notify=lambda done, total, model: None, provider=session):
    m, tasks, mhash, thash = load(root)
    report = {
        "format": 1,
        "version": __version__,
        "id": uuid.uuid4().hex,
        "started": datetime.now(UTC).isoformat(timespec="seconds"),
        "platform": platform.system() + " " + platform.machine(),
        "manifest_sha256": mhash,
        "tasks_sha256": thash,
        "manifest": m.model_dump(),
        "tasks": [t.model_dump() for t in tasks],
        "runs": [],
    }
    total = len(m.profiles) * len(tasks)
    done = 0
    for p in m.profiles:
        rows = []
        notify(done, total, p.id)
        with provider(p, m) as ask, memory_sampler(getattr(ask, "pid", None)) as peak:
            # One uniform warm-up, outside the score and timings.
            ask("Warm up. Reply with one word.")
            for t in tasks:
                start = time.perf_counter_ns()
                answer, n_in, n_out = ask(t.prompt)
                ms = round((time.perf_counter_ns() - start) / 1e6, 3)
                rows.append(
                    {
                        "task": t.id,
                        "answer": answer,
                        "correct": matches(t, answer),
                        "ms": ms,
                        "input": n_in,
                        "output": n_out,
                    }
                )
                done += 1
                notify(done, total, p.id)
        report["runs"].append(
            {
                "id": p.id,
                "memory_mib": round(peak[0] / 1048576, 2) if peak[0] else None,
                "rows": rows,
            }
        )
    report["finished"] = datetime.now(UTC).isoformat(timespec="seconds")
    return report


def save(report, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf8")
