# PROGRESS — serendeva-ai

> Living tracker. **Read before starting; update when you finish.** Tick a box only when the work is done **and verified** (say how in the changelog). `AGENTS/` describes the intended design; this file says where reality is.

Contract pinned: **1.2.0** · Target runtime: **Python 3.12** · Branch with the current work: `feature/SEV-0-platform-contract-alignment` (local, not pushed)

---

## 1. Foundation

- [x] Modular monolith layout: `worker/`, `fim/`, `shared/`
- [x] Hexagonal layering (ports / adapters / usecases / dependencies)
- [x] Settings (`shared/config.py`, `worker/config.py`), logger, domain exceptions
- [x] `.gitignore`, `.dockerignore`
- [x] `Dockerfile.worker`, `Dockerfile.fim`, `docker-compose.yml` (dev), `docker-compose.prod.yml` (Droplet B)
- [x] `.env.example` rewritten for the queue architecture
- [x] Client-facing UI removed; production surface is health only; debug routes behind `DEBUG_ROUTES_ENABLED`
- [x] `AGENTS/` documentation set, `CLAUDE.md`, `AGENTS.md`, `PROGRESS.md`
- [ ] CI pipeline (tests on 3.12, contract `--check`, image build)
- [ ] Lint / type-check configuration (`ruff`, `mypy`)
- [ ] Structured (JSON) logging with `traceId` on every job line

## 2. Contract & Queue

- [x] Platform schema vendored byte-for-byte; provenance in `source.json`
- [x] Pydantic models generated for all envelopes and all 7 job types (`generated.py`)
- [x] Table-driven registry (`JOB_SPECS`) with a test against the artifact
- [x] `parse_job`, `build_result`, `build_failure`, `parse_result`
- [x] Dispatcher with the retry/failure protocol (unit tested)
- [x] BullMQ consumer: one worker per queue that has a handler; registry concurrency
- [x] `/health/ready` reports consumer status (503 when down)
- [x] Signed-callback client (HMAC) — unit tested
- [ ] Signed callback exercised against a running API
- [ ] Retry / backoff exercised on real Redis with a failing handler
- [ ] `CONTRACT_VERSION_MISMATCH` exercised end-to-end

## 3. Handlers

| Job type | Queue | Handler | Notes |
|---|---|---|---|
| `outfit:recommend` | `outfit` | [x] built | FIM mock scorer behind it; `modelVersion` = `fim-mock-0.1.0` |
| `garment:process` | `garment` | [ ] | Needs R2 verification, background removal, classifier adapter |
| `garment:generate-3d` | `garment` | [ ] | Needs mesh provider adapter |
| `body:measure` | `body` | [ ] | Needs MediaPipe + calibration + photo deletion. **Platform does not listen to `body` yet** |
| `avatar:generate` | `avatar` | [ ] | Needs body model / mesh export; write final objects last |
| `avatar:render-try-on` | `avatar` | [ ] | Needs renderer / provider |
| `catalog:process` | `catalog` | [ ] | Stage 2. **Platform does not listen to `catalog` yet** |

## 4. Storage

- [x] `ObjectStorePort` + `R2ObjectStore` with prefix guard (`users/ vendors/ tmp/`) and `..` rejection — unit tested
- [ ] `R2ObjectStore` run against a real bucket with the worker-scoped token
- [ ] Body-photo deletion + `photosDeleted` attestation (with `body:measure`)

## 5. Intelligence

- [x] FIM service skeleton with mock scorer
- [ ] Rule-based scorer (colour harmony, occasion/season, diversity, recency) + real `reasoning`
- [ ] Claude Vision classifier adapter
- [ ] MediaPipe landmark adapter
- [ ] Phase 2 models (FashionCLIP, SAM, Polyvore GNN, SMPL-X)

## 6. Verification Status

| Check | Result |
|---|---|
| Contract check + 108 unit tests on Python 3.12 (container) | passing |
| `outfit:recommend` end to end: API → Redis/BullMQ → worker → API → Socket.io → REST | verified locally 2026-11-01 |
| Job queued while the worker is stopped stays `QUEUED`, completes after restart | verified locally 2026-11-01 |
| Not verified | Real R2; signed callback against the API; retries on real Redis; non-outfit job types; production compose on Droplet B |

## 7. Known Cross-Repo Gaps (platform side — not changed here)

- The API's `QueueEventsListener` listens to `garment`, `avatar`, `outfit` only; results from `body` and `catalog` would not be persisted.
- The API accepts a non-numeric `JWT_*_TTL` (for example `15m`) silently, producing instantly-expiring tokens; the rig must use seconds.

## 8. Changelog

- 2026-11-01 — Added `AGENTS/` documentation set (guidelines, architecture, contracts, code standards, security, data lifecycle, operations, tech stack, folder structure, repository management, testing, project idea), `CLAUDE.md`, `AGENTS.md` and this tracker. Docs only; no code change.
- 2026-11-01 — Queue consumer, dispatcher, outfit handler, R2 adapter, callback client, Docker and compose, docs for the queue protocol; verified `outfit:recommend` end to end against the real platform API, Postgres and Redis.
- 2026-11-01 — Contract models generated for all job types; registry test against the vendored artifact.
- 2026-11-01 — `.gitignore`, `.dockerignore`, Dockerfiles, compose stacks.
