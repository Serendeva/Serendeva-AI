# Séréndeva AI — Contracts & Events (consumer view)

> The queue contract as the **AI worker** implements it. The platform owns the contract: the canonical text is `serendeva-platform/AGENTS/CONTRACTS_AND_EVENTS.md`, and the machine-readable truth is the JSON Schema artifact vendored at `shared/contracts/platform.schema.json`. This document explains how this repo consumes it. If it disagrees with the platform's, the platform wins and this file is stale.

---

## 1. Principles

1. **One contract, two implementations.** The platform defines every shape once in Zod (`packages/types/contracts.ts`) and exports JSON Schema. This repo validates against that schema and generates Pydantic models from it. Nobody re-types a payload by hand.
2. **Versioned.** `CONTRACT_VERSION` is semver. Additive change = minor/patch; breaking change = **major**. The worker accepts any message whose *major* equals its pinned major, and ignores unknown additive fields.
3. **Names are fixed.** Queue names, job types, error codes and R2 key paths are constants of the contract, not configuration.
4. **The queue is the API.** There is no HTTP contract between the repos for normal operation. The one HTTP path (the signed callback) is a fallback (§7).
5. **At-least-once everywhere.** A job may be delivered twice; a result may be reported twice. Both sides are idempotent.

---

## 2. Where Things Live

| Artifact | Path | Edited by hand? |
|---|---|---|
| Vendored schema (copied byte-for-byte from the platform) | `shared/contracts/platform.schema.json` | **No** — replace with the platform's file |
| Provenance (platform commit, version, SHA-256) | `shared/contracts/source.json` | Yes, when re-vendoring |
| Generated Pydantic models | `shared/contracts/generated.py` | **No** — `python scripts/generate_contract_models.py` |
| Validation, version checks, conversion | `shared/contracts/base.py` | Yes |
| Job registry, `parse_job`, `build_result`, `build_failure` | `shared/contracts/jobs.py` | Yes (registry must match the platform's) |
| Public exports | `shared/contracts/__init__.py` | Yes |
| Back-compat outfit helpers | `shared/contracts/outfit.py` | Rarely |
| Registry-vs-artifact test | `tests/worker/test_registry_matches_platform.py` | Yes |

Current pinned contract: **1.2.0**.

---

## 3. Queues & Job Types

The platform declares these in `packages/types/contracts.ts`; `JOB_SPECS` in `shared/contracts/jobs.py` mirrors them and a test fails if the artifact and the registry disagree.

| Queue | Concurrency | Job type (= BullMQ job name) | Handler |
|---|---|---|---|
| `garment` | 2 | `garment:process` | registered (needs the model weights); first rig run pending |
| `garment` | 2 | `garment:generate-3d` | pending |
| `body` | 1 | `body:measure` | pending |
| `avatar` | 1 | `avatar:generate` | pending |
| `avatar` | 1 | `avatar:render-try-on` | pending |
| `outfit` | 4 | `outfit:recommend` | **built** |
| `catalog` | 2 | `catalog:process` | pending (Stage 2) |
| `platform` | — | API-internal (e.g. retention sweeps) | **never consumed here** |

Rules:

- The job **name** is `job.name`; the envelope has no `type` on input. Dispatch on the name *before* picking a parser.
- Jobs are keyed by `jobId == BullMQ job.id == ProcessingJob.id`. The envelope's `jobId` is checked against `job.id`; a mismatch is a permanent failure (it means the message was not produced by the platform's enqueue path).
- The worker **must not** consume the `platform` queue.

---

## 4. Envelopes

### 4.1 Input envelope (`job.data`)

| Field | Type | Meaning |
|---|---|---|
| `contractVersion` | semver string | Platform's contract version when enqueued |
| `jobId` | string | Equals `job.id` |
| `traceId` | string | Correlation id; log it, return nothing derived from it |
| `userId` | string | Owner; used for R2 key authorization context, never logged with keys |
| `enqueuedAt` | ISO-8601 UTC | Informational |
| `data` | object | Per-job-type input (§5) |

### 4.2 Result envelope (BullMQ return value)

