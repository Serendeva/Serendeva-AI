# Séréndeva AI — Handler Guide

> How to build each remaining job handler: the order, the shared groundwork, what the platform already does, what to build, what to check. Read after `AGENT_GUIDELINES.md` §3.1 (the generic pattern). Status of each item is in `PROGRESS.md`; field-level shapes are in the generated models and the platform's `CONTRACTS_AND_EVENTS.md` §3 — this guide does not copy them.

---

## 1. The Pattern in One Page

A handler is one file in `worker/jobs/handlers/<job_type_snake>.py` with a `job_type` and `async handle(job: ParsedJob) -> BaseModel`. The reference implementation is `outfit_recommend.py` (65 lines, no I/O). For a handler that does I/O:

1. **Port first.** Define what the handler needs in `worker/ports/outbound/<name>.py` as a `Protocol` taking and returning plain values (bytes, dataclasses, enums), never contract models, URLs or envelopes.
2. **Adapter second.** One folder per provider under `worker/adapters/`. The adapter owns the SDK; blocking work goes through `asyncio.to_thread` (a blocked loop kills lock renewal and jobs run twice).
3. **Handler third.** Read typed input (`job.data`, `job.envelope.user_id`), call ports, return the generated result model. Map failures with `JobFailedError(code, fixed_message, retryable=…)` using only the contract's error codes. Anything else becomes a retryable failure in the dispatcher; do not catch broad exceptions yourself.
4. **Wire it** in `worker/dependencies/queue.py` (`get_job_handlers`). Registering a handler is what makes its queue consumed; do it only when the handler is real.
5. **Tests** with fakes for every port (success, each coded failure, retryable-before-last, retryable-on-last, re-run gives identical keys). Add a fixture shaped like the platform's real payload.
6. **Verify** on Python 3.12, then run the integration rig (`TESTING_AND_VERIFICATION.md` §4) for the flow; record Verified / Not verified.
7. **Update** `PROGRESS.md` (tick, changelog), `.env.example`, both compose files and `AGENT_GUIDELINES.md` §7 for any new setting.

Rules that always apply: keys not URLs; output keys built from the ids and keys in the payload (the platform discards a result whose keys are outside its expected folder); deterministic keys so a re-run overwrites; failure messages are fixed text; no payloads, keys, measurements or exception text in logs.

---

## 2. Shared Groundwork (do once, before the first I/O handler)

| # | Task | Why / detail |
|---|---|---|
| G1 | **Done.** `get_object_store()` in `worker/dependencies/object_store.py` builds `R2ObjectStore` from the `R2_*` settings and fails at wiring time naming an empty setting. `scripts/verify_object_store.py` (2026-11-18) checks any configured store end to end: upload and compare, rewrite, delete, missing object, refused prefixes, clean-up. | Every handler except `outfit:recommend` needs it |
| G2 | **Done 2026-11-14 (BL-093).** `R2ObjectStore` was run against a real staging bucket: get, put, rewrite, delete, a missing key, keys outside the prefixes, and a cross-bucket denial (`tests/worker/test_r2_real.py`, `R2_REAL_TEST=1`). The worker has its own staging token, separate from the platform's (R2 scopes per bucket, so the prefix guard stays in code). | `PROGRESS.md` §4 |
| G3 | **Done for every job whose contract fixes the shapes (2026-11-18).** Typed ports: `object_store`, `background_remover`, `garment_classifier`, `garment_imaging`, `outfit_recommender`, `body_measurement_estimator`, `body_mesh_builder`, `try_on_renderer`, `garment_3d_generator`. The five pre-contract ports stay, marked `LEGACY`, only for the debug routes. Not defined: a mesh-thumbnail renderer (how thumbnails are rendered is undecided). `tests/worker/test_outbound_ports.py` keeps ports free of SDKs and untyped dicts. | They return URLs or untyped dicts and cannot back a real handler |
| G4 | **Done.** `worker/utils/blocking.py::run_blocking` (thread + deadline); tests include that the event loop keeps running while blocking work runs. Use it for every CPU-bound call. | Event-loop rule, `SYSTEM_ARCHITECTURE.md` §8 |
| G5 | **Done (2026-11-18).** Job, success and coded-failure fixtures for all 7 job types in `tests/contracts/fixtures/`, producer-shaped where the platform has a producer and marked contract-only for `garment:generate-3d` and `catalog:process` (see its `README.md`). `tests/contracts/test_fixture_catalog.py` validates them. | Synthetic shapes drift from what the platform actually sends |
| G6 | **Workflow added (2026-11-18), not yet run on GitHub.** `.github/workflows/ci.yml`: Python 3.12 tests, `generate_contract_models.py --check`, worker image build and a health smoke test. Lint and types are not configured. | `REPOSITORY_MANAGEMENT.md` §8 |
| G7 | **Policy written (2026-11-18): `TECH_STACK.md` §3.2.** Source, pin, SHA-256, location, provisioning before jobs, hosted vs local. The manifest is empty until the first local model is chosen. | |

