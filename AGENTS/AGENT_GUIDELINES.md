# Séréndeva AI — Agent Guidelines

> Instructions for AI coding agents (Claude, Codex, Copilot, etc.) and human contributors working on **`serendeva-ai`**: the Python repository that runs the CV/3D **worker** and the **Fashion Intelligence Model (FIM)**.

---

## 1. Project Context

You are working on the **AI engine** of Séréndeva, an AI-powered digital wardrobe and fashion intelligence platform. This repository is one of two independently deployable units:

| Repo | Language | Deploys to | Owns |
|---|---|---|---|
| `serendeva-platform` | TypeScript (NestJS, Next.js, Expo) | Droplet A | API, database, auth, mobile/web apps, **the cross-repo contract** |
| **`serendeva-ai`** (this repo) | Python 3.12 | Droplet B | Image/3D/CV pipelines, outfit recommendation, the BullMQ **consumer** |

The **platform docs are the source of truth for everything that crosses the boundary** (queue names, job payloads, result envelopes, R2 key scheme). This repo's `AGENTS/` docs explain how the AI side implements its half and what it must never do. Where the two disagree on a shared name or shape, the platform's `AGENTS/CONTRACTS_AND_EVENTS.md` wins and this repo is the one with the bug.

Before writing code, read:

| Document | Location | Purpose |
|---|---|---|
| **Progress Tracker** | `PROGRESS.md` (repo root) | **Read first & keep current** — what exists vs. what is planned |
| Project Idea | `AGENTS/PROJECT_IDEA.md` | What the AI engine is for, and the phased roadmap |
| System Architecture | `AGENTS/SYSTEM_ARCHITECTURE.md` | Topology, data flow, hexagonal layering, process model |
| Contracts & Events | `AGENTS/CONTRACTS_AND_EVENTS.md` | The queue contract as the **consumer** sees it: jobs, results, retry protocol, error codes, R2 keys |
| Code Standards | `AGENTS/CODE_STANDARDS.md` | Python conventions, patterns, errors, logging |
| Security | `AGENTS/SECURITY.md` | Secrets, R2 scope, the "no database" rule, callback signing, containers |
| Data Lifecycle | `AGENTS/DATA_LIFECYCLE.md` | What the worker must delete, attest and never keep |
| Operations & Reliability | `AGENTS/OPERATIONS_AND_RELIABILITY.md` | Health, concurrency, retries, shutdown, cost, deploy |
| Tech Stack | `AGENTS/TECH_STACK.md` | Justified choices and pins |
| Folder Structure | `AGENTS/FOLDER_STRUCTURE.md` | Where each kind of file goes |
| Handler Guide | `AGENTS/HANDLER_GUIDE.md` | Order of work, shared groundwork and per-job plans for the pending handlers; known debt |
| Repository Management | `AGENTS/REPOSITORY_MANAGEMENT.md` | Branching, commits, PRs, **how to change the contract** |
| Testing & Verification | `AGENTS/TESTING_AND_VERIFICATION.md` | Unit/contract tests and the local integration rig |

Older documents in `docs/` and `architecture.md` are design history (why the repo is shaped the way it is). They stay useful, but where they disagree with `AGENTS/`, `AGENTS/` wins.

> **Boundary you must respect:** This is `serendeva-ai`. **Nothing here talks to a client, and nothing here talks to the database.** Apps call the core backend; the backend enqueues jobs; this repo consumes them and returns results over the queue. Never add a route a client could call, a database driver, or an import of platform code.

---

## 2. Critical Rules (MUST FOLLOW)

### 2.1 Architecture Rules

