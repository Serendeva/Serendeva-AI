# Séréndeva AI — System Architecture

> How the AI engine is built, where it sits in the system, how a job flows through it, and the rules that keep the layers apart. Read the platform's `AGENTS/SYSTEM_ARCHITECTURE.md` for the other half of the picture.

---

## 1. Where the AI Engine Sits

Séréndeva is a **modular monolith plus one detached AI engine**. The engine is a separate repository on its own host (Droplet B). Its only neighbours are the queue, the object store and — as a fallback — one signed HTTP callback.

```
 Mobile / Web                 (never talk to the AI engine)
      │  HTTPS
      ▼
┌──────────────────────────────────────────┐
│ serendeva-platform  (Droplet A)          │
│  NestJS API  ── auth, DB, quotas, signed │
│       │          URLs, WebSocket/push    │
│       │ enqueue (BullMQ)    ▲ result      │
└───────┼─────────────────────┼────────────┘
        ▼                     │ QueueEvents (primary)
   ┌─────────────────────┐    │ POST /internal/jobs/:id/callback (fallback, HMAC)
   │ Upstash Redis       │────┘
   │ queues: garment,    │
   │ body, avatar,       │            ┌────────────────────┐
   │ outfit, catalog     │            │ Cloudflare R2      │
   └─────────┬───────────┘            │ users/ vendors/ tmp/│
             │ consume                └─────────▲──────────┘
             ▼                                  │ get / put / delete (own scoped credential)
┌──────────────────────────────────────────────┴───┐
│ serendeva-ai  (Droplet B)                         │
│  worker/  ── BullMQ consumer + pipelines + health │
│     └─ in-process call ──▶ fim/  (recommendation) │
└───────────────────────────────────────────────────┘
```

Three facts define the boundary:

1. **No client reaches the AI engine.** The apps call the core backend, which authenticates, rate-limits, validates ownership, creates the `ProcessingJob` row and enqueues. This keeps auth, quotas, idempotency and the audit trail in one place.
2. **The engine never touches the database.** Every job carries a snapshot (or an R2 pointer to one). The API is the only writer of domain tables.
3. **The engine does touch R2 — directly.** It downloads inputs and uploads outputs by object key with its own credential, scoped to `users/*`, `vendors/*`, `tmp/*`. This is deliberate: jobs outlive signed URLs, and streaming gigabytes of meshes through the API would defeat the point of a separate host.

What the two repos share: **Redis (the queue)**, **R2 (the assets)** and **the versioned contract schema**. Nothing else; neither imports the other's code.

---

## 2. Two Services, One Repo

```
serendeva-ai/
├── worker/   FastAPI app + BullMQ consumer + CV/3D pipelines   (port 8000)
├── fim/      Fashion Intelligence Model: outfit recommendation (port 8001, optional)
└── shared/   config, logger, exceptions, and the queue contract
```

| Service | Role | Runs as |
|---|---|---|
| `worker/` | Consumes jobs, runs pipelines, reports results; serves `/health` | Container `worker` (always) |
| `fim/` | Scores and ranks outfit combinations | **In-process** inside the worker at MVP (`FIM_ADAPTER=in_process`); its own container only when justified (`Dockerfile.fim`) |
| `shared/` | Foundation both import: settings base, logger, domain exceptions, contract models | A library, not a process |

`worker/` and `fim/` never import each other's internals. The single seam is `worker/adapters/fim_client/`, which reaches `fim`'s inbound port and wiring. If the FIM later runs on its own box, only that adapter changes.

> **Why a monolith with two folders?** The same reasons as the platform: a small team, one deployable, fast iteration — while the port/adapter boundaries keep the door open to extract `fim/` (or a heavy pipeline) later without touching use cases.

---

## 3. A Job's Life Inside the Worker

