"""Build a self-contained, disconnected replay from actual CLI reports."""

import json
import shutil
import subprocess
from pathlib import Path

from modelswitch.migrate import plan, validate_source
from modelswitch.policy import decide
from modelswitch.schema import parse

base = Path(__file__).resolve().parents[1]
web = base / "web"
records = {}
for name, title in [("upgrade", "Quality upgrade"), ("support", "Latency review")]:
    root = base / "examples" / name
    report = parse((root / "results.json").read_bytes())
    validate_source(root, report)
    result = decide(report)
    patch = plan(root, report)["patch"] if result["status"] == "switch" else ""
    records[name] = dict(title=title, report=report, decision=result, patch=patch)
js = subprocess.check_output(
    [
        shutil.which("npx"),
        "--no-install",
        "esbuild",
        "offline.tsx",
        "--bundle",
        "--minify",
        "--legal-comments=inline",
        '--define:process.env.NODE_ENV="production"',
    ],
    cwd=web,
).decode("utf8")
css = (web / "app/style.css").read_text("utf8")
data = json.dumps(records, separators=(",", ":")).replace("<", "\\u003c")
output = base / "dist"
output.mkdir(exist_ok=True)
html = (
    """<!doctype html><html lang="en"><head><title>ModelSwitch · Offline evaluation</title><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'"><style>"""
    + css
    + "</style></head><body><div id='app'></div><script id='records' type='application/json'>"
    + data
    + "</script><script>"
    + js.replace("</script", "<\\/script")
    + "</script><script type='text/plain' id='licenses'>"
    + (base / "modelswitch/ui/THIRD_PARTY.txt")
    .read_text("utf8")
    .replace("</script", "<\\/script")
    + "</script></body></html>"
)
(output / "ModelSwitch.html").write_text(html, "utf8")