- **ALWAYS** keep `PROGRESS.md` current — read it before starting; tick a box only when the work is done **and verified**; add a dated changelog line.
- **NEVER** expose a client-facing HTTP API. The only routes that exist in production are `GET /health/`, `GET /health/ready` and the read-only welcome page `GET /` (`worker/routes/home.py`: name, version, environment, job-listener state, uptime; never settings values, credentials, job or user data, and nothing loaded from other sites). Direct use-case routes exist only behind `DEBUG_ROUTES_ENABLED=true` and must never be enabled in production.
- **NEVER** connect to PostgreSQL or any database. The worker holds no database credentials. Everything a job needs is in its payload or in R2 (`CONTRACTS_AND_EVENTS.md` §3.1 on the platform side).
- **NEVER** invent a queue name, job type, error code, R2 key path or envelope field. Every cross-boundary name comes from the platform registry and the pinned schema artifact in `shared/contracts/`. If one is missing, it is added to the platform first (see `REPOSITORY_MANAGEMENT.md` §6).
- **NEVER** hand-write a payload or result type that the contract already defines. Use the generated models in `shared/contracts/generated.py`. **NEVER** edit that file by hand — regenerate it (`python scripts/generate_contract_models.py`).
- **NEVER** import platform code or add the platform repo as a dependency. The two repos share a queue, a bucket and a versioned schema — nothing else.
- **ALWAYS** respect the dependency direction: `jobs/routes → usecases → ports ← adapters`. A use case imports ports and `shared/`, never a concrete adapter. Only `dependencies/` wires adapters to use cases (`SYSTEM_ARCHITECTURE.md` §4).
- **ALWAYS** reference assets by **R2 object key**, never by URL. Never persist or log a signed URL.
- **ALWAYS** make a job handler **re-runnable**: delivery is at-least-once, a stalled job is re-queued, and a result may be reported twice. Deterministic output keys, no side effect that breaks if applied twice (`OPERATIONS_AND_RELIABILITY.md` §4).
- **ALWAYS** write the final `model.glb` / `thumb.webp` of an avatar **last, after which nothing can fail** (`CONTRACTS_AND_EVENTS.md` §3.5 on the platform side).
- **NEVER** return mock output for a job type in a production code path. A job type with no real handler is **not consumed** (its queue keeps the job) — see `SYSTEM_ARCHITECTURE.md` §6.
- **NEVER** add a new top-level directory without explicit instruction.

### 2.2 Python Rules

- **ALWAYS** use type hints on every function signature (parameters and return). No bare `dict` / `list` in a public signature when a model or `TypedDict` exists.
- **NEVER** use `Any` where a real type is available; if you must, narrow it at the first opportunity and say why in a comment.
- **NEVER** use a bare `except:`; **NEVER** swallow an exception silently. Catch the narrowest type, then either handle it, map it to a domain error, or re-raise.
- **ALWAYS** raise domain exceptions from `shared/exceptions.py` in use cases and adapters. Only inbound adapters (`routes/`, `jobs/`) translate them to HTTP or to a contract error code.
- **NEVER** use mutable default arguments, module-level mutable state for per-job data, or `print()` — use `shared.logger.setup_logger(__name__)`.
- **ALWAYS** keep async code non-blocking: wrap blocking calls (boto3, OpenCV, model inference) in `asyncio.to_thread` or a process pool. A blocked event loop stops BullMQ lock renewal and every in-flight job stalls.
- **PREFER** `dataclass(frozen=True)` or Pydantic models for data, `Protocol` for ports, and small pure functions in `utils/`.

### 2.3 Security & Privacy Rules

- **NEVER** log: measurements, photos or their bytes, R2 keys (they embed user ids), signed URLs, tokens, secrets, or the raw job payload. Log `jobId`, job type, queue, durations and error *codes*.
- **NEVER** put user data, object keys or exception text from adapters into a result `error.message` — it is stored by the platform and shown in logs. Use fixed text per error code.
- **NEVER** hardcode a secret. Configuration comes from environment variables read by `shared/config.py` / `worker/config.py`; `.env` is never committed.
- **ALWAYS** delete body photos the moment inference is done and attest it with `photosDeleted: true` (`DATA_LIFECYCLE.md` §2).
- **NEVER** read or write an R2 key outside `users/`, `vendors/`, `tmp/`. The adapter enforces it; do not work around it.
- **ALWAYS** validate every inbound message against the pinned schema before acting on it; reject what does not validate, without echoing the values.
- **NEVER** use a signed callback with an empty secret.

### 2.4 Performance Rules

- **ALWAYS** respect the per-queue concurrency from the registry (garment 2, body 1, avatar 1, outfit 4, catalog 2). The MVP droplet is CPU-only; do not raise concurrency to "go faster".
- **NEVER** load a model per job. Load once at startup (or lazily once) and reuse.
- **ALWAYS** bound everything that touches the network (timeouts on R2, Claude, Replicate) — an unbounded call holds a concurrency slot forever.
- **PREFER** streaming and chunked reads for large meshes; stay under the memory limit of the container (8 GB on Droplet B).

### 2.5 Quality & Verification Rules (MUST FOLLOW)

These exist because real defects were found only by running the system: a pinned dependency version that did not exist on PyPI, a health endpoint that said "ok" while nothing consumed the queue, and configuration (queue names, secrets, callback URL) that disagreed with the other repo and would have failed silently at runtime.

**Find the cause, don't patch around it**
- **NEVER** add a shim, mock or branch to production code only to make a local shortcut work. If something does not run, find the root cause. If the cause is the environment (Python version, Docker, network), fix or explain the environment and leave the code alone.
- **NEVER** "fix" a flaky test by re-running it, adding a retry, or lengthening a sleep. Find the race and wait for the actual condition.