```
BullMQ (Redis)
   │  job.name = "outfit:recommend", job.data = full envelope, job.id = ProcessingJob.id
   ▼
worker/jobs/consumer.py        QueueConsumer          one bullmq Worker per queue that has a handler
   │  _process(job, token)
   ▼
worker/jobs/dispatcher.py      JobDispatcher.process  parse_job() → handler.handle() → build_result()/build_failure()
   │                                                  decides: return envelope │ raise to retry │ fail permanently
   ▼
worker/jobs/handlers/…         <JobType>Handler       business logic for ONE job type; talks to ports only
   │
   ▼
worker/ports/outbound/…        Protocols              ObjectStorePort, OutfitRecommenderPort, classifier, mesh, …
   ▼
worker/adapters/…              R2ObjectStore, InProcessFimRecommender, (Claude, MediaPipe, …)
```

Step by step:

1. **Consume.** The consumer starts one BullMQ `Worker` per queue that has at least one registered handler, using the platform's `REDIS_URL` and `QUEUE_PREFIX`, with the registry's concurrency. Queues without a handler are **not consumed** — their jobs wait.
2. **Parse.** `parse_job(job.name, job.data, expected_job_id=job.id)` validates the *whole envelope* against the pinned JSON Schema (`jobEnvelope`), checks the contract **major** version, checks `envelope.jobId == job.id`, validates `data` against the job type's schema, then converts to the generated Pydantic model. A malformed message cannot become valid on retry, so it fails permanently.
3. **Handle.** The handler reads typed input, calls ports (download from R2, run a model, upload outputs), and returns the generated result model.
4. **Build.** `build_result` wraps it in a result envelope (`type`, `status`, `entityId`, timestamps in UTC `Z`, `workerVersion`) and validates it again before returning — we never send the platform something its Zod schema would reject.
5. **Report.** The envelope is the BullMQ **return value**. The platform's `QueueEvents` listener picks it up and applies it through its idempotent state machine, then pushes `job:completed` over WebSocket/Expo push.
6. **Fail.** See the retry protocol in §5.

### 3.1 The Dispatcher is Transport-Agnostic

`JobDispatcher` imports no BullMQ. It takes `(job_name, job_id, data, attempts_made, max_attempts)` and returns an envelope or raises `RetryableJobError` / `PermanentJobError`. The consumer maps those onto BullMQ (`UnrecoverableError` for permanent). This is why the retry rules are unit-testable without Redis, and why a different transport (or the signed callback) could reuse them.

---

## 4. Hexagonal Layering (the one rule)

Applies identically inside `worker/` and `fim/`:

```
   inbound adapters              application                 outbound
┌────────────────────┐   ┌───────────────────────┐   ┌───────────────────────┐
│ jobs/ (queue)      │──▶│ usecases/ / handlers  │──▶│ ports/outbound/       │
│ routes/ (health,   │   │  business rules,      │   │  Protocol interfaces  │
│   debug only)      │   │  orchestration        │   └──────────▲────────────┘
└────────────────────┘   └───────────────────────┘              │ implements
                                                      ┌─────────┴────────────┐
   dependencies/  ── the ONLY place that picks and    │ adapters/            │
   wires a concrete adapter into a use case/handler   │  r2, claude, mock, … │
                                                      └──────────────────────┘
```

| From | May import | Must not import |
|---|---|---|
| `jobs/`, `routes/` | `usecases/handlers`, `dependencies/`, `shared/` | adapters directly (except wiring in `dependencies/`) |
| `usecases/`, `handlers/` | `ports/`, `schemas/`, `shared/` | any concrete adapter, FastAPI, BullMQ, boto3 |
| `ports/` | `typing`, plain value types | everything else |
| `adapters/` | `ports/` (to implement), `shared/`, third-party SDKs | `usecases/`, `routes/`, `jobs/` |
| `dependencies/` | everything it needs to wire | — |
| `shared/` | nothing from `worker/` or `fim/` | — |

Consequences you can rely on:

- Swapping an AI model (Claude → FashionCLIP → a fine-tuned model) is **one new adapter and one changed function in `dependencies/`** — nothing else moves.
- Use cases and handlers are tested with fakes; no network, no GPU.
- Business rules (confidence caps, diversity, "not enough garments") live in the use case/handler, never inside a model adapter.

### 4.1 Why Ports Speak in Plain Values

A port takes bytes and returns plain values. It does not know about HTTP, queues, envelopes or the contract. The **handler** is the translator: contract model in, port calls in the middle, contract model out. That keeps a model adapter reusable for a debug route, a handler, or a notebook.

