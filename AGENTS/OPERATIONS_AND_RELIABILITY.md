# Séréndeva AI — Operations & Reliability

> How the worker is run, observed and kept healthy on Droplet B. Platform-side operations (API, DB, Redis plan, backups) are in `serendeva-platform/AGENTS/OPERATIONS_AND_RELIABILITY.md`; this document covers the AI engine only.

---

## 1. Service Level Targets (worker)

| Property | Target | How it is protected |
|---|---|---|
| A job is never lost | 100% of accepted jobs end COMPLETED or FAILED | Redis-backed queue; at-least-once delivery; stalled-job recovery |
| A job is never reported wrongly | Result matches the contract or the job fails permanently | Result validated before return |
| Worker outage is survivable | Jobs wait in the queue; nothing else in the app breaks | Queue is the buffer; handlers are re-runnable |
| Transient failures self-heal | 3 attempts with exponential backoff | Retry protocol (`SYSTEM_ARCHITECTURE.md` §5) |
| Fast recommendation | Outfit job completes in seconds on CPU | Concurrency 4, in-process FIM |
| Heavy jobs are bounded | Avatar/3D one at a time | Concurrency 1 on `avatar` and `body` |

---

## 2. Health & Readiness

| Endpoint | Meaning | Returns |
|---|---|---|
| `GET /health/` | **Liveness** — the process is up and the event loop is responsive | 200 `{status: "ok", ...}` |
| `GET /health/ready` | **Readiness** — the consumer is running and connected | 200 when consuming; **503** when `QUEUE_CONSUMER_ENABLED` is on but the consumer is not running |
| `GET /` | **Welcome page, for people** — name, version, environment, job listener on (with its queues) / down / off, uptime | 200 HTML, `Cache-Control: no-store`; not for probes (always 200 while the process is up) |

Why two: a container whose HTTP server answers but whose BullMQ workers died is *alive and useless*. Docker's `HEALTHCHECK` and any load/uptime probe should use `/health/ready`-aware logic for "can this host take work"; `/health/` for "restart if this fails".

`Dockerfile.worker` has a `HEALTHCHECK` on `/health/`. Treat repeated failure as a restart signal; treat a failing `/health/ready` as an alert (the host is up but not consuming).

> Behaviour to know: the route is mounted as `/health/` (trailing slash), and the Docker `HEALTHCHECK` calls exactly that path. Probes should use the same exact path.

---

## 3. Concurrency

From the registry (`QUEUE_CONCURRENCY`), applied per queue:

| Queue | Concurrency | Why |
|---|---|---|
| `outfit` | 4 | Cheap, CPU-light scoring; latency-sensitive (home screen) |
| `garment` | 2 | Image work; moderate CPU/RAM |
| `catalog` | 2 | Batch image processing |
| `body` | 1 | Heavy CV, bursts of memory; privacy-sensitive |
| `avatar` | 1 | Heaviest (mesh generation, rendering) |

Rules:

- Concurrency is per **queue** in one process; the total simultaneous work on the box is the sum of queues that have a handler. With every handler enabled that is up to 10 concurrent jobs on 4 vCPU / 8 GB — size the models accordingly or lower concurrency.
- Do not raise concurrency to hide slowness; measure first. Memory pressure (OOM-kill) loses *all* in-flight jobs, which then re-run from the start.
- Scale-out later = a second worker container on another droplet with the same `REDIS_URL` and `QUEUE_PREFIX`. BullMQ distributes jobs; handlers being re-runnable already makes this safe. Per-queue concurrency then applies per process.

---

## 4. Reliability Mechanics

### 4.1 At-least-once, therefore re-runnable

BullMQ will deliver a job again when its lock expires (worker crashed, event loop blocked, host rebooted). Consequences for every handler:

- **Deterministic output keys** (`.../processed.png`, `.../model.glb`) so a second run overwrites the first.
- **Commit point last.** For the avatar, `model.glb` + `thumb.webp` are written after all fallible work.
- **Safe deletes.** Deleting an already-deleted photo succeeds.
- **No counters, no appends, no "create if not exists then fail if exists".**

### 4.2 Stalled jobs & lock renewal

BullMQ renews each active job's lock periodically on the event loop. If a handler blocks the loop longer than the lock duration (default 30 s) the lock lapses, the job is declared stalled, and another worker picks it up while the first is still computing. **This is why blocking calls must go through `asyncio.to_thread`/a process pool** (`CODE_STANDARDS.md` §7).

### 4.3 Retries

Defined by the platform when it enqueues (3 attempts, exponential 5 s). The worker's job is only to classify: return a coded failure for permanent errors and the final attempt; raise for retryable ones with attempts remaining. See `SYSTEM_ARCHITECTURE.md` §5.

### 4.4 Poison messages

A malformed message or an unknown job type raises `PermanentJobError` ⇒ BullMQ `UnrecoverableError` ⇒ the job fails immediately and does not loop. Check the platform side if you see these: it means the producer sent something the contract does not allow.

### 4.5 Timeouts

Every external call has a timeout. A pipeline stage that has no natural bound gets one (`asyncio.timeout`). The platform also has a job-level timeout that marks a job `JOB_TIMEOUT` if no result arrives; the worker's timeouts should be shorter than that so the worker fails cleanly first.

### 4.6 Graceful shutdown

On SIGTERM (container stop / redeploy) the lifespan hook stops the consumer: BullMQ finishes or releases in-flight jobs; Docker's default stop grace period is 10 s; set `stop_grace_period` in the compose file to cover the longest job you expect to finish (not yet configured). Jobs cut off anyway are re-delivered after lock expiry. Because handlers are re-runnable this is a delay, never a loss.

