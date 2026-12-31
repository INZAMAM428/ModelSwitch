"""Recalculate scores from paired answers. Missing evidence never becomes a zero."""

import math

from .benchmark import matches
from .schema import Manifest, Task


def license_issues(p, policy):
    cards = {c.repo: c for c in p.cards}
    if not cards:
        return ["Missing model license evidence"]
    reasons = []
    seen = set()

    def visit(repo, stack):
        if repo in stack:
            reasons.append("Cyclic lineage: " + repo)
            return
        if repo in seen:
            return
        seen.add(repo)
        card = cards.get(repo)
        if not card or not card.license:
            reasons.append("License unknown: " + repo)
        elif card.license.lower() not in {
            lic.lower() for lic in policy.allowed_licenses
        }:
            reasons.append(f"Review {card.license}: {repo}")
        if card:
            for b in card.bases:
                visit(b, stack | {repo})

    visit(p.cards[0].repo, set())
    if cards.keys() - seen:
        reasons.append("Unlinked model cards")
    return reasons


def summary(report):
    m = Manifest.model_validate(report["manifest"])
    tasks = [Task.model_validate(x) for x in report["tasks"]]
    if report["format"] != 1 or not tasks or len({t.id for t in tasks}) != len(tasks):
        raise ValueError("Invalid evaluation suite")
    metrics = []
    for p, run in zip(m.profiles, report["runs"], strict=True):
        if p.id != run["id"]:
            raise ValueError("Mismatched profile")
        passed = []
        times = []
        cost = 0 if p.rates else None
        for t, row in zip(tasks, run["rows"], strict=True):
            good = matches(t, row["answer"])
            if t.id != row["task"] or good is not row["correct"]:
                raise ValueError("Trial failed validation")
            if good:
                passed.append(t.id)
            ms = row["ms"]
            if type(ms) not in (float, int) or not math.isfinite(ms) or ms < 0:
                raise ValueError("Invalid latency")
            times.append(ms)
            a, b = row["input"], row["output"]
            if any(i is not None and (type(i) != int or i < 0) for i in [a, b]):
                raise ValueError("Invalid usage")
            if None in (a, b):
                cost = None
            if cost is not None:
                cost += a * p.rates.input + b * p.rates.output
        times.sort()
        mem = run["memory_mib"]
        if mem is not None and (
            type(mem) not in [float, int] or not math.isfinite(mem) or mem <= 0
        ):
            raise ValueError("Invalid memory")
        metrics.append(
            dict(
                id=p.id,
                passed=passed,
                accuracy=len(passed) * 100 / len(tasks),
                p50_ms=times[math.ceil(0.5 * len(times)) - 1],
                p95_ms=times[math.ceil(0.95 * len(times)) - 1],
                memory_mib=mem,
                cost_per_request=None if cost is None else cost / (1e6 * len(tasks)),
                license_issues=license_issues(p, m.policy),
            )
        )
    return metrics


def decide(report, override=None):
    m = Manifest.model_validate(report["manifest"])
    pol = override or m.policy
    rows = summary(report)
    current = next(r for r in rows if r["id"] == m.active)
    critical = {t["id"] for t in report["tasks"] if t["critical"]}
    for r in rows:
        r["monthly_usd"] = (
            r["cost_per_request"] * pol.monthly_requests
            if r["cost_per_request"] is not None
            else None
        )
        r["loss_pp"] = current["accuracy"] - r["accuracy"]
        r["regressions"] = [k for k in current["passed"] if k not in r["passed"]]
        r["gains"] = [k for k in r["passed"] if k not in current["passed"]]
        r["critical_misses"] = sorted(critical - set(r["passed"]))
        r["license_issues"] = license_issues(m.profile(r["id"]), pol)
        reasons = list(r["license_issues"])
        if r["loss_pp"] > pol.max_loss_pp + 1e-9:
            reasons.append("Accuracy loss exceeds limit")
        if len(r["regressions"]) > pol.max_regressions:
            reasons.append("Too many regressions")
        if pol.block_critical and r["critical_misses"]:
            reasons.append("Critical task failed")
        for k, limit, title in [
            ("monthly_usd", pol.max_monthly_usd, "Cost"),
            ("p95_ms", pol.max_p95_ms, "Latency"),
            ("memory_mib", pol.memory_mib, "Memory"),
        ]:
            if (limit is not None or pol.objective == k) and r[k] is None:
                reasons.append(title + " unavailable")
            elif limit is not None and r[k] > limit:
                reasons.append(title + " exceeds limit")
        r["reasons"] = reasons
    key = pol.objective

    def rank(r):
        return (
            (-1 if key == "accuracy" else 1) * r[key],
            -r["accuracy"],
            r["p95_ms"],
            r["id"] != m.active,
            r["id"],
        )

    eligible = sorted([r for r in rows if not r["reasons"]], key=rank)
    winner = eligible[0]["id"] if eligible else None
    return {
        "winner": winner,
        "status": "review"
        if not winner
        else "keep"
        if winner == m.active
        else "switch",
        "metrics": rows,
        "policy": pol.model_dump(),
    }