| Field | Type | Meaning |
|---|---|---|
| `contractVersion` | semver string | The version this worker built the result with |
| `jobId` | string | Echo of the input |
| `type` | job type | The job type processed |
| `status` | `COMPLETED` \| `FAILED` | Domain status (not BullMQ's state) |
| `entityId` | string \| null | Primary entity the result concerns, when applicable |
| `result` | object \| null | Per-job-type result; `null` iff `FAILED` |
| `error` | `{code, message, retryable}` \| null | `null` iff `COMPLETED` |
| `startedAt`, `finishedAt` | ISO-8601 UTC `Z` | `finishedAt >= startedAt` |
| `workerVersion` | string | e.g. `serendeva-ai@0.1.0` |

Consistency rules the JSON Schema cannot express, enforced by `build_result` / `build_failure` / `parse_result`:

- `COMPLETED` ⇒ `result` present, `error` null. `FAILED` ⇒ `result` null, `error` present.
- Timestamps are normalised to UTC with a trailing `Z` (the platform's Zod `datetime()` rejects offsets such as `+00:00`).
- Numbers must be finite.
- Messages use the contract's **camelCase** aliases on the wire; Python attributes are snake_case.

### 4.3 Validation layering

Every inbound message goes through **two** validators on purpose:

1. **JSON Schema** (`validate`) — catches type coercion (`"5"` for `5`), missing required fields, and the difference between "required but nullable" and "optional", which Pydantic would blur.
2. **Generated Pydantic model** — gives handlers typed access.

Errors name the field path and rule only, never the offending value (it may be user data).

---

## 5. Per-Job Data (pointers; the schema is authoritative)

Field lists are **not** copied here (they drift). Open the generated model named below, or the platform's `AGENTS/CONTRACTS_AND_EVENTS.md` section. What this table adds is what the schema cannot say. The build recipe for each job is in [`HANDLER_GUIDE.md`](./HANDLER_GUIDE.md).

| Job type | Input model → result model | Platform spec | Result keys the API accepts | Failure codes that apply |
|---|---|---|---|---|
| `garment:process` | `GarmentProcessData` → `GarmentProcessResult` | §3.2 | `processedImageKey`, `thumbnailKey` under `users/{userId}/garments/{garmentId}/` | `INPUT_ASSET_MISSING`, `BG_REMOVAL_FAILED`, `CLASSIFICATION_LOW_CONFIDENCE` |
| `garment:generate-3d` | `GarmentGenerate3dData` → `GarmentGenerate3dResult` | §3.3 | `meshKey`, `textureKey`, `thumbnailKey` under the same garment folder | `INPUT_ASSET_MISSING`, `MESH_GENERATION_FAILED` |
| `body:measure` | `BodyMeasureData` → `BodyMeasureResult` | §3.4 | none (measurements only); **must** report `photosDeleted` | `INPUT_ASSET_MISSING`, `LANDMARKS_NOT_FOUND`, `REFERENCE_OBJECT_NOT_FOUND` |
| `avatar:generate` | `AvatarGenerateData` → `AvatarGenerateResult` | §3.5 | `meshKey`, `thumbnailKey` under `users/{userId}/avatar/{avatarId}/`; **must** report `photosDeleted` | `INPUT_ASSET_MISSING`, `LANDMARKS_NOT_FOUND`, `MESH_GENERATION_FAILED` |
| `avatar:render-try-on` | `AvatarRenderTryOnData` → `AvatarRenderTryOnResult` | §3.6 | `previewKey`, `sceneKey`, `thumbnailKey` **inside** `users/{userId}/outfits/{outfitId}/try-on/{jobId}/` | `INPUT_ASSET_MISSING`, `MESH_GENERATION_FAILED` |
| `outfit:recommend` | `OutfitRecommendData` → `OutfitRecommendResult` | §3.7 | none | none (empty `outfits` is a valid success) |
| `catalog:process` | `CatalogProcessData` → `CatalogProcessResult` | §3.8 | every key inside `vendors/{vendorId}/catalog/{catalogItemId}/` | as `garment:process` (+ `MESH_GENERATION_FAILED` when `generate3d`) |

Behaviours the schema does not express:

- **Keys outside the expected folder are discarded by the platform.** The try-on handler skips the cache write (and the user never sees the render) when any returned key is outside its job folder; the catalog handler does the same. A handler that "succeeds" with the wrong key path is a silent failure.
- **Low classification confidence is a success, not a failure.** The platform trusts a classification only when `confidence >= 0.6` (`garment-result.handler.ts`); below that it leaves the category empty for the user to confirm. So a low-confidence result is a `COMPLETED` envelope with an honest `confidence`. `CLASSIFICATION_LOW_CONFIDENCE` is for "could not classify at all".
- **`avatar:generate` may carry body photos.** The photo-based flow sends `bodyPhotoKeys` (front first, side second, positional, under `tmp/body-photos/`) and may send `measurements: {}`. The measurements-only flow sends `bodyPhotoKeys: null`. The job must delete the photos it was given and attest it (`photosDeleted`).
- **`body:measure` is enqueued by the platform** since 2026-11-01 (`POST /users/me/body-metrics/detect`, platform PR #99): front and side photos under `tmp/body-photos/{userId}/{jobId}/`, `referenceObject` of `A4_PAPER` or `CREDIT_CARD` (the platform does not accept `NONE`), `declaredHeightCm` only when the user typed their own height. The platform deletes that photo folder itself on every terminal outcome, whatever `photosDeleted` says; the worker must still delete the photos and attest. With no handler yet the jobs wait in the `body` queue (`PROGRESS.md` §3).
- **Oversized `outfit:recommend` snapshots:** there is no R2 pointer. The platform producer keeps the payload under 100 KB (garment cap, then a 90 KB byte budget), so the worker always receives the full snapshot in `data`. A payload shape outside the schema is rejected as malformed.
- `OutfitRecommendData.user`, `.garments`, `.recentOutfits` and `.catalogCandidates` are open objects in the schema. Their real shape is the platform's §3.7 snapshot (garment `id`, `category`, `style`, `primaryColor`, `season`, `lastWornAt`, `wearCount`, `isFavorite`; `user.preferences.preferredStyles` / `dislikedColors`). Read them defensively and cover them with fixtures taken from the platform's builder.

---

## 6. R2 Key Scheme & Write Ordering

The worker's credential is scoped to three prefixes. `R2ObjectStore` also guards them in code and rejects `..` segments, so a bug cannot reach `public/` or any other prefix. The scheme is the platform's (`AGENTS/CONTRACTS_AND_EVENTS.md` §6); this is the part the worker touches.

| Key | Content | Worker access |
|---|---|---|
| `users/{userId}/garments/{garmentId}/original.{ext}` | raw upload (client, signed URL) | read |
| `users/{userId}/garments/{garmentId}/processed.png` | background removed | write |
| `users/{userId}/garments/{garmentId}/thumb.webp` | thumbnail | write |
| `users/{userId}/garments/{garmentId}/model.glb`, `texture.jpg`, `model-thumb.webp` | 3D garment (`garment:generate-3d`) | write |
| `users/{userId}/avatar/{avatarId}/model.glb`, `thumb.webp` | avatar | write, **last** |
| `users/{userId}/outfits/{outfitId}/try-on/{jobId}/preview.webp`, `scene.glb`, `thumb.webp` | try-on render | write |
| `tmp/body-photos/{userId}/{jobId}/front`, `side` (extension chosen by the platform's sanitiser: read it from the payload key) | transient body photos | read, **then delete** |
| `tmp/jobs/{jobId}/input.json` | oversized job payload (not implemented yet) | read |
| `vendors/{vendorId}/catalog/{catalogItemId}/original.{ext}`, `processed.png`, `thumb.webp`, `model.glb`, `texture.jpg`, `model-thumb.webp` | catalog assets | read original, write the rest |
| `tmp/` scratch (job-scoped, for example `tmp/{userId}/…`) | intermediate files | read/write; lifecycle-expired |

`tmp/exports/…` belongs to the platform's data export; the worker never touches it.

**Always build the output key from the payload** (ids and keys the platform sent), never from a template you typed: the platform checks the returned keys against the folder it expects.

**Ordering rule for the avatar:** `model.glb` and `thumb.webp` are the *commit point*. The key is the same for every attempt of the same avatar, and the user's previous avatar stays in use if an attempt fails. Do all fallible work first (build and verify in a job-scoped scratch location), write the final objects last, and write nothing afterwards that can fail. If the worker crashes after the upload but before returning, the re-run overwrites the same keys and produces the same result.

The worker never receives or stores a signed URL: it speaks keys, the platform signs when the client needs to read.

---

## 7. Result Channels

| Channel | Role | Status |
|---|---|---|
| **BullMQ return value** → platform `QueueEvents` `completed` | **Primary.** | In use |
| BullMQ failure (raise) → `failed` | Retry / `WORKER_FAILED` after last attempt | In use |
| **Signed HTTP callback** → `POST {PLATFORM_API_URL}/internal/jobs/:jobId/callback` | **Fallback** for rich side effects the return value cannot carry | Client built and tested; not used by any handler |

Callback specifics:

- Path is **outside** `/api/v1`.
- Signature: `hex( HMAC-SHA256( INTERNAL_SERVICE_SECRET, "${timestamp}.${rawBody}" ) )`, where `rawBody` is the exact bytes sent.
- Headers: `X-Serendeva-Signature`, `X-Serendeva-Timestamp` (Unix seconds).
- Replay window: the platform rejects a timestamp more than 300 s from its clock. Keep the worker clock NTP-synced.
- Body ≤ 1 MB.
- The secret must equal the API's `INTERNAL_SERVICE_SECRET`. An empty secret must refuse to sign.

`PlatformCallbackClient` (`worker/adapters/platform_callback/client.py`) signs and posts; a timing-safe verify on the platform side means a wrong secret is a 401, never a silent drop.

---

## 8. Error Codes

Worker-reportable codes come from the artifact (`WORKER_ERROR_CODES`):

| Code | Meaning | Retryable | User-facing outcome |
|---|---|---|---|
| `INPUT_ASSET_MISSING` | An input key does not exist in R2 | No | Re-upload |
| `BG_REMOVAL_FAILED` | Background removal produced no usable cut-out | Sometimes | Retry / retake |
| `CLASSIFICATION_LOW_CONFIDENCE` | Could not classify at all. A merely *uncertain* classification is a `COMPLETED` result with a low `confidence` (the platform leaves the category for the user to confirm below 0.6) | No | Retake photo |
| `LANDMARKS_NOT_FOUND` | No usable body landmarks | No | Retake with full body in frame |
| `REFERENCE_OBJECT_NOT_FOUND` | Calibration object not detected | No | Retake with the object visible |
| `MESH_GENERATION_FAILED` | 3D generation failed | Yes (transient) | Try again |
| `CONTRACT_VERSION_MISMATCH` | Message major ≠ worker major | No | Platform/worker version skew — ops alert |

Platform-only codes (`WORKER_FAILED`, `JOB_TIMEOUT`, quota/validation codes…) are never produced by this repo. `WORKER_FAILED` is what the platform records when BullMQ reports a failure with no coded envelope.

Messages attached to codes are **fixed strings per code** (see `AGENT_GUIDELINES.md` §2.3). No keys, no user ids, no measurements, no exception text.

---

## 9. Retry & Idempotency Contract

| Property | Value | Owner |
|---|---|---|
| Attempts per job | 3 | Platform (BullMQ default job options) |
| Backoff | exponential, 5 s base (5 s, 10 s, 20 s) | Platform |
| Worker lock / stall behaviour | BullMQ defaults (30 s lock, auto-renew) | Worker must not block the event loop |
| Retryable failures | Raise (`RetryableJobError`) until the last attempt, then return coded `FAILED` | Worker |
| Non-retryable failures | Return coded `FAILED` immediately | Worker |
| Bad message | Raise `UnrecoverableError` | Worker |
| Duplicate delivery | Must be harmless | Worker (deterministic keys) + platform (idempotent state machine) |

How the worker knows the last attempt: `attempts_made + 1 >= max_attempts`, with `max_attempts` taken from the job's own options (falling back to 3).

---

## 10. Changing the Contract

You do not change it here. Follow `REPOSITORY_MANAGEMENT.md` §6:

1. Propose in the platform repo (`packages/types/contracts.ts`), bump `CONTRACT_VERSION`, regenerate its schema.
2. Copy `contracts.schema.json` byte-for-byte to `shared/contracts/platform.schema.json`.
3. Update `source.json` (platform commit, version, SHA-256).
4. `python scripts/generate_contract_models.py` (fails if hash/version disagree with `source.json`).
5. Adapt `JOB_SPECS` if a job type was added, the handler(s), and tests; `test_registry_matches_platform.py` must pass.
6. Note the bump in `PROGRESS.md`.

A **major** bump requires the platform and worker to be deployed together; until then the old worker answers `CONTRACT_VERSION_MISMATCH`, which is the intended loud failure.
