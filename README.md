# ModelSwitch

[![Checks](https://github.com/INZAMAM428/ModelSwitch/actions/workflows/check.yml/badge.svg)](https://github.com/INZAMAM428/ModelSwitch/actions/workflows/check.yml) · [Interactive demo](https://github.com/INZAMAM428/ModelSwitch/releases/download/v1.0.0/ModelSwitch.html) · [Installable release](https://github.com/INZAMAM428/ModelSwitch/releases/tag/v1.0.0) · [Apache 2.0](LICENSE)

**Which requests will break if you replace your language model?** ModelSwitch runs the same labeled tasks on each candidate, identifies individual regressions, checks declared licenses and resource limits, and generates a reversible change to the active model.

![ModelSwitch dashboard with the actual support routing experiment, including one refund regression and thirteen recoveries](docs/dashboard.png)

## See a real migration in one minute

Download [ModelSwitch.html](https://github.com/INZAMAM428/ModelSwitch/releases/download/v1.0.0/ModelSwitch.html) and open it locally. It contains both recorded experiments and works offline.

1. In **Quality upgrade**, select **Regressed**. The larger model misrouted a refund question that the original model got right.
2. Set **Allowed regressions** to zero. The eligibility preview changes, while the saved recommendation stays fixed.
3. Inspect **License review** and **Migration**. The patch changes one configuration value.
4. Select **Latency review**. The same workload starts on the larger model and both replacement candidates fail the quality checks.

## Results

Two separate CPU runs tested the same 32 hand-labeled support tickets on three Q4_K_M models, for **192 scored requests**. The table shows the [quality upgrade run](examples/upgrade/results.json).

| Profile | Correct | Accuracy | Median | p95 | Peak server RSS |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen 2.5 0.5B · active | 16/32 | 50.0% | 166.2 ms | 298.5 ms | 642 MiB |
| Qwen 2.5 1.5B | 28/32 | 87.5% | 329.7 ms | 501.2 ms | 1,853 MiB |
| SmolLM2 360M | 13/32 | 40.6% | 209.7 ms | 301.4 ms | 494 MiB |

**The upgrade recovered 13 tickets and lost one.** It improved accuracy by 37.5 percentage points and increased p95 latency by about 203 ms. The [second run](examples/support/results.json) kept Qwen 1.5B. Each smaller option missed at least one critical case. Both results are specific to this small synthetic workload, CPU environment and decoding setup. No local electricity prices or hosted inference rates were assumed.

## Run locally

Use Python 3.11+ and a [release wheel](https://github.com/INZAMAM428/ModelSwitch/releases/tag/v1.0.0). Download the source ZIP for the examples and run the following from its extracted directory with the wheel in that directory.

```bash
python -m pip install modelswitch_lab-1.0.0-py3-none-any.whl
modelswitch --root examples/upgrade serve
```

Visit [the dashboard](http://127.0.0.1:8123) or [interactive API docs](http://127.0.0.1:8123/docs). The bundled runs need no weights. To start new evaluations, install a compatible llama.cpp CPU server on your PATH or set `LLAMA_SERVER` to its executable. The example uses build **b13813**. The fetch command downloads about 1.9 GB from pinned Hugging Face revisions and validates SHA-256 digests.

```bash
modelswitch --root examples/upgrade fetch
modelswitch --root examples/upgrade eval --out my-run.json
modelswitch score my-run.json
modelswitch --root examples/upgrade plan my-run.json
```

### Docker stack

On Linux x86-64 or Docker Desktop with x86-64 Linux containers, the stack includes the UI, FastAPI, a Celery worker, Redis, PostgreSQL and the CPU runtime. No inference API key is required.

```bash
docker compose build api
docker compose run --rm worker modelswitch --root /project fetch
docker compose up -d
```

Open [localhost:8123](http://127.0.0.1:8123) and choose **Run benchmark**. Use `docker compose down` to stop the stack. The named volumes retain weights and history. Use a separate database for each project.

## Connect an application

```bash
modelswitch --root ./my-app scan
modelswitch discover Qwen2.5
modelswitch discover --ollama
modelswitch licenses Qwen/Qwen2.5-0.5B-Instruct-GGUF
modelswitch --root examples/upgrade discover Instruct --review
```

The scanner checks model literals without running target code. Discovery searches the public text-generation catalog or lists local Ollama models. Review mode prioritizes new candidates whose declared model lineage matches the project policy. Evaluate them on your own tasks before switching.

Start with [modelswitch.json](examples/upgrade/modelswitch.json), [tasks.jsonl](examples/upgrade/tasks.jsonl) and the [working routing app](examples/upgrade/route.py). The client reads the active profile at runtime. Adapt existing SDK calls to this interface before applying a migration. Arbitrary application source files remain untouched.

```python
from modelswitch.providers import chat

answer = chat(".", "I lost my authenticator phone. Can you help me sign in?")
```

### Review, apply and undo

Run these commands inside a trusted application directory with an evaluated manifest. Use **one** of the two paths.

```bash
modelswitch plan results.json
modelswitch apply results.json
modelswitch rollback PATH_PRINTED_BY_APPLY
```

Or use a clean Git checkout with an authenticated GitHub CLI.

```bash
modelswitch pr results.json
modelswitch pr results.json --publish
```

The first PR command previews the evidence and diff. Only `--publish` pushes a new branch and opens a draft. It uses a temporary Git worktree and does not merge changes. The local apply command records the exact old bytes and rollback refuses to overwrite subsequent edits. Changed workload or manifest hashes require a new evaluation.

## Development

```bash
python -m pip install -e ".[test]"
python -m pytest -q
cd web
npm ci
npm run build
cd ..
python tools/ui.py
python tools/offline.py
modelswitch --root examples/upgrade serve
```

The Python source installation provides the CLI and API. Build the static dashboard as above or use the release wheel. The optional `hf` extra installs PyTorch and Transformers. The `worker` extra installs PostgreSQL and Celery support.

See [the technical guide](docs/guide.md) for provider settings, costs, measurement methodology, security boundaries and API details. [Contributions](CONTRIBUTING.md) are welcome.

**Maintainer** · [INZAMAM428](https://github.com/INZAMAM428) · [Apache-2.0](LICENSE)
