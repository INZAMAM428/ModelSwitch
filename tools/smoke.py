"""Exercise the real Compose stack, including CPU generation and persistence."""

import json
import sys
import time
import urllib.request


def request(path="", post=False):
    req = urllib.request.Request(
        "http://127.0.0.1:8123/api/runs" + path,
        headers={"X-ModelSwitch": "1"},
        method="POST" if post else "GET",
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


for _ in range(45):
    try:
        history = request()
        break
    except OSError:
        time.sleep(2)
else:
    raise RuntimeError("Server unavailable")
if "--persisted" in sys.argv:
    assert any(row["status"] == "completed" and row["total"] == 96 for row in history)
    print("Database result survived API restart")
else:
    key = request(post=True)["id"]
    for _ in range(160):
        row = next(r for r in request() if r["id"] == key)
        if row["status"] == "completed":
            break
        if row["status"] in ("failed", "cancelled"):
            raise RuntimeError(row)
        time.sleep(3)
    else:
        raise RuntimeError("Timed out")
    data = request("/" + key)
    assert row["done"] == row["total"] == 96 and len(data["decision"]["metrics"]) == 3
    print("96 inferences completed through PostgreSQL, Celery and Redis")