---

## 3. Order of Work

Ordered by what the platform and the apps are waiting on (the platform already enqueues and listens for `garment:process`, `avatar:generate`, `avatar:render-try-on` and `outfit:recommend`; its Outfits and try-on tabs wait on them). Platform RC is **2026-12-11**.

| Order | Job | Why here |
|---|---|---|
| 0 | G1, G2, G3, G4, G5 | Everything below depends on them |
| 1 | `garment:process` | Every wardrobe upload enqueues it; today those garments never leave `PROCESSING` |
| 2 | `outfit:recommend` quality (rule-based scorer) | Done (BL-104 to BL-107): slot-aware, rule-scored combinations with real reasoning and a real `modelVersion`; weights not yet tuned on real wardrobes |
| 3 | `avatar:generate` | The live avatar flow (photo-based or measurements-based); includes photo deletion |
| 4 | `avatar:render-try-on` | Needs 1 and 3 (processed garment images, an avatar mesh) |
| 5 | `garment:generate-3d` | Optional (`options.generate3d` defaults to false); confirm the platform enqueues it before investing |
| 6 | `catalog:process` | Needs the platform's vendor module and a `catalog` queue listener; reuses the `garment:process` pipeline |
| 7 | `body:measure` | The platform produces it (`POST /users/me/body-metrics/detect`); scans wait in the queue until this handler exists |

---

## 4. Existing Scaffolding That Does Not Fit the Contract

Found by reading the code on 2026-11-01. These are the concrete first tasks of the items below.

| Where | Problem | Resolution |
|---|---|---|
| `ports/outbound/body_fitter.py` | Returns `avatar_mesh_url`: a URL, against the keys-not-URLs rule | Replace with a port that takes measurements and returns mesh bytes |
| `ports/outbound/clothing_classifier.py` | Returns untyped `{category, color, style, confidence}`, not the contract's `Classification` (category enum, `primaryColor` hex, palette, `fabric`, `tags`, `confidence`) | New port returning a typed value the handler maps onto `Classification` |
| `ports/outbound/garment_mesh_generator.py` | Returns `mesh_url` and a polygon count | Bytes in, bytes out; the handler writes to R2 and reports `polyCount`/`fileSizeBytes` |
| `usecases/scan_body.py`, `detect_clothing.py` | Fetch **empty bytes** (`TODO`); only the debug routes use them | Move the logic behind real handlers, then delete the debug slice |
| `adapters/mock/*`, `routes/body_scan.py` etc. | Deterministic fakes and routes behind `DEBUG_ROUTES_ENABLED`; never wired in production | Keep for local poking until superseded |
| `ports/outbound/outfit_recommender.py` | **Done (BL-104, 2026-11-14).** The port takes a typed `RecommendationRequest` (garment projection, preferences, recent outfits, weather, occasion, `max_results`) and returns `RankedOutfit`s (ids, score, reasoning); `model_version` is a property of the port. The handler narrows the open-dictionary snapshot in `worker/utils/outfit_snapshot.py` | — |
| `fim/usecases/suggest_outfit.py` | **Slot-aware candidates done (BL-105, 2026-11-14)**: `outfit_candidates.py` builds top + bottom or dress, with optional outerwear, footwear and accessory, bounded by `MAX_PER_SLOT` and `MAX_CANDIDATES`, and `max_results` is honoured. Scoring is the rule-based scorer (BL-106, `fim/adapters/rule_based/`), and `outfit_selection.py` keeps the returned set varied | — |
| `worker/config.py` | `CLASSIFIER_ADAPTER` defaults to `"claude"` but no adapter exists; `FIM_ADAPTER=http` raises `NotImplementedError` | Add the adapter, or default to a value that fails loudly at startup |
| `worker/jobs/handlers/outfit_recommend.py` | The full projection now reaches the recommender (BL-104). `modelVersion` is the rule-based scorer's (`fim-rules-1.0.0`) and `reasoning` is the scorer's `reasons` (BL-107); a plain fallback sentence is used only when the scorer gives none | — |