### 4.7 Version skew

A deploy may leave API and worker on different contract versions for a while. Same major ⇒ keep working (additive fields ignored). Different major ⇒ `CONTRACT_VERSION_MISMATCH`. Deploy order for a major bump: worker accepting both (if supported) → API; otherwise a coordinated window with the queue paused.

---

## 5. Queue Behaviour When the Worker Is Down

| Time | What the user sees | What happens |
|---|---|---|
| 0 s | Request accepted (202) | Job in Redis, `ProcessingJob` = QUEUED |
| < job timeout | "Processing…" / delayed hint | Waits |
| Worker returns | Normal completion | Backlog drains in order, bounded by concurrency |
| Beyond platform timeout | `FAILED` (`JOB_TIMEOUT`) | Platform marks it; user can retry |

Verified locally on 2026-11-01: a job queued while the worker was stopped stayed `QUEUED` and completed after the worker restarted.

Note on backlog: after a long outage the worker processes a burst. Outfit jobs older than the platform timeout are already `FAILED` on the platform side; the worker may still process them — harmless (the platform ignores a result for a terminal job), but wasteful. If this becomes a cost issue, drop jobs older than a threshold at dispatch time (a platform/worker decision, not done yet).

---

## 6. Observability

Current:

- Structured logs to stdout (`shared.logger`), shipped by Docker's `json-file` driver with rotation in `docker-compose.prod.yml`.
- Today the consumer logs `consuming queue <name> (concurrency N)` at startup and the dispatcher logs `job <id> (<type>) failed: <ExceptionType>` on unexpected errors. Per-job start/finish lines with `traceId`, attempt and duration are **planned**, not built.
- `/health/` and `/health/ready`.

Planned (not built):

- Metrics endpoint or push: jobs processed/failed by type, p50/p95 duration, queue depth, active count.
- Error tracking (Sentry) with scrubbing so no payload/keys reach it.
- Alerts: `/health/ready` failing > 2 min; failure rate above threshold; queue depth growing; memory > 85%.

`traceId` from the envelope ties a worker log line to the API request that produced it; new log lines for a job should include it.

---

## 7. Cost Controls

| Cost driver | Control |
|---|---|
| Redis commands (Upstash is billed per command) | Do not poll Redis from the worker; use BullMQ's blocking connection; do not add extra Redis chatter; keep concurrency modest |
| Droplet | One CPU-only droplet at MVP; no GPU until measured need |
| Model providers (Claude, Replicate) | Spend caps and alerts on the provider side; one call per job; no unbounded retries; cache nothing user-specific |
| Image size / cold start | Heavy AI libs only in `INSTALL_AI=true` builds; install per phase |
| Egress/R2 | Process once, write deterministic keys; never re-download the same object within a job |

---

## 8. Deployment (Droplet B)

```
docker-compose.prod.yml   # worker only; no Redis (Upstash), no published ports
```

Required environment (compose refuses to start if empty): `REDIS_URL`, `QUEUE_PREFIX` (may be empty only if intentionally default), `PLATFORM_API_URL`, `INTERNAL_SERVICE_SECRET`, `R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`, plus provider keys for the enabled adapters.

Deploy procedure (manual, MVP):

1. On the droplet: pull the image or build (`docker compose -f docker-compose.prod.yml build`).
2. `docker compose -f docker-compose.prod.yml up -d` — the old container receives SIGTERM and drains.
3. Check `docker logs` for `consuming queue …` lines and a 200 from `/health/ready` (from inside the host or via `docker exec`).
4. Run a smoke job through the platform (e.g. request a daily outfit) and confirm completion.
5. Rollback = redeploy the previous image tag; queue jobs wait.

Pre-deploy: `SECURITY.md` §13 checklist; contract version compatible with the API currently deployed.

---

## 9. Runbook

| Symptom | Likely cause | Check / fix |
|---|---|---|
| Jobs stay `QUEUED` | Worker down, wrong Redis, wrong `QUEUE_PREFIX`, or the job's queue has no handler | `docker ps`; `/health/ready`; compare `REDIS_URL`/`QUEUE_PREFIX` with the API's; check the handler table in `SYSTEM_ARCHITECTURE.md` §6 |
| `/health/ready` is 503 | Consumer failed to start (Redis unreachable, bad URL) | Worker logs at startup; test Redis connectivity |
| Jobs `FAILED` with `WORKER_FAILED` | Unhandled exception 3 times, or poison message | Worker logs by `jobId` (type name logged, not data) |
| `FAILED` with `CONTRACT_VERSION_MISMATCH` | Major contract skew | Compare `CONTRACT_VERSION` on both sides; re-vendor schema or roll back the API |
| Same job processed twice | Lock expired (blocked loop, long job, host pause) | Find blocking call; move to thread; confirm output keys deterministic |
| Memory climbs / OOM-kill | Model loaded per job, large images, too much concurrency | Load models once; cap image size; lower concurrency |
| Callback 401 | Secret mismatch or clock skew > 300 s | Compare secrets; check NTP |
| R2 `AccessDenied` | Key outside allowed prefix or token mis-scoped | Check key construction; token permissions |
| Everything slow | Provider latency, CPU saturation | Timeouts firing? Check provider status and CPU |

---

## 10. Backups & State

The worker is stateless. There is nothing to back up on Droplet B: configuration lives in the env file (kept in the team's secret store, not in git), images in the registry or are rebuilt from git. The only stateful systems (PostgreSQL, Redis, R2) belong to the platform. A lost worker droplet is replaced by deploying the same compose file onto a new one.
