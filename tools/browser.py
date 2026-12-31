"""Run against an installed dashboard plus the standalone replay."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]


def check(p, offline):
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.set_default_timeout(12000)
    p.goto(
        (root / "dist/ModelSwitch.html").as_uri()
        if offline
        else "http://127.0.0.1:8123"
    )
    p.wait_for_selector("table")
    assert "Switch to Qwen" in p.inner_text(".hero")
    p.click(".callout")
    assert p.locator("tbody tr").count() == 1 and "ticket-09" in p.inner_text("tbody")
    p.get_by_text("License review", exact=True).click()
    assert p.locator("a.card").count() == 9
    p.get_by_text("Migration", exact=True).click()
    with p.expect_download() as d:
        p.get_by_text("Download patch").click()
    assert '+  "active": "qwen-1-5b"' in d.value.path().read_text()
    p.get_by_text("Overview", exact=True).click()
    p.locator("input[type=range]").last.focus()
    p.keyboard.press("Home")
    assert "Too many regressions" in p.inner_text(".detail")
    p.get_by_text("Reset", exact=True).click()
    assert "All policy checks pass" in p.inner_text(".detail")
    with p.expect_download() as d:
        p.get_by_text("Export JSON").click()
    assert len(json.loads(d.value.path().read_text())["tasks"]) == 32
    if offline:
        p.select_option("[aria-label=Evaluation]", "support")
        p.get_by_text("Keep Qwen", exact=False).wait_for()
    p.set_viewport_size({"width": 390, "height": 844})
    assert p.evaluate("document.body.scrollWidth") <= 390
    assert not errors, errors
    print("Passed offline" if offline else "Passed live")


if __name__ == "__main__":
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "modelswitch",
            "--root",
            str(root / "examples/upgrade"),
            "serve",
        ]
    )
    try:
        for _ in range(120):
            if proc.poll() != None:
                raise RuntimeError("Server exited early")
            try:
                if httpx.get(
                    "http://127.0.0.1:8123/api/runs", trust_env=False
                ).is_success:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.15)
        with sync_playwright() as pw:
            b = pw.chromium.launch(
                executable_path=os.getenv("CHROME_BIN"), args=["--disable-gpu"]
            )
            for offline in [True, False]:
                p = b.new_page(
                    viewport={"width": 1360, "height": 1160}, offline=offline
                )
                check(p, offline)
                p.close()
            b.close()
    finally:
        proc.terminate()
        proc.wait()