---

## 5. Per-Job Plans

Each plan: what the platform does today, what to build, the write order, failures, tests, and what needs a decision. Names in `code` are generated models (`shared/contracts/generated.py`).

### 5.1 `garment:process` (`GarmentProcessData` → `GarmentProcessResult`)

- **Platform:** enqueues it on every garment upload; applies the result idempotently; treats `classification.confidence < 0.6` as "do not trust": the category stays empty for the user to confirm. It expects both keys inside `users/{userId}/garments/{garmentId}/`.
- **Port(s):** `BackgroundRemoverPort` (bytes → cut-out PNG bytes), `ClothingClassifierPort` (image bytes → a typed value for `Classification`), a pure helper for thumbnails and dominant colours (Pillow + scikit-learn K-Means; colour names via `webcolors` are not required by the contract, it carries hex).
- **Adapters:** Phase 1 classifier = **FashionCLIP, local** (owner decision 2026-11-26, no paid API; built on `feature/SEV-0-garment-process-pipeline`, merge pending). There is no Claude adapter and none is planned. Background removal is **decided (2026-12-05, `docs/decisions/0001-phase-1-providers-and-dependencies.md`)**: a local U²-Netp ONNX model run directly with `onnxruntime`, Pillow and numpy (not the `rembg` package); weights baked into the image with a pinned checksum. Its quality on real garment photos is not verified yet.
- **Steps:** read `originalImageKey` → remove background → classify (on the cut-out) → thumbnail (WebP, ≤ 200 KB per the platform's key notes) → write `processed.png` then `thumb.webp` → return keys + classification (+ `detectedMeasurements: null` until a method exists).
- **Failures:** missing original → `INPUT_ASSET_MISSING` (non-retryable); cut-out empty → `BG_REMOVAL_FAILED`; provider 5xx or timeout → retryable. A confident-but-low result is a **success** with its true `confidence`; use `CLASSIFICATION_LOW_CONFIDENCE` only when nothing usable came back.
- **Privacy:** garment images may go to the classification provider only through its adapter; send the minimum (the cut-out, no ids).
- **Tests:** fake store, fake remover, fake classifier; keys equal the payload-derived paths; re-run overwrites; no side effect after the final write.
- **Verify:** rig run: upload a garment through the API, see it reach `READY` with a signed thumbnail.
- **Dependencies (ask first):** `anthropic`, `Pillow`, `scikit-learn`, plus the removal provider's SDK. Image-size and RAM impact in the PR.

### 5.2 `outfit:recommend` — real scorer (`OutfitRecommendData` → `OutfitRecommendResult`)

- **Platform:** shipped. Results become outfits plus an `outfit:suggested` push; the API drops outfits under two items.
- **Port change first** (§4): the recommender must receive a typed garment projection (`id`, `category`, `style`, `primaryColor`, `season`, `lastWornAt`, `wearCount`, `isFavorite`), `user.preferences` (`preferredStyles`, `dislikedColors`), `weather`, `occasion`, and `recentOutfits`.
- **Scorer (Phase 1, rule-based, `fim/adapters/rule_based/`):** slot-aware combinations; colour harmony; occasion/formality fit; weather and season fit; penalise `dislikedColors`; favour `preferredStyles`; diversity across the returned set; non-repetition against `recentOutfits`; wear-recency/under-worn boost. Every outfit carries **real reasoning** built from the factors that scored it (NFR-28) and the scorer's own `modelVersion`.
- **Handler rules that stay:** only ids from the snapshot; honour `constraints.maxResults`; fewer than two usable garments is a valid empty result; score scaled to 0–100.
- **Tests:** deterministic fixtures with expected rankings; weather and occasion cases; a snapshot of three TOPs yields no outfit; recent-outfit repetition is penalised.
- **Decision:** the factor weights; keep them as named constants in the adapter so they can be tuned per `modelVersion`.

### 5.3 `avatar:generate` (`AvatarGenerateData` → `AvatarGenerateResult`)

- **Platform:** enqueues it for both flows. Photo-based: `bodyPhotoKeys` = `[front, side?]` under `tmp/body-photos/{userId}/{jobId}/…`, `measurements` possibly `{}`. Measurements-based: `bodyPhotoKeys: null`. Keeps the user's previous avatar if the attempt fails. Expects `meshKey`/`thumbnailKey` inside `users/{userId}/avatar/{avatarId}/`.
- **This job subsumes `body:measure` for the photo flow**: it must derive body dimensions from the photos and build the mesh. The payload has no reference-object or declared-height field; scale comes from `measurements` (for example `heightCm`) when present, otherwise it has to be estimated from the photos. Which of the two the product accepts is an open question for the owner.
- **Ports:** `BodyLandmarkDetectorPort` (images → landmarks; MediaPipe, local, **photos never leave the container**), `BodyMeshBuilderPort` (measurements + optional skin tone → `.glb` bytes + polygon count), a thumbnail renderer.
- **Decided (2026-12-05, `docs/decisions/0001-phase-1-providers-and-dependencies.md`):** Phase 1 builds a procedural mannequin scaled to the measurements with numpy and `trimesh`, exported to `.glb` (not Open3D); SMPL-X replaces it later behind the same port. Scale comes from a required `heightCm` (the platform must require it for the photo flow; not done yet).
- **Order of operations:** read photos → landmarks → measurements → mesh and thumbnail built and verified **in `tmp/` scratch** → **delete the photos** (verify success) → write final `model.glb` then `thumb.webp` **last** → return `photosDeleted: true` (`true` only if deletes succeeded, or if no photos were given).
- **Failures:** no person found → `LANDMARKS_NOT_FOUND` (non-retryable; delete the photos first); mesh failure → `MESH_GENERATION_FAILED` (retryable); delete failed → raise retryable so the retry deletes.
- **Tests:** a deletion test that fails the delete and asserts `photosDeleted` is not `true`; ordering test that no write follows the final pair; photo-less flow.
- **Dependencies (ask first):** `mediapipe`, `opencv-python-headless`, `Pillow`, `trimesh` (replaces `open3d`, see the decision note; `requirements-ai.txt` still pins `open3d==0.18.0`, which does not install on Python 3.12). `mediapipe==0.10.18` (needs `numpy<2`) cannot install next to the base image's `numpy==2.5.4`; pick the version, and whether to install it with `--no-deps`, when building this (see the note), and measure the image.

- **Built (2026-12-21, BL-110, BL-109, BL-112):** `worker/jobs/handlers/avatar_generate.py` with `MannequinMeshBuilder` and `MannequinThumbnailRenderer` (`worker/adapters/mannequin/`) and `MediapipePoseEstimator` (`worker/adapters/mediapipe/`). Where it differs from the plan above, on purpose:
  - It uses `BodyMeasurementEstimatorPort` (photos to the eight measurements), not the legacy `BodyLandmarkDetectorPort`, and a new `AvatarThumbnailPort`.
  - The scratch work is in memory, not in `tmp/`: the mesh and the thumbnail are built and checked before the photos are deleted and before anything final is written.
  - A mesh failure is **not retryable**: the mannequin is deterministic, so a retry would fail the same way. On every terminal failure (no person, bad mesh, a missing photo) the photos are deleted first.
  - The three circumferences and the neck are **estimated** from the front widths, not measured; the user's own typed measurements win. See decision 0002 and the docstring of `pose_measurement_estimator.py`.
  - Registering this job makes the worker consume the whole `avatar` queue, so an `avatar:render-try-on` job fails at once with "No handler" (try-on is deferred; the platform has an off switch).

### 5.4 `avatar:render-try-on` (`AvatarRenderTryOnData` → `AvatarRenderTryOnResult`)

- **Platform:** requires a READY avatar and non-empty outfit; one active try-on per user + outfit; caches the result per user + outfit + `output` + `pose`. Accepts keys **only inside** `users/{userId}/outfits/{outfitId}/try-on/{jobId}/`; otherwise it silently skips the cache write.
- **Approach:** **deferred, no free path (2026-12-05).** If it is ever funded: a 2D virtual try-on first (Replicate IDM-VTON over REST with `httpx`, about $0.024 per run, non-commercial licence; **gated** on a quality check with a mannequin render, see the decision note; `REPLICATE_API_TOKEN` exists in settings) returning `previewKey` with `sceneKey: null`; a 3D scene (`scene.glb`) only when garment meshes exist (`meshKey` is nullable until `garment:generate-3d` ships).
- **Ports:** `TryOnRendererPort` (avatar image/mesh + garment images → preview image bytes). The avatar mesh is a `.glb`: the renderer needs a front-view image of the avatar; decide whether `avatar:generate`'s thumbnail is enough or a render step is needed.
- **Result:** `modelVersion` (provider + version), `fileSizeBytes`, `durationMs` measured by the handler.
- **Failures:** missing key → `INPUT_ASSET_MISSING`; provider failure → `MESH_GENERATION_FAILED` retryable then coded.
- **Privacy/cost:** the avatar and garment images go to a third party: through the adapter only, minimum data, cost per job logged.
- **Depends on:** `garment:process` (processed images) and `avatar:generate` (avatar asset).

### 5.5 `garment:generate-3d` (`GarmentGenerate3dData` → `GarmentGenerate3dResult`)

- **Platform:** contract and queue exist, behind the platform's Stage 1.5 flag. **Not verified:** whether any platform code enqueues it today; check before investing.
- **Ports:** `GarmentMeshGeneratorPort` (image bytes + measurements → `.glb` + texture bytes). Provider: Replicate (hosted), **deferred, no free path**. Writes `model.glb`, `texture.jpg`, `model-thumb.webp` under the garment folder; reports `polyCount`, `fileSizeBytes`.
- **Failures:** `MESH_GENERATION_FAILED`, `INPUT_ASSET_MISSING`.

### 5.6 `catalog:process` (`CatalogProcessData` → `CatalogProcessResult`)

- **Platform:** the contract is bumped (1.2.0); the vendor module and a `catalog` listener are **not built** (the API's `QueueEventsListener` watches `garment`, `avatar`, `outfit` only).
- **Approach:** reuse the `garment:process` pipeline classes with vendor paths (`vendors/{vendorId}/catalog/{catalogItemId}/`); treat `vendorHints` as evidence only (the platform keeps vendor-supplied values); optional 3D → `asset3d`; `extra` for output with no typed field.
- **Gate:** do not register this handler (and so do not consume `catalog`) until the platform listens, or results are never persisted.
- **Built (2026-12-28, BL-118), not registered:** `worker/jobs/handlers/catalog_process.py`, on the pipeline now shared with `garment:process` (`worker/jobs/garment_image.py`). It writes `processed.png` then `thumb.webp` inside `vendors/{vendorId}/catalog/{catalogItemId}/` and refuses an original outside that folder (`INPUT_ASSET_MISSING`). `vendorHints` never reach a model and are not copied into the result. `options.generate3d` is not honoured: `asset3d` is null (no mesh generator). To switch it on once BL-054 has merged, see the docstring of `worker/dependencies/catalog_process.py`; the platform's real payload should replace the contract-only fixture then. The generated `VendorHints` model rejects partial or empty hints (`PROGRESS.md` §2): fix that before the platform sends them.

### 5.7 `body:measure` (`BodyMeasureData` → `BodyMeasureResult`)

- **Platform:** producer and listener exist (platform PR #99, 2026-11-01): `POST /users/me/body-metrics/detect` enqueues it, `body` is in `LISTENED_QUEUES`, and a result handler writes the measured columns. It sends `A4_PAPER` or `CREDIT_CARD` (never `NONE`), `declaredHeightCm` only from a height the user typed, and photos under `tmp/body-photos/{userId}/{jobId}/` (the platform also deletes that folder on every terminal outcome). It rejects a result with confidence below 0.5 (placeholder floor) or any value outside the manual bounds, as a whole. Not needed for the live avatar flow (§5.3), but a user-facing endpoint now feeds it.
- **If it is ever built:** landmarks + reference-object calibration (`A4_PAPER`, `CREDIT_CARD`, `NONE` with `declaredHeightCm`), circumferences, then delete both photos and attest. Failures: `LANDMARKS_NOT_FOUND`, `REFERENCE_OBJECT_NOT_FOUND`, `INPUT_ASSET_MISSING`. Share the landmark adapter with §5.3.

---

## 6. Definition of Done for a Handler

- [ ] Port + adapter + handler + wiring, with no layering violation (`jobs → ports ← adapters`)
- [ ] Output keys come from the payload; a test pins them to the platform's expected folders
- [ ] Tests: success, each coded failure, retry before last attempt, coded `FAILED` on last attempt, re-run idempotence, sensitive-data deletion where it applies
- [ ] Contract check and suite green on Python 3.12
- [ ] Integration rig run for the flow, or "Not verified" stated
- [ ] No mock result anywhere on the production path
- [ ] `PROGRESS.md`, `.env.example`, compose files and `AGENT_GUIDELINES.md` §7 updated