---

## 5. Retry & Failure Protocol (what the platform expects)

The platform's `JobResultService` treats a **returned** envelope as the job's final word and a **raised** error as "ask BullMQ to retry". The dispatcher implements exactly that:

| Situation | Worker does | BullMQ | Platform ends with |
|---|---|---|---|
| Success | returns `COMPLETED` envelope | completes | `COMPLETED` |
| Coded failure, `retryable=false` | returns `FAILED` envelope with the code | completes (no retry) | `FAILED` + that code |
| Coded failure, `retryable=true`, attempts left | raises `RetryableJobError` | retries (3 attempts, 5 s → 10 s → 20 s) | — |
| Coded failure, `retryable=true`, **last attempt** | returns `FAILED` envelope with the code | completes | `FAILED` + that code |
| Unknown exception | raises `RetryableJobError("<ExceptionType> while processing <job>")` | retries | after last attempt: `WORKER_FAILED` (generic) |
| Contract **major** mismatch | returns `FAILED` / `CONTRACT_VERSION_MISMATCH`, `retryable=false` | completes | `FAILED` + that code |
| Malformed message / no handler | raises `PermanentJobError` → `UnrecoverableError` | fails at once | `WORKER_FAILED` |

Why return a coded `FAILED` on the **last** attempt instead of raising: if the worker raises on the final attempt, the platform only sees BullMQ's `failedReason` and records `WORKER_FAILED`, losing the specific code the user-facing message depends on.

Why unknown exceptions are retried: most are transient (a network blip to R2, a provider 5xx). An exception that is actually permanent should be mapped to a `JobFailedError(retryable=False)` at the point the cause is known.

---

## 6. Which Job Types Are Handled

A queue is consumed only if at least one registered handler belongs to it. This is intentional.

