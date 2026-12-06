# PROGRESS — serendeva-ai

> Living tracker. **Read before starting; update when you finish.** Tick a box only when the work is done **and verified** (say how in the changelog). `AGENTS/` describes the intended design; this file says where reality is. How to build each remaining handler: `AGENTS/HANDLER_GUIDE.md`.

**Last updated:** 2026-11-24 · Contract pinned: **1.2.0** (platform `develop` @ `801d219`) · Target runtime: **Python 3.12** · Branch with the current work: `feature/SEV-0-worker-groundwork` (local, not pushed)

Platform release candidate: **2026-12-11** (`serendeva-platform/PROGRESS.md`).

---

## 0. Where We Are (summary)

| Area | State |
|---|---|
| Foundation: layout, config, logging, exceptions, Docker, compose | **Done** |
| Contract & queue plumbing: schema vendoring, generated models, registry, parse/build, dispatcher + retry protocol, BullMQ consumer, health | **Done**; verified locally against the real API, Postgres and Redis for one job type |
| Handlers | **1 of 7 exists** (`outfit:recommend`), and it ranks with the **rule-based scorer** (`fim-rules-1.0.0`) and explains each outfit from the factors that scored it |
| Real models / providers (Claude Vision, MediaPipe, mesh, try-on, background removal) | **None built**; the adapter folders are empty |
| Storage | R2 adapter written, unit-tested and **run once against a real staging bucket** (2026-11-14); repeatable check `scripts/verify_object_store.py` (2026-11-18); no registered handler uses it yet |
| Quality gates (CI, lint, types, structured logs) | CI workflow **runs on GitHub and has passed** (contract check, tests on Python 3.12, image build with a health smoke test; green on 2026-11-24 and 2026-12-01); lint, types and structured logs not built |