**Verify before you claim**
- Run the checks in `TESTING_AND_VERIFICATION.md` §2 before saying work is done: `ruff check .`, `mypy worker fim`, `python scripts/generate_contract_models.py --check` and `python -m pytest`. **On Python 3.12** — the version we deploy. The pinned dependencies do not install on other versions (for example pydantic-core has no wheel for 3.14); do not loosen pins to make a laptop work, run the checks in `python:3.12-slim` (§2 there shows the command).
- Passing unit tests prove the code they exercise. They do **not** prove the worker talks to the platform. For anything that touches the queue protocol, run the integration rig (`TESTING_AND_VERIFICATION.md` §4) against a real Redis and the real API.
- If you did not run something (real R2, the platform callback, retries on real Redis, a real model), say so in the PR under **Not verified**. **NEVER** imply a check you did not do.
- A new test must be seen to **fail without the change**. A test that cannot fail is documentation.

**Tests**
- Wait for conditions, never for time. Use fake clocks and injected dependencies (`JobDispatcher` takes a `clock`).
- Assert observable behaviour (the returned envelope, the raised error type), not internals.
- Every handler ships tests for: success, each coded failure, a retryable failure on and before the last attempt, and a malformed message.

**Size and scope**
- A PR is **at most 2000 changed lines**, generated files (`generated.py`, `platform.schema.json`) excluded. Split by layer.
- Do what was asked. No drive-by refactors; a new feature does not hide in a rename.

**Standards self-check before every commit**
- [ ] type hints on every signature; no bare `except`; no `print`
- [ ] no secret, key, measurement or photo in logs or in an error message
- [ ] contract names/shapes come from `shared/contracts`; `generated.py` untouched or regenerated, and `--check` passes
- [ ] use case imports no concrete adapter; wiring only in `dependencies/`
- [ ] blocking work is off the event loop
- [ ] tests added and seen failing without the change; no sleeps
- [ ] `git add` explicit paths only; Conventional Commit; no `.env`
- [ ] docs and `PROGRESS.md` updated; PR lists **Verified** / **Not verified**

**Working with dependencies**
- Do not add a dependency, and above all a heavy one (torch, open3d, mediapipe), without asking. State the image-size and RAM cost in the PR. Pin exact versions and confirm the version exists on PyPI **for Python 3.12** before pinning.
- Heavy AI dependencies live in `requirements-ai.txt` and are installed per phase; the consumer, storage and contract dependencies are in `requirements.txt`.

**Using agents and subagents**
- Delegate only large, independent work; do small and medium tasks inline. Never cut verification to save tokens.

---

## 3. Code Generation Patterns

### 3.1 When Adding a Handler for a Job Type

The job type already exists in the contract (otherwise start at `REPOSITORY_MANAGEMENT.md` §6). Then:

1. **Port first.** If the handler needs a new capability (a classifier, a mesh generator, an object store), add a `Protocol` in `worker/ports/outbound/`. Keep it in terms of bytes and plain values — no HTTP, no contract types leaking into the model boundary.
2. **Adapter.** Implement it in `worker/adapters/<name>/` (a real one) and, for tests, a fake. Real adapters wrap blocking libraries in `asyncio.to_thread`.
3. **Handler.** Add `worker/jobs/handlers/<job_type_snake>.py` with a class that has `job_type` (the exact BullMQ name) and `async def handle(self, job: ParsedJob) -> BaseModel | dict`. Read the typed input from `job.data`; return the generated `*Result` model. Raise `JobFailedError(code, message, retryable=…)` for a failure the platform should see with a contract code.
4. **Wire.** Add the handler in `worker/dependencies/queue.py` (`get_job_handlers`). That alone makes the consumer start that job's queue.
5. **Tests.** Handler unit tests with fakes (see §2.5), plus run the integration rig for that job type.
6. **Docs.** Remove the job type from "pending" in `PROGRESS.md` and `docs/09-bullmq-contracts.md`.

```python
# worker/jobs/handlers/garment_process.py (shape, not a finished handler)
class GarmentProcessHandler:
    job_type = "garment:process"

    def __init__(self, store: ObjectStorePort, classifier: ClothingClassifierPort) -> None:
        self._store, self._classifier = store, classifier

    async def handle(self, job: ParsedJob) -> GarmentProcessResult:
        original = await self._store.get_bytes(job.data.original_image_key)  # ImageDownloadError -> INPUT_ASSET_MISSING
        ...
        return GarmentProcessResult.model_validate({...})
```

### 3.2 When Adding an Outbound Port + Adapter

