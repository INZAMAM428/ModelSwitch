# ModelSwitch technical guide

## Flow

```mermaid
flowchart TD
  M["Trusted profile manifest"] --> E["Run paired tasks"]
  T["Labeled JSONL workload"] --> E
  E --> R["Record answers, timings and token counts"]
  R --> D{"Which profiles meet policy?"}
  L["Declared license lineage"] --> D
  D -->|"None"| H["Request human review"]
  D -->|"Active ranks first"| K["Keep active profile"]
  D -->|"Replacement ranks first"| P["Check source hashes and generate patch"]
  P --> A["Apply locally with backup"]
  P --> B["Preview or publish draft PR"]
  A --> U["Restore if unchanged"]
```

## Application contract

Keep modelswitch.json and tasks.jsonl in one trusted directory. Start from the two example apps. A task needs a unique lowercase id, prompt and expected string. Optional fields are group, critical and matcher. The three matchers are exact after case and whitespace normalization, contains after the same normalization, and json for strict parsed JSON comparison with sorted object keys. For json, encode the expected JSON as a string. Duplicate keys are rejected. The expected answer, group and critical flag stay in the evaluator.

The manifest sets active, profiles, system, max_tokens, optional labels and policy. Only the managed llama.cpp adapter enforces a grammar from labels. For mixed-provider experiments omit labels and give all providers the same answer instructions. Keep examples representative of your application and reserve a separate holdout before making deployment decisions.

| Provider | Settings | Behavior |
| --- | --- | --- |
| llama.cpp | GGUF filename in model, sha256 and pinned cards | Starts one CPU server on a temporary loopback port per profile. Reads verified weights from MODELSWITCH_WEIGHTS or ~/.cache/modelswitch. |
| ollama | Installed tag in model, optional url | Calls /api/chat on the native endpoint, default http://127.0.0.1:11434. Use a local tag for private workloads. |
| openai | Chat Completions model identifier, url ending in /v1, optional key_env | Sends temperature 0 and max_tokens. Set key_env to the name of an environment variable. Only compatible providers are supported. |
| transformers | Hub ID in model and matching pinned first card | Loads safetensors and a tokenizer with a chat template. Uses CPU PyTorch, greedy generation and disables remote code. |

A candidate profile for an installed Ollama tag can start with the following fields.

```json
{
  "id": "local-candidate",
  "provider": "ollama",
  "model": "qwen2.5:0.5b",
  "cards": []
}
```

This profile can be evaluated, but it remains blocked until license evidence is supplied. Use `modelswitch licenses OWNER/MODEL` to retrieve pinned metadata for the model and declared parents. Review the exact artifact, tags, restrictions and model terms. Paste the reviewed array under cards. Follow the same process for custom profiles. Entries are user-declared snapshots. A passing check verifies that the supplied graph matches the allowlist. It cannot prove that all upstream artifacts were declared, verify a provider's proprietary terms or provide legal clearance. Empty, unlinked, cyclic, missing and unapproved evidence blocks an automatic recommendation. Missing dataset rights and usage restrictions require separate review.

The scanner supports Python keyword arguments, common assignments, from_pretrained calls and a limited set of static JS, TS and configuration literals. It does not evaluate dynamic imports, environment variables or arbitrary code. Treat hits as leads. The discover command is a shortlist based on search, popularity and optional license review. It does not predict task quality.

## Measuring a candidate

The included synthetic benchmark is a single-turn four-way routing task. Both recorded runs use the same ordered workload, authored labels and Q4_K_M files. Each profile gets one unscored warm-up. The CPU server used llama.cpp b13813, four threads, one slot, 4,096 tokens of context, seed 42 and temperature zero. The label grammar restricts possible responses to the four queue names. All three profiles completed both evaluations. The raw responses, token usage, software version, platform, parameters, model revision IDs and input digests are in each results.json.

- Accuracy is the number of accepted responses divided by task count. A regression is a previously correct answer that fails under the candidate. A recovery is the opposite. Critical blocking applies to every failed critical task, including failures already present in the baseline.
- Median and p95 use nearest ranks. Timing covers the generation request through the complete response. Loading, warm-up and scoring are excluded. Peak memory samples the managed server process RSS every 25 ms from warm-up through the last response. It is neither total machine memory nor a GPU measure. Other adapters report memory as unknown.
- To enable cost estimates, provide rates with input and output USD prices per million tokens. Multiply each observed token count by its matching price, sum, divide by a million and the number of requests, then multiply by policy.monthly_requests. Missing rates or usage keep cost unknown. Caching discounts, electricity and hosting overhead are excluded.
- The policy filters by max_loss_pp, max_regressions, block_critical, allowed_licenses and optional max_p95_ms, memory_mib and max_monthly_usd ceilings. Missing required values block eligibility. The objective is one of accuracy, p95_ms, memory_mib and monthly_usd. Break ties by accuracy, latency, active status and ID. A failed request aborts the evaluation. No partial winner is produced.
- Run order, hardware, system load, quantization, decoding and small samples affect results. This example measures ticket classification. It provides no general ranking for chat, coding, reasoning or other applications.

## Local API and persistence

The API serves one trusted project. Open /docs for the generated OpenAPI documentation. Use the same browser origin and send the X-ModelSwitch header with value 1 for POST requests. No API route applies a patch, runs a shell or publishes a PR.

| Method | Route | Result |
| --- | --- | --- |
| GET | /api/runs | Recent jobs and the bundled results.json if present |
| POST | /api/runs | Queue the configured workload |
| GET | /api/runs/{id} | Completed evaluation and decision |
| POST | /api/runs/{id}/stop | Cancel between requests |
| POST | /api/runs/{id}/simulate | Evaluate a full policy JSON body without writing it |
| GET | /api/runs/{id}/patch | Preview an approved replacement for unchanged inputs |

Local mode uses .modelswitch/jobs.db and one background thread. Compose uses a PostgreSQL volume, a Redis broker and a Celery worker. An exclusive database index prevents concurrent active runs. Workers check cancellation between requests. If a worker is interrupted, stop the abandoned job from the dashboard before retrying. Use a separate project database and broker for each deployment.

Keep the API on loopback. The Compose credentials are local development defaults and there is no multi-user authentication. Never point the runner at an untrusted directory. Weights are verified against the digest you supply. Protect the source of those digests. Remote inference sends prompts to the configured provider. Exported reports include prompts, expected answers, model responses, settings and endpoint URLs. Scrub sensitive data before sharing. Do not put secrets in URLs, model IDs, prompts or the manifest.

## Applying a migration

The CLI recomputes the decision from raw answers, checks the exact manifest and task bytes, and changes only the literal active value. Treat reports as trusted inputs. Digests detect changes and do not authenticate who created the evidence. A new provider may require additional deployment credentials or target-specific code changes outside the shared client.

The default patch targets the winner. The --target option explicitly selects another eligible replacement. Run the local apply command on a clean copy. Rollback verifies the post-switch bytes before restoring the original configuration. The draft PR path requires a clean tracked tree, a named branch with a corresponding GitHub branch, an origin remote on github.com, push permission, a configured Git identity and authenticated gh CLI. Review the preview before publishing. If PR creation fails after push, the migration branch can remain on the remote. A merged PR is reversed through Git.

The project license applies to ModelSwitch code. Runtime binaries, UI dependencies and external model weights retain their own terms. The packaged UI includes frontend license notices.