Rough share of the planned worker functionality that is production-real: foundation and contract about 90%; handlers 1 of 7 by count (and that one is rule-based, not yet tuned on real wardrobes); intelligence about 5%. In effort terms, the infrastructure that is done is the smaller half: all the CV, 3D and ML work remains. The user-visible effect today: daily outfit suggestions run end to end, slot-aware, ranked by colour, occasion, weather, season, preferences and repetition, each with a short explanation; every wardrobe upload and avatar request waits in its queue because no handler consumes it.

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
- [x] CI pipeline (tests on 3.12, contract `--check`, image build): `.github/workflows/ci.yml` added 2026-11-18; green on GitHub on 2026-11-24 (worker groundwork) and 2026-12-01 (#65). Drafts skip it
- [ ] Lint / type-check configuration (`ruff`, `mypy`)
- [ ] Structured (JSON) logging with `traceId` on every job line
- [ ] Remove or finish the pre-contract scaffolding (see §8)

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
- [x] Job, success and coded-failure fixtures for all 7 job types, producer-shaped or marked contract-only (`tests/contracts/fixtures/README.md`), validated by `test_fixture_catalog.py`
- [ ] Generated model for `catalog:process` `vendorHints` accepts the partial or empty hints the schema allows (strict xfail test documents the gap; fix in the generator)
- [x] Oversized-payload pointer (`inputKey`): not needed. The platform keeps `outfit:recommend` payloads under 100 KB itself (platform PR for BL-049, 2026-11-14), so the worker never sees a pointer (§7)

## 3. Handlers

Build order and per-job recipes: `AGENTS/HANDLER_GUIDE.md` §3 and §5. "Platform" = what `serendeva-platform` does today for that job.

| Order | Job type | Queue | Handler | Platform today | Needs |
|---|---|---|---|---|---|
| 1 | `garment:process` | `garment` | [ ] handler + tests built (2026-11-05), **not registered** | Enqueued on every upload; listens; trusts classification only at confidence ≥ 0.6 | Real adapters for `BackgroundRemoverPort` (provider undecided), `GarmentClassifierPort` (Claude), `GarmentImagingPort` (Pillow + scikit-learn); then register in `dependencies/queue.py` |
| 2 | `outfit:recommend` | `outfit` | [x] built, rule-based scoring and reasoning | Enqueued; listens; persists outfits; push | Tune the weights against real wardrobes; Phase 2 scorer (Polyvore GNN) |
| 3 | `avatar:generate` | `avatar` | [ ] | Enqueued for the photo-based and measurements-based flows; listens | MediaPipe landmarks, mesh builder (design undecided), photo deletion + `photosDeleted`, final keys written last |
| 4 | `avatar:render-try-on` | `avatar` | [ ] | Enqueued; listens; accepts keys only inside the try-on job folder | Try-on provider (Replicate IDM-VTON planned); needs 1 and 3 |
| 5 | `garment:generate-3d` | `garment` | [ ] | Contract only, behind a flag; **not verified** whether anything enqueues it | Mesh provider |
| 6 | `catalog:process` | `catalog` | [ ] | Contract only; vendor module not built; **no `catalog` listener** | Reuse the garment pipeline; platform listener first |
| 7 | `body:measure` | `body` | [ ] | Producer (`POST /users/me/body-metrics/detect`) and `body` listener merged 2026-11-01 (platform PR #99); requests wait QUEUED | Landmark adapter shared with `avatar:generate`; reference-object scale; photo deletion + `photosDeleted` |

## 4. Storage

- [x] `ObjectStorePort` + `R2ObjectStore` with prefix guard (`users/ vendors/ tmp/`) and `..` rejection — unit tested
- [x] `get_object_store()` wiring in `worker/dependencies/object_store.py`; fails at wiring time naming the empty `R2_*` setting (unit tested; no handler uses it yet)
- [x] `R2ObjectStore` run against a real bucket (BL-093, 2026-11-14; with its own worker token, see changelog)
- [x] Repeatable end-to-end check of any configured store: `scripts/verify_object_store.py` (unit tested against the real adapter on a fake S3 client; **6/6 against the local S3 stand-in, 2026-11-24**; not yet run against real R2)
- [x] Two-bucket mode (BL-140 / #230, 2026-12-01): with `R2_ASSETS_BUCKET_NAME` set, `R2ObjectStore` reads `users/` and `vendors/` keys from the assets bucket with a read-only credential, reads `tmp/` keys from its own bucket, and sends every write and delete to its own bucket; settings naming the same bucket or the same access key for both are refused at start-up. Unset = one bucket, unchanged. Unit tested (`tests/worker/test_two_bucket_store.py`) and run against the platform's local S3 rig with real per-bucket policies; **not yet run against real Cloudflare R2**
- [ ] Body-photo deletion + `photosDeleted` attestation (with `avatar:generate`)

## 5. Intelligence

- [x] FIM service skeleton with mock scorer (`MockScorer`, constant 0.75; kept for tests, `SCORER_ADAPTER=mock`)
- [x] Slot-aware combination builder (`fim/usecases/outfit_candidates.py`, BL-105; bounded, deterministic, `max_results` honoured; verified in the Python 3.12 container, see changelog 2026-11-14)
- [x] Rule-based scorer (`fim/adapters/rule_based/`, BL-106): colour harmony, occasion formality, style coherence, weather, season, preferred styles, disliked colours, repetition, under-worn and favourite; diversity in `usecases/outfit_selection.py`; selected by `SCORER_ADAPTER` (default `rule`)
- [x] Real `reasoning` text built from the scorer's reasons (BL-107; the generic sentence remains only for a scorer with nothing decisive to say, such as the mock)
- [ ] Claude Vision classifier adapter
- [x] Typed ports for `garment:process`: `BackgroundRemoverPort`, `GarmentClassifierPort`, `GarmentImagingPort` (adapters still to build)
- [x] Typed ports for the body, avatar and 3D jobs: `BodyMeasurementEstimatorPort`, `BodyMeshBuilderPort`, `TryOnRendererPort`, `Garment3dGeneratorPort` (no adapters; a mesh-thumbnail renderer port is not defined until rendering is decided)
- [x] Model-weights policy written (`AGENTS/TECH_STACK.md` §3.2); manifest empty until the first local model
- [ ] Background removal adapter (provider decision)
- [ ] MediaPipe landmark adapter
- [ ] Body mesh builder (Phase 1 design decision)
- [ ] Try-on renderer adapter
- [ ] Phase 2 models (FashionCLIP, SAM, Polyvore GNN, SMPL-X)

## 6. Verification Status

| Check | Result |
|---|---|
| Contract check + unit tests on Python 3.12 | passing 2026-11-24 in Linux (worker image + `datamodel-code-generator`, Python 3.12.16): contract `--check` OK, 283 passed, 7 skipped, 1 xfailed |
| `outfit:recommend` end to end: API → Redis/BullMQ → worker → API → Socket.io → REST | verified locally 2026-11-01 |
| Job queued while the worker is stopped stays `QUEUED`, completes after restart | verified locally 2026-11-01 |
| Real R2 staging bucket (adapter) | verified 2026-11-14 with the worker's own token (`test_r2_real.py`) |
| Worker image build + start (`Dockerfile.worker`) | verified 2026-11-24: builds, answers `GET /` and `GET /health/` |
| Storage check against the local S3 stand-in (adobe/s3mock 5.2.3) | verified 2026-11-24: 6/6, bucket empty afterwards |
| Not verified | Storage check against real R2; CI on GitHub; signed callback against the API; retries on real Redis; non-outfit job types; production compose on Droplet B; any behaviour of the platform's staging environment |

## 7. Known Cross-Repo Gaps (platform side — not changed here)

- The API's `QueueEventsListener` listens to `garment`, `body`, `avatar`, `outfit`; results from `catalog` would not be persisted.
- `body:measure` has a producer since platform PR #99 (2026-11-01). It rejects results below confidence 0.5 (placeholder floor, to tune against the real worker) and refuses `referenceObject: NONE`.
- Closed: the R2 pointer for snapshots over 100 KB (`inputKey`) was never built and is no longer planned. The platform producer trims the garment list to a 90 KB byte budget instead (BL-049), so every payload fits in the job data. If a future job type needs more than 100 KB, define the pointer in the contract first.
- The API accepts a non-numeric `JWT_*_TTL` (for example `15m`) silently, producing instantly-expiring tokens; the rig must use seconds.
- `serendeva-platform/PROGRESS.md` said "the AI worker does not exist yet" and listed "Worker reads `envelope.data`" as open. Corrected on 2026-11-01 (platform docs only, uncommitted there; see its §2.9 for the platform-side actions this repo surfaced).

## 8. Technical Debt in This Repo

Found by reading the code on 2026-11-01; the resolutions are in `AGENTS/HANDLER_GUIDE.md` §4.

- Pre-contract ports return URLs or untyped dicts (`body_fitter`, `body_landmark_detector`, `clothing_classifier`, `garment_mesh_generator`, `size_estimator`). Since 2026-11-18 they are marked `LEGACY` and each names its typed successor; they stay only for the debug use cases and go when those are deleted.
- `usecases/scan_body.py` and `detect_clothing.py` fetch empty bytes (`TODO`); only the debug routes use them.
- The rule weights (`fim/adapters/rule_based/rule_scorer.py`) are a first guess, not tuned on real wardrobes. Age-based wear recency is not used (the request has no "today"; wear counts and `recentOutfits` stand in).
- `fim/usecases/suggest_outfit.py`: candidates are slot-aware and `maxResults` is honoured (BL-105); scoring is still the mock's constant.
- `worker/config.py`: `CLASSIFIER_ADAPTER` defaults to `claude` with no adapter; `FIM_ADAPTER=http` raises `NotImplementedError`.
- Tests cover contract, dispatcher, outfit handler, callback/store, consumer queue selection and registry; there are **no tests under `tests/fim/`** and none for the health routes.

## 9. Next Up (in order)

1. Shared groundwork G1–G7 (`HANDLER_GUIDE.md` §2): code done on `feature/SEV-0-worker-groundwork` (storage check, typed ports, fixtures, CI workflow, weights policy). Done 2026-11-24: Docker image build and start, storage check 6/6 against local S3. Still to run: the storage check against real R2 (needs the worker token in a local `.env`) and CI's first run on GitHub.
2. `garment:process` (blocks every wardrobe upload). Decide the background-removal provider first.
3. Rule-based outfit scorer and the wider recommender port.
4. CI (G6): merge the workflow and watch its first run.
5. `avatar:generate`, then `avatar:render-try-on`. Both need owner decisions (mesh approach; try-on provider and budget).

Open decisions for the owner are collected in `AGENTS/HANDLER_GUIDE.md` §5 (background-removal provider, Phase 1 mesh approach, scale source for photo avatars, try-on provider and per-job budget).

## 10. Changelog

- 2026-12-06 — Stale lines corrected against `develop` (BL-146 / #236, the AI half): the CI pipeline item and the "Quality gates" row said CI had not run on GitHub; it has, and passed twice. Checked with `gh run list` (2026-11-24 and 2026-12-01, both `success`). No other line was audited. Docs only.
- 2026-12-05 — Owner cards BL-124 and BL-125 answered (branch `docs/SEV-0-phase-1-owner-decisions`; decided by Claude Code on the owner's instruction, free or low cost first; **amended the same day** because the first version chose Claude Haiku against the owner's 2026-11-26 decision and ignored that the owner has no money for a paid key): classification is **FashionCLIP, local** (Chama's branch `feature/SEV-0-garment-process-pipeline`), not Claude; background removal is a local U²-Netp ONNX model run with `onnxruntime` (not `rembg`), a recommendation for BL-099, not built; the avatar mesh is a procedural mannequin built with `trimesh` (not Open3D) with a required `heightCm`; try-on and `garment:generate-3d` are **deferred** (no free path); weather is MET Norway fetched by the platform; **budget $0**. Dependencies: approved `Pillow`, `scikit-learn`, `opencv-python-headless`, `onnxruntime`, `tokenizers`, `trimesh`, `mediapipe` (version open); `anthropic` not needed now; rejected `open3d`, `rembg`, the `replicate` SDK. Checked: `mediapipe==0.10.18` cannot install next to the base image's `numpy==2.5.4` (pip `ResolutionImpossible`); `mediapipe` 1.3.0 resolves but was not run. Details, verified and not-verified lists and follow-ups: `docs/decisions/0001-phase-1-providers-and-dependencies.md`. Docs only; no code or pin changed (`requirements-ai.txt` still pins `open3d==0.18.0` and `mediapipe==0.10.18`, which do not install).
- 2026-12-01 — BL-140 / #230 (branch `feature/SEV-230-worker-bucket`, with the platform repo's PR of the same name): the worker can use a second, read-only assets bucket. `R2ObjectStore(client, bucket, assets_client=, assets_bucket=)` routes reads (`tmp/` from its own bucket, everything else from the assets bucket) and sends all writes and deletes to its own bucket; new settings `R2_ASSETS_BUCKET_NAME`, `R2_ASSETS_ACCESS_KEY_ID`, `R2_ASSETS_SECRET_ACCESS_KEY` (also in `.env.example`, `docker-compose.prod.yml`, `AGENT_GUIDELINES.md` §7); `build_object_store` names a missing setting without echoing a value and refuses the same bucket or the same access key for both. **Why:** R2 tokens scope to a bucket, not a prefix, so the prefix limit in `SECURITY.md` §4.1 was only enforced by our own adapter. The platform checks every key a result names belongs to the job's own folder before copying it to the assets bucket. **Verified:** contract check matches; full suite 299 passed, 11 skipped, 1 xfailed; 16 new tests in `tests/worker/test_two_bucket_store.py`, 15 of them seen failing first (`TypeError: ... unexpected keyword argument 'assets_client'`; the 16th, "one bucket stays as it was", passes by design), and one mutation (writes routed like reads) fails 2 of them; `tests/worker/test_r2_real.py` 10 passed against the platform rig's S3 server with its real policies, with region `us-east-1` and `auto` (the write credential cannot write the assets bucket; the read-only one cannot write, delete or touch the worker bucket; a `users/` file is read through the read-only credential and a result lands in the worker bucket only). **Not verified:** real Cloudflare R2 (cross-bucket behaviour, token scoping); a real `garment:process` job through the worker (no handler is registered yet, so the rig smoke posts the result as the worker would); the read-only token can still read the whole assets bucket (recorded in `SECURITY.md` §4.1). Existing single-bucket deployments need no change.
- 2026-11-24 — Storage check run against the local S3 stand-in (adobe/s3mock 5.2.3 on `localhost:9090`, bucket `serendeva-dev`): **6/6 passed**, bucket empty afterwards. First run found two problems. (1) Every upload failed: botocore sends `Expect: 100-continue`, s3mock (Tomcat) answers `HTTP/1.1 100` without a reason phrase, and botocore 1.35.99 only accepts `HTTP/1.1 100 Continue` (`_is_100_continue_status`), so it drops the connection. This would also have broken every worker upload in the local compose stack. Fix: `R2ObjectStore.from_settings` turns the expect header off for plain `http://` endpoints only; real R2 over https is unchanged (tests check both). Note: the "failed" uploads had still landed in the bucket, which is why the check records a key before uploading it. (2) `storage_check._describe` crashed on errors whose `response` is `None` (botocore connection errors) instead of reporting a failed check: fixed, with a test. Then, with `datamodel-code-generator` added to the worker image: contract `--check` OK and 283 passed, 7 skipped, 1 xfailed.
- 2026-11-24 — Welcome page at `GET /` (owner request; same branch). `worker/routes/home.py` serves the owner's page from `feature/fastapi-skeleton` (`worker/static/index.html`, removed in `d834fde`) with a status strip: name, version, environment, job listener on (queues) / down / off, uptime. Values are HTML-escaped; `Cache-Control: no-store`; no settings values, credentials, job or user data; the Google Fonts preconnect links dropped so the page loads nothing from other sites. Not in the OpenAPI schema; `/health/` stays the probe. Rule in `AGENT_GUIDELINES.md` §2.1 and the table in `OPERATIONS_AND_RELIABILITY.md` §2 updated. **Verified:** 10 new tests pass; full suite inside the worker image (Python 3.12.16, Linux): 279 passed, 7 skipped, 1 xfailed, plus 1 failure that is only the missing dev tool `datamodel-code-generator` in the runtime image (contract files unchanged); rebuilt image answers `GET /` 200 with the status strip and `GET /health/` 200. Also: the Docker image build and container start are now verified (a corrupted local `python:3.12-slim` layer was re-pulled first).
- 2026-11-18 — Worker groundwork (branch `feature/SEV-0-worker-groundwork`, from `develop` @ `3e6fe60`). **G1/G2:** `scripts/verify_object_store.py` + `worker/utils/storage_check.py` run upload-and-compare, rewrite, delete-then-missing, never-written object and refused prefixes against whatever store the `R2_*` settings name, under a fresh `tmp/storage-check/<id>/` prefix that is always cleaned up; prints no credentials, hosts or keys; exit 0/1/2. **G3:** typed ports `BodyMeasurementEstimatorPort`, `BodyMeshBuilderPort`, `TryOnRendererPort`, `Garment3dGeneratorPort` (shapes taken from the contract; no landmark format and no thumbnail renderer invented); the five pre-contract ports marked `LEGACY`; new `ReferenceObjectNotFoundError` mapped to `REFERENCE_OBJECT_NOT_FOUND`, so every contract error code now has a domain exception (test enforces it). **G4:** `run_blocking` reviewed, unchanged; new test that the event loop keeps running during blocking work. **G5:** job/success/failure fixtures for `avatar:generate` (photo and measurements flows), `avatar:render-try-on` and `body:measure` shaped from the platform producers, and contract-only ones for `garment:generate-3d` and `catalog:process`; provenance in the fixtures README. The two outfit result fixtures said `entityId: "DAILY"`, but the dispatcher sends `null` for outfit jobs: corrected. Found: the generated `VendorHints` model requires fields the schema makes optional, so a `catalog:process` job with `vendorHints: {}` (the schema default) cannot be parsed; documented by a strict xfail test, not fixed (generator change; no producer yet). **G6:** `.github/workflows/ci.yml`: Python 3.12 tests, contract `--check`, worker image build and a `/health/` smoke test; no secrets; drafts and `develop` pushes skipped. **G7:** model-weights policy in `TECH_STACK.md` §3.2; `weights/` and `models/` excluded from the Docker build context. No dependency added. **Verified:** contract check and the suite on Python 3.12.7 (local venv from the pinned requirements): 270 passed, 7 skipped (real-R2, opt-in), 1 xfailed (develop baseline: 213 passed); the new dispatcher-mapping and event-loop tests were seen failing against a broken version; the worker started with `QUEUE_CONSUMER_ENABLED=false` and no reachable Redis and answered `GET /health/` (the CI smoke-test assumption). **Not verified:** Docker image build (Docker not running), the storage check against local S3 or real R2 (no Docker, no `.env`), the CI workflow on GitHub, the container command of `TESTING_AND_VERIFICATION.md` §2.
- 2026-11-14 — The worker now has **its own R2 token** (`serendeva-staging-worker`, Object Read & Write, scoped to the `serendeva-staging` bucket), separate from the platform's `serendeva-staging-api`, so either key can be revoked without touching the other. The real-bucket check (`tests/worker/test_r2_real.py`) was re-run with the worker key: 7 of 7 passed. The key is only in the local gitignored `.env`. **Limit:** R2 tokens scope per bucket, not per prefix, so the `users/`, `vendors/`, `tmp/` limit is still enforced by `R2ObjectStore` alone; for a real per-prefix boundary the worker would need its own bucket. For production make the same two tokens (and consider a TTL) for the production bucket. No code changed.
- 2026-11-14 — G2 / BL-093: `R2ObjectStore` run against a real Cloudflare R2 staging bucket (`serendeva-staging`) with an Object Read & Write token scoped to that bucket. New `tests/worker/test_r2_real.py` (skipped unless `R2_REAL_TEST=1`, so the default run is unchanged: 213 passed, 7 skipped). **Verified (7 of 7 passed):** put then get, a rewrite replaces the object (re-run safe), delete then get is `ImageDownloadError`, deleting a missing key does not raise, keys outside `users/`, `vendors/`, `tmp/` (and `..` paths) are refused before any request without echoing the key, and the token is denied (`AccessDenied`) on another bucket in the same account. **Not verified:** the prefix limit is enforced by this adapter only, because R2 tokens scope per bucket, not per prefix; the token is the one the platform also uses, not a separate worker-only token; no signed-callback or full job run against the bucket; no CI.
- 2026-11-14 — `LICENSE` added: proprietary, all rights reserved (chosen by the owner for both repos, platform BL-043). The repo had no licence file. No legal review of the wording; no code changed.
- 2026-11-14 — Docs: the `inputKey` R2 pointer is closed as not needed. The platform now enforces a 90 KB snapshot budget when it builds the `outfit:recommend` payload (BL-049), so the worker never receives a pointer. `PROGRESS.md` §5 and §7 and `AGENTS/CONTRACTS_AND_EVENTS.md` updated. Docs only; no code or tests changed.
- 2026-11-14 — `outfit:recommend` BL-107 (branch `feature/SEV-0-outfit-reasoning`). `reasoning` is now the rule-based scorer's own reasons (at most three sentences, strongest factor first, for example the dress level for the occasion, a layer for cold or rain), so it states what moved the score (SRS NFR-28). The text is built from fixed phrases: no garment ids, colours or measurements. A scorer with nothing decisive to say (or the mock) still gets `A N-piece look built from your wardrobe.`; `modelVersion` was already the scorer's own since BL-106. New FIM tests cover the reasoning end to end. **Verified:** contract check and 213 tests on Python 3.12 (container); a mutation that ignores the reasons failed two tests. **Not verified:** wording with real users; no CI; integration rig not run.
- 2026-11-14 — `outfit:recommend` BL-106 (branch `feature/SEV-0-rule-based-scorer`). The scorer port now takes the garments of one look plus a `ScoringContext` (occasion, weather, preferences, recent outfits) and returns an `OutfitScore` (0-1 value and `reasons`). New `fim/adapters/rule_based/`: a weighted average of colour harmony, occasion formality, style coherence, weather (a layer for cold or rain, none for heat), season, preferred styles, disliked colours, repetition against recent outfits, under-worn pieces and favourites; a factor with no data in the request takes no part. Weights are named constants and `modelVersion` is now `fim-rules-1.0.0`. The use case picks a varied set (`outfit_selection.py`, a deduction for overlap with looks already picked). `SCORER_ADAPTER` chooses `rule` (default) or `mock`; any other value stops the worker at startup. **Not done:** `reasoning` is still the generic sentence (BL-107); no age-based recency. **Verified:** contract check and 210 tests pass on Python 3.12 (container), with deterministic ranking fixtures per factor. **Not verified:** weights against real wardrobes; no CI; integration rig not run.
- 2026-11-14 — `outfit:recommend` BL-104 and BL-105 (branch `feature/SEV-0-slot-aware-recommender`). The recommender port is typed: `RecommendationRequest` (garment projection with style, season, colour, wear count, last worn and favourite; preferences; recent outfits; weather; occasion; `max_results`) in, `RankedOutfit` (ids, score 0-1, reasoning) out, and `model_version` is a property of the port, so an empty run still names the scorer. `worker/utils/outfit_snapshot.py` narrows the open-dictionary snapshot: a field of the wrong type becomes unknown instead of raising (no pointless BullMQ retries); only a garment with no usable id or an unknown category is dropped. The FIM has its own schemas (`fim/` never imports `worker/`; a new test enforces it), and the in-process adapter maps between them. New `fim/usecases/outfit_candidates.py`: a top and a bottom, or a dress, optionally with outerwear, footwear and an accessory; INNERWEAR is never used and ACTIVEWEAR is left out until the contract says whether it is a top or a bottom; at most 8 garments per slot and 150 candidates; deterministic, and the first candidates use different tops and bottoms. The use case honours `max_results`. **Changed:** `POST /suggest-outfit` (FIM debug service) now takes `garments` instead of `wardrobe_item_ids`, and `occasion` instead of `event_formality`. **Still the mock:** the scorer (constant 0.75), so scores, `reasoning` (a fixed sentence, now made in the FIM use case) and `modelVersion` (`fim-mock-0.1.0`) are unchanged until BL-106 and BL-107; no weather or occasion filtering yet. **Verified:** contract check and 171 tests pass on Python 3.12 (container); five mutations were each seen failing the new tests (old `combinations()` logic, no diagonal order, a boolean counted as a wear count, `max_results` ignored, hard-coded model version). **Not verified:** no CI exists, and the integration rig (real Redis and API) was not run.
- 2026-11-05 — `garment:process` handler (`worker/jobs/handlers/garment_process.py`) and `GarmentImagingPort` (thumbnail + dominant colours from pixels). Computes everything before the first write, then writes `processed.png` and `thumb.webp` inside the garment's folder (folder taken from the payload key and checked against `garmentId`). Dispatcher now maps `BackgroundRemovalError` -> `BG_REMOVAL_FAILED` and `ClassificationFailedError` -> `CLASSIFICATION_LOW_CONFIDENCE` (both non-retryable; before, they would have been retried). **Not registered**: no real adapters exist, so `garment` is still not consumed and uploads still wait. Verified: contract check and the full suite pass on Python 3.12 (local venv, not the container); the dispatcher-mapping tests were seen failing without the change. Not verified: any real provider, real R2, rig run.
- 2026-11-05 — `outfit:recommend`: garments whose `category` is outside the contract enum are now left out of the wardrobe instead of failing result validation (which the dispatcher turned into three useless BullMQ retries). Added `tests/worker/test_outfit_end_to_end.py` (real dispatcher + handler + in-process FIM; the unknown-category case was seen failing first) and an architecture test that `worker/` imports `fim/` only in `adapters/fim_client/`. Verified: contract check and 128 tests pass on Python 3.12 (local venv, not the container). Not verified: real Redis/API round trip.
- 2026-11-03 — Groundwork for `garment:process` (branch `feature/SEV-0-garment-process-groundwork`): `get_object_store()` wiring, `BackgroundRemoverPort` and `GarmentClassifierPort` (typed; the pre-contract classifier port stays for the debug routes), `run_blocking` (`worker/utils/blocking.py`), `ConfigurationError`/`BackgroundRemovalError`, platform-shaped `garment:process` fixtures and contract tests. No handler registered, so `garment` is still not consumed. Verified: contract check and 125 tests pass on Python 3.12 (container). Not verified: real R2 bucket.
- 2026-11-01 — Platform PR #99 merged: `body:measure` now has a producer and a listener; updated the handler table, cross-repo gaps and the related architecture, contract, project-idea and handler-guide text. Docs only.
- 2026-11-01 — Docs audit against the code and the platform: corrected stale R2 key paths (avatar, try-on, body photos) and the low-confidence rule in `CONTRACTS_AND_EVENTS.md` and `DATA_LIFECYCLE.md`; recorded that `avatar:generate` carries body photos; added `AGENTS/HANDLER_GUIDE.md` and `docs/README.md`; added the completion summary, technical debt and cross-repo gaps to this file. Docs only. Verified: contract check and 108 tests pass on Python 3.12 in the container.
- 2026-11-01 — Added `AGENTS/` documentation set (guidelines, architecture, contracts, code standards, security, data lifecycle, operations, tech stack, folder structure, repository management, testing, project idea), `CLAUDE.md`, `AGENTS.md` and this tracker. Docs only; no code change.
- 2026-11-01 — Queue consumer, dispatcher, outfit handler, R2 adapter, callback client, Docker and compose, docs for the queue protocol; verified `outfit:recommend` end to end against the real platform API, Postgres and Redis.
- 2026-11-01 — Contract models generated for all job types; registry test against the vendored artifact.
- 2026-11-01 — `.gitignore`, `.dockerignore`, Dockerfiles, compose stacks.