1. `worker/ports/outbound/<thing>.py` — a `Protocol` with a docstring stating inputs, outputs and which errors it raises.
2. `worker/adapters/<provider>/<provider>_<thing>.py` — the implementation; raises only `shared.exceptions` types.
3. `worker/adapters/mock/mock_<thing>.py` — deterministic fake for tests (never wired in production).
4. `worker/dependencies/<thing>.py` — selects the adapter from a setting (`CLASSIFIER_ADAPTER`, …).

### 3.3 When Changing a Job Contract

You do not, from this repo. See `REPOSITORY_MANAGEMENT.md` §6.3: the platform changes `packages/types/contracts.ts` and bumps `CONTRACT_VERSION`; you vendor the new `contracts.schema.json`, update `source.json`, regenerate, and adapt the handler.

### 3.4 When Adding an External API Integration (Claude, Replicate, …)

1. Dedicated adapter class behind a port; the key comes from settings.
2. A hard timeout and a bounded number of retries inside the adapter for transport errors only. Do not retry on a quota or content error.
3. Never put the provider's raw response or any prompt containing user data in logs.
4. Map provider failures to a domain exception; classify as retryable or not.

---

## 4. Naming Conventions Quick Reference

| Element | Convention | Example |
|---|---|---|
| Modules / files | `snake_case.py` | `outfit_recommend.py` |
| Classes | `PascalCase` | `JobDispatcher` |
| Functions / methods / variables | `snake_case` | `parse_job` |
| Constants / env vars | `SCREAMING_SNAKE_CASE` | `QUEUE_PREFIX` |
| Ports | `PascalCase` + `Port` | `ObjectStorePort` |
| Handlers | `PascalCase` + `Handler` | `OutfitRecommendHandler` |
| Pydantic models | `PascalCase` (generated ones mirror the contract names) | `OutfitRecommendResult` |
| Booleans | `is_/has_/can_/should_` | `is_last_attempt` |
| Tests | `tests/<area>/test_<subject>.py`, `test_<behaviour>` | `test_unexpected_error_is_retried_…` |
| Job types, queues, error codes | exactly as in the contract | `garment:process`, `garment`, `INPUT_ASSET_MISSING` |
| Commit scopes | area | `feat(worker): …`, `fix(contracts): …` |

---

## 5. Common Mistakes to Avoid

### ❌ DON'T: Add a route so a client can call the AI engine

```python
# BAD — a client path that bypasses the core backend (and its auth, quotas, idempotency)
@router.post("/scan-body")
async def scan_body(request: BodyScanRequest): ...
```

### ✅ DO: Consume the job the backend enqueues

```python
# GOOD — registered in dependencies/queue.py; the consumer calls it with a validated job
class BodyMeasureHandler:
    job_type = "body:measure"
    async def handle(self, job: ParsedJob) -> BodyMeasureResult: ...
```

### ❌ DON'T: Return fake data to "make the queue drain"

```python
# BAD — writes a made-up classification into a real user's wardrobe
return {"category": "TOP", "primaryColor": "#000000", ...}
```

### ✅ DO: Leave the job in the queue until a real handler exists

An unhandled job type is not consumed; the platform shows it `QUEUED` (the queue is the buffer, `OPERATIONS_AND_RELIABILITY.md` §7 on the platform side).

### ❌ DON'T: Echo user data into an error

```python
raise JobFailedError("INPUT_ASSET_MISSING", f"missing {job.data.original_image_key}")   # key embeds the user id
```

### ✅ DO: Use fixed text

```python
raise JobFailedError("INPUT_ASSET_MISSING", "An input asset could not be read", retryable=False)
```

### ❌ DON'T: Block the event loop

```python
mesh = open3d.io.read_triangle_mesh(path)        # CPU/IO bound, freezes lock renewal
```

### ✅ DO: Push it to a thread

```python
mesh = await asyncio.to_thread(open3d.io.read_triangle_mesh, path)
```

### ❌ DON'T: Loosen a pin to get tests running on your Python

Run the suite in the deploy image instead (`TESTING_AND_VERIFICATION.md` §2).

---

## 6. Message & Result Format

A queue message is the **whole envelope** in `job.data`; the BullMQ job *name* is the job type. A result is returned as the BullMQ return value.

