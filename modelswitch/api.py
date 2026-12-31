"""Single-project, loopback dashboard API. Writes require the local client header."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .jobs import Store, execute
from .migrate import plan
from .policy import decide
from .schema import Policy, load, parse


def create_app(root=None):
    root = Path(root or os.environ.get("MODELSWITCH_ROOT", ".")).resolve(strict=True)
    load(root)
    store = Store(root)
    pool = ThreadPoolExecutor(max_workers=1)

    @asynccontextmanager
    async def lifespan(app):
        yield
        pool.shutdown(wait=True)

    app = FastAPI(title="ModelSwitch", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )

    @app.middleware("http")
    async def local(request: Request, call_next):
        if request.method == "POST":
            home = str(request.base_url).rstrip("/")
            if (
                request.headers.get("origin", home) != home
                or request.headers.get("x-modelswitch") != "1"
            ):
                return JSONResponse(
                    {"detail": "Set X-ModelSwitch to 1 and use the local origin."}, 403
                )
        res = await call_next(request)
        res.headers["X-Frame-Options"] = "DENY"
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["Cache-Control"] = "no-store"
        return res

    def read(key):
        if key == "sample":
            file = root / "results.json"
            if file.is_file() and not file.is_symlink():
                return parse(file.read_bytes())
        else:
            try:
                return store.get(key)
            except KeyError:
                pass
        raise HTTPException(404, "Completed run not found")

    @app.get("/api/runs")
    def history():
        runs = store.history()
        if (root / "results.json").is_file():
            runs.append(
                dict(
                    id="sample",
                    status="completed",
                    started="Bundled run",
                    info="",
                    done=0,
                    total=0,
                )
            )
        return runs

    @app.post("/api/runs", status_code=202)
    def start():
        """Execute the trusted project configured at server startup."""
        if any(r["status"] in ("queued", "running") for r in store.history()):
            raise HTTPException(409, "A run is active")
        key = store.create()
        if not key:
            raise HTTPException(409, "A run is active")
        try:
            if os.getenv("MODELSWITCH_BROKER"):
                from .worker import evaluate

                evaluate.delay(key)
            else:
                pool.submit(execute, root, key)
        except Exception as e:
            store.fail(key, e)
            raise HTTPException(503, "Could not queue job") from e
        return {"id": key}

    @app.post("/api/runs/{key}/stop")
    def stop(key: str):
        if not store.stop(key):
            raise HTTPException(409, "No active job")
        return {"status": "cancelled"}

    @app.get("/api/runs/{key}")
    def results(key: str):
        report = read(key)
        return {"report": report, "decision": decide(report)}

    @app.post("/api/runs/{key}/simulate")
    def simulate(key: str, policy: Policy):
        """Try policy overrides without changing the approved configuration."""
        return decide(read(key), policy)

    @app.get("/api/runs/{key}/patch")
    def patch(key: str):
        """Preview the winning profile diff. The server never applies changes."""
        try:
            change = plan(root, read(key))
            return {
                k: change[k]
                for k in ("from", "to", "input_sha256", "output_sha256", "patch")
            }
        except ValueError as error:
            raise HTTPException(
                409, "No approved switch or evaluation is stale"
            ) from error

    ui = Path(__file__).parent / "ui"
    if ui.is_dir():
        app.mount("/", StaticFiles(directory=ui, html=True))
    else:

        @app.get("/")
        def home():
            return {
                "api": "/docs",
                "dashboard": "Build the frontend with npm run build in web/ first.",
            }

    return app