| Queue | Job types in the contract | Handler status |
|---|---|---|
| `outfit` | `outfit:recommend` | ✅ built (rule-based scorer, `modelVersion` `fim-rules-…`, `reasoning` from the scorer's factors) |
| `garment` | `garment:process`, `garment:generate-3d` | `garment:process`: registered, needs the model weights, first rig run pending; `garment:generate-3d`: pending |
| `body` | `body:measure` | ⏳ pending — needs R2 store + MediaPipe + body fitter |
| `avatar` | `avatar:generate`, `avatar:render-try-on` | ⏳ pending — needs R2 store + SMPL-X/mesh + try-on provider |
| `catalog` *(Stage 2)* | `catalog:process` | ⏳ pending |

**Why not return mock results to drain the queue?** A mock `garment:process` would write a fabricated category and colour into a real user's wardrobe, and a mock `body:measure` would write fabricated measurements into their profile. A job that waits is honest (`QUEUED`, "delayed"); a fabricated result is a data-integrity bug. The platform is built for the wait: the queue is the buffer when the worker is down (`OPERATIONS_AND_RELIABILITY.md` §7 on the platform side).

> Build order and per-job plans for the pending rows: `HANDLER_GUIDE.md`. Note that `avatar:generate` also carries body photos in the live photo-based flow, so it owns photo deletion; `body:measure` has a producer on the platform since 2026-11-01 (`POST /users/me/body-metrics/detect`) and no handler here yet.

> **Known platform gap (tracked in `PROGRESS.md`):** the API's `QueueEventsListener` listens to `garment`, `body`, `avatar` and `outfit` (`body` was added with platform PR #99). Results from `catalog` would not be persisted. Fix on the platform side before that handler goes live.

---

## 7. The FIM (Fashion Intelligence Model)

`fim/` ranks outfit combinations. It follows the same layering (`usecases/suggest_outfit.py`, `ports/outbound/outfit_scorer.py`, `adapters/mock|rule_based|polyvore_gnn/`).

- **Contract-facing mapping lives in the worker**, not the FIM: `OutfitRecommendHandler` turns the platform's snapshot (`garments`, `user`, `weather`, `constraints`, `recentOutfits`) into FIM inputs and the FIM's ranked combinations back into `OutfitRecommendResult`. The FIM stays free of contract types.
- **Hard rules the handler enforces** (they protect the platform): never return a garment that was not in the snapshot; honour `constraints.maxResults`; a wardrobe too small to dress (fewer than two usable garments) is a **valid empty result**, not an error; scores are converted to the backend's 0–100 `matchScore`; `reasoning` is **required** on every outfit (SRS NFR-28) and `modelVersion` is always set.
- **Today's scorer is the Phase 1 rule-based one** (`fim/adapters/rule_based/`, chosen by `SCORER_ADAPTER`) and `reasoning` is built from the factors that scored each look. Phase 2 (Polyvore GNN) and Phase 3 (custom) have no adapter yet and stop the worker at startup if selected.

---

## 8. Process Model

One container, one process (`uvicorn worker.main:app`):

- The **FastAPI** app exists to serve `/health/` (liveness) and `/health/ready` (readiness).
- On startup (the lifespan hook) it builds the `QueueConsumer` and starts the BullMQ workers **inside the same event loop** (`QUEUE_CONSUMER_ENABLED=true`).
- On shutdown it stops the consumer first: BullMQ workers finish or release in-flight jobs; anything cut off is re-delivered, which is why handlers are re-runnable.
- `/health/ready` returns **503** unless the consumer is running. A worker whose HTTP server is up but which consumes nothing is not ready.

Because everything shares one event loop, **blocking the loop is the most dangerous bug in this repo**: it freezes BullMQ lock renewal (default lock 30 s), jobs are declared stalled and re-queued, and a long job can be processed twice. All blocking work goes through `asyncio.to_thread` or a process pool.

---

## 9. Deployment Topology

| Environment | How it runs | Redis | R2 |
|---|---|---|---|
| Local dev | `docker compose up` (worker + local Redis), or `uvicorn` in a 3.12 venv | local container | a bucket you own, or none (outfit flow needs none) |
| Production (Droplet B) | `docker-compose.prod.yml`: one `worker` container, CPU-only, 4 vCPU / 8 GB limit, no published ports | **Upstash** (shared with Droplet A) | Cloudflare R2, worker's scoped credential |

Droplet B takes **no inbound application traffic** (`SECURITY.md` §6). It connects out to Upstash, R2, the model providers and (rarely) the platform callback.

MVP is **CPU-only**. GPU is a Stage-2, on-demand upgrade for 3D work — never a 24/7 GPU droplet.

---

## 10. Failure Containment

| Failure | Contained by | User-visible effect |
|---|---|---|
| Worker down / redeploying | Queue buffers jobs; handlers re-runnable | Jobs `QUEUED` ("delayed"); everything else in the app keeps working |
| Worker crashes mid-job | BullMQ stalled-job re-queue | The job reruns from the start; deterministic output keys make that safe |
| Model provider outage (Claude/Replicate) | Adapter timeout → retryable error → backoff | Job takes longer; after 3 attempts a clean `FAILED` |
| Poison message (malformed/unsupported) | `PermanentJobError` → fails at once, no retry loop | `FAILED`; no retry storm |
| Version skew (platform ahead by a major) | `CONTRACT_VERSION_MISMATCH` envelope | `FAILED` with that code; the drift alarm on the platform side |
| Result delivered twice | Platform's idempotent state machine | Nothing — duplicate is a no-op |
| Redis (Upstash) unreachable | `/health/ready` → 503; BullMQ reconnects | Jobs wait; the API stays up |

---

## 11. Decisions That Look Odd but Are Deliberate

| Decision | Reason |
|---|---|
| Worker returns the result via the BullMQ return value, not an HTTP call | Removes the worker's inbound dependency on the API being reachable; one primary channel; the platform's handler is the same either way |
| A signed callback client exists but nothing uses it | The contract reserves it as a fallback for rich intermediate side effects; it is built, tested, and ready, so adding a use is not a security design exercise |
| Unhandled queues are not consumed | See §6 — honesty over throughput |
| `JobDispatcher` has an injected clock | Deterministic tests, no sleeps |
| Failure messages are fixed strings | The platform stores and logs them; adapter exceptions carry keys and user ids |
| `generated.py` is committed | Production installs only `requirements.txt`; the generator is a dev dependency |
| Direct HTTP routes still exist behind a flag | Developers poke use cases locally; the flag is off in every deployed environment |