```jsonc
// in (BullMQ job.name = "outfit:recommend")
{ "contractVersion": "1.2.0", "jobId": "…", "traceId": "…", "userId": "usr_…",
  "enqueuedAt": "2026-…Z", "data": { /* per job type */ } }

// out — COMPLETED
{ "contractVersion": "1.2.0", "jobId": "…", "type": "outfit:recommend", "status": "COMPLETED",
  "entityId": null, "result": { /* per job type */ }, "error": null,
  "startedAt": "…Z", "finishedAt": "…Z", "workerVersion": "serendeva-ai@0.1.0" }

// out — FAILED (final, no BullMQ retry)
{ …, "status": "FAILED", "result": null,
  "error": { "code": "LANDMARKS_NOT_FOUND", "message": "No body landmarks were found", "retryable": false } }
```

Build both with `build_result` / `build_failure` (`shared/contracts/jobs.py`); they validate before returning. Never assemble an envelope by hand.

---

## 7. Environment Variables

The worker has its own `.env` (copy `.env.example`, never commit it). The names that must match the platform are marked.

```env
# Server (health probes only)
APP_ENV=development
PORT=8000
DEBUG_ROUTES_ENABLED=false           # development only

# Queue — MUST match the API's Redis, database index and QUEUE_PREFIX
REDIS_URL=redis://localhost:6379/0
QUEUE_PREFIX=                        # empty = BullMQ default "bull"
QUEUE_CONSUMER_ENABLED=true

# Callback to the core backend (fallback channel only)
PLATFORM_API_URL=http://localhost:3001
INTERNAL_SERVICE_SECRET=…            # MUST equal the API's INTERNAL_SERVICE_SECRET

# Cloudflare R2 — the worker's own, prefix-scoped credential
R2_ENDPOINT_URL=https://<account>.r2.cloudflarestorage.com
R2_ACCESS_KEY_ID=…
R2_SECRET_ACCESS_KEY=…
R2_BUCKET_NAME=serendeva-assets      # one bucket: MUST be the platform's. With the split: the worker's OWN bucket
# Optional read-only assets bucket (platform repo: docs/decisions/worker-bucket.md); empty = one bucket
R2_ASSETS_BUCKET_NAME=
R2_ASSETS_ACCESS_KEY_ID=…            # read-only, and different from R2_ACCESS_KEY_ID
R2_ASSETS_SECRET_ACCESS_KEY=…

# Providers and adapter selection
ANTHROPIC_API_KEY=…                  # reserved, nothing calls it (no paid API)
REPLICATE_API_TOKEN=…                # reserved, nothing calls it (no paid API)
FIM_ADAPTER=in_process               # in_process | http (http has no adapter yet)
CLASSIFIER_ADAPTER=fashionclip       # local; the only adapter that exists; read when the garment:process handler is wired
BACKGROUND_REMOVER_ADAPTER=birefnet  # birefnet (decision 0003, ~3.5 GB) | u2netp (small fallback)
SCORER_ADAPTER=rule                  # rule | mock (polyvore, custom: no adapter yet, stop startup)

# Local model files (TECH_STACK.md §3.2)
MODEL_WEIGHTS_DIR=/opt/serendeva/weights   # <dir>/<model>/<version>/<file>; read-only mount in containers
MODEL_WEIGHTS_SOURCE=                # Docker Compose only: host folder or volume mounted there (default: named volume)
```

Queue **names** are not configuration: they are fixed by the contract.

---

## 8. PR Checklist for Agents

Before considering any change complete:

- [ ] Types are explicit; no bare `except`; no `print`
- [ ] Inbound messages are validated against the pinned schema (use `parse_job`)
- [ ] Results are built with `build_result` / `build_failure`
- [ ] No sensitive data in logs or error messages
- [ ] Blocking work is off the event loop; every network call has a timeout
- [ ] The handler is re-runnable and idempotent
- [ ] Body photos deleted and `photosDeleted` attested (where applicable)
- [ ] `generated.py` regenerated, not edited; `--check` passes
- [ ] Tests written, seen failing without the change, no sleeps
- [ ] Ran the suite on **Python 3.12** (container), and the integration rig if the queue protocol was touched
- [ ] `docs/09-bullmq-contracts.md`, `PROGRESS.md` and any `AGENTS/*.md` you changed are updated
- [ ] PR ≤ 2000 changed lines (generated files excluded); **Verified** / **Not verified** written in the PR

---

## 9. When You're Unsure

1. **Check the contract** — platform `AGENTS/CONTRACTS_AND_EVENTS.md`, then `shared/contracts/platform.schema.json`.
2. **Check the architecture** — `AGENTS/SYSTEM_ARCHITECTURE.md`, then `architecture.md` for history.
3. **Look at the existing handler** — `worker/jobs/handlers/outfit_recommend.py` is the reference implementation.
4. **Ask the user** — never guess business logic or contract shape.
5. **Prefer simplicity** — YAGNI over premature abstraction.
6. **Say what you did not verify.**
