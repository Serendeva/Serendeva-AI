commit 8a9994206331988c337f450dfc871692ab5347d9
Author: chama-perera <chamathperera200369@gmail.com>
Date:   Thu Nov 26 15:48:59 2026 +0530

    Add FashionCLIP model integration and tests
    
    - Implemented FashionCLIP model for garment classification with ONNX runtime

diff --git a/.env.example b/.env.example
index a75f891..c7e4b74 100644
--- a/.env.example
+++ b/.env.example
@@ -43,4 +43,8 @@ FIM_SERVICE_URL=http://localhost:8001
 
 # Adapter selection
 CLASSIFIER_ADAPTER=claude
+
+# Local model files (TECH_STACK.md §3.2): <dir>/<model>/<version>/<file>. Fill with
+# scripts/fetch_model_weights.py. On a Mac use the repo's git-ignored folder: MODEL_WEIGHTS_DIR=weights
+MODEL_WEIGHTS_DIR=/opt/serendeva/weights
 SCORER_ADAPTER=rule   # rule | mock
diff --git a/AGENTS/FOLDER_STRUCTURE.md b/AGENTS/FOLDER_STRUCTURE.md
index 1b8415e..2a62750 100644
--- a/AGENTS/FOLDER_STRUCTURE.md
+++ b/AGENTS/FOLDER_STRUCTURE.md
@@ -18,7 +18,7 @@ serendeva-ai/
 ├── shared/                  Foundation used by worker/ and fim/
 ├── worker/                  Worker service: queue consumer + pipelines + health (port 8000)
 ├── fim/                     Fashion Intelligence Model service (port 8001, optional)
-├── scripts/                 Developer scripts (contract generator, object-store check)
+├── scripts/                 Developer scripts (contract generator, object-store check, model download, classifier evaluation)
 ├── tests/                   Mirrors the source tree
 ├── Dockerfile.worker  Dockerfile.fim
 ├── docker-compose.yml       Dev: Redis + worker (+ fim profile)
diff --git a/AGENTS/HANDLER_GUIDE.md b/AGENTS/HANDLER_GUIDE.md
index f2cbf74..e9e0c3e 100644
--- a/AGENTS/HANDLER_GUIDE.md
+++ b/AGENTS/HANDLER_GUIDE.md
@@ -77,7 +77,7 @@ Each plan: what the platform does today, what to build, the write order, failure
 
 - **Platform:** enqueues it on every garment upload; applies the result idempotently; treats `classification.confidence < 0.6` as "do not trust": the category stays empty for the user to confirm. It expects both keys inside `users/{userId}/garments/{garmentId}/`.
 - **Port(s):** `BackgroundRemoverPort` (bytes → cut-out PNG bytes), `ClothingClassifierPort` (image bytes → a typed value for `Classification`), a pure helper for thumbnails and dominant colours (Pillow + scikit-learn K-Means; colour names via `webcolors` are not required by the contract, it carries hex).
-- **Adapters:** Phase 1 classifier = Claude Vision (`anthropic`, ask before adding). Background removal is **an open decision**: the stack lists SAM or a hosted segmentation service for Phase 2 and names no Phase 1 provider. Decide (a hosted API, or a light local model) before building.
+- **Adapters:** classifier = **FashionCLIP 2.0, local** (`worker/adapters/fashion_clip/`, owner decision 2026-11-26: no paid API; Claude stays possible later behind the same port). Category = the contract category whose labels together are most likely, confidence = that probability, tag = closest label, style only when one is clearly ahead, fabric = null. Labels in `labels.py`; tune with `scripts/evaluate_garment_classifier.py`. Background removal is **an open decision**: the stack lists SAM or a hosted segmentation service for Phase 2 and names no Phase 1 provider. Decide (a hosted API, or a light local model) before building.
 - **Steps:** read `originalImageKey` → remove background → classify (on the cut-out) → thumbnail (WebP, ≤ 200 KB per the platform's key notes) → write `processed.png` then `thumb.webp` → return keys + classification (+ `detectedMeasurements: null` until a method exists).
 - **Failures:** missing original → `INPUT_ASSET_MISSING` (non-retryable); cut-out empty → `BG_REMOVAL_FAILED`; provider 5xx or timeout → retryable. A confident-but-low result is a **success** with its true `confidence`; use `CLASSIFICATION_LOW_CONFIDENCE` only when nothing usable came back.
 - **Privacy:** garment images may go to the classification provider only through its adapter; send the minimum (the cut-out, no ids).
diff --git a/AGENTS/TECH_STACK.md b/AGENTS/TECH_STACK.md
index cdb77e4..e635c00 100644
--- a/AGENTS/TECH_STACK.md
+++ b/AGENTS/TECH_STACK.md
@@ -34,7 +34,7 @@ Why BullMQ and not something Python-native (Celery/RQ/Arq)? The queue is the **c
 
 | Capability | Library / model | Phase | Status |
 |---|---|---|---|
-| Clothing classification | **Claude Vision** (`anthropic` `0.40.0`) | 1 | adapter planned |
+| Clothing classification | **FashionCLIP 2.0**, local ONNX (`onnxruntime` `1.31.1`, `tokenizers` `0.23.3`); owner decision 2026-11-26: no paid API | 1 | adapter built, not wired yet |
 | Body landmarks | **MediaPipe** `0.10.18` | 1 | adapter planned |
 | Image ops | **OpenCV (headless)** `4.10.0.84`, **Pillow** `11.0.0` | 1 | planned |
 | Mesh / `.glb` | **Open3D** `0.18.0` | 1 | planned |
@@ -59,9 +59,9 @@ The phase plan (`architecture.md` §"three phases") is: **Phase 1** — managed
 
 ### 3.2 Model weights and hosted models (policy)
 
-This is the authoritative policy for every model the worker uses (G7). **No local model is chosen yet**: the
-manifest below stays empty until the first one is, together with its adapter (open owner decisions:
-background-removal provider, avatar mesh method; `HANDLER_GUIDE.md` §5). It describes rules, not a loader:
+This is the authoritative policy for every model the worker uses (G7). The first local model is FashionCLIP
+(garment classifier, 2026-11-26); every other model is still open (background-removal provider, avatar mesh
+method; `HANDLER_GUIDE.md` §5). It describes rules, not a loader:
 each adapter loads its own model.
 
 **Two kinds of model, handled differently:**
@@ -100,11 +100,18 @@ each adapter loads its own model.
 9. **Updating.** A new version is a new directory, a new manifest row and a new `modelVersion`. Never overwrite a
    file in place: results must stay traceable to the exact weights that produced them.
 
-**Manifest of local weights** (empty: no local model is in use)
+**Manifest of local weights** (the same values live in code: `worker/adapters/fashion_clip/weights.py`)
 
 | Model | Version / revision | Source URL | File | Size | SHA-256 | Licence | Adapter |
 |---|---|---|---|---|---|---|---|
-| none yet | | | | | | | |
+| FashionCLIP 2.0 | `7e3ba62` (`7e3ba62ce16b379a1ab479346b66f192e76f51b7`) | `https://huggingface.co/patrickjohncyh/fashion-clip/resolve/<revision>/onnx/model.onnx` | `model.onnx` | 605,804,513 B | `dc4c724479e49d1da9598969125353113a341bd4fd5a1dbc7d528d3f1545bba9` (Hugging Face's own) | MIT (`THIRD_PARTY_NOTICES.md`) | `worker/adapters/fashion_clip/` |
+| FashionCLIP 2.0 | `7e3ba62` | `…/resolve/<revision>/onnx/tokenizer.json` | `tokenizer.json` | 2,224,119 B | `f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd` | MIT | same |
+| FashionCLIP 2.0 | `7e3ba62` | `…/resolve/<revision>/onnx/preprocessor_config.json` | `preprocessor_config.json` | 468 B | `5df7e578c37e907a431daf47fd592fc49fa50d23ed4c41285a0a34a58a9d2e06` | MIT | same |
+
+FashionCLIP is **mounted, not baked** (rule 6): at 606 MB it would more than double the image. `scripts/fetch_model_weights.py`
+downloads it (resumable, SHA-256 checked before the file is moved into place); the adapter checks every SHA-256 again
+when it loads (about 1 s). `ORT_DISABLE_TELEMETRY=1` is set in the image and by the adapter: onnxruntime's usage
+telemetry never starts.
 
 ---
 
diff --git a/Dockerfile.worker b/Dockerfile.worker
index 5c5f57a..aa78333 100644
--- a/Dockerfile.worker
+++ b/Dockerfile.worker
@@ -3,10 +3,13 @@
 # Base matches the deploy target in SYSTEM_ARCHITECTURE.md (python:3.12-slim, CPU-only at MVP).
 FROM python:3.12-slim AS base
 
+# ORT_DISABLE_TELEMETRY: onnxruntime (garment classifier) would otherwise start its usage telemetry;
+# nothing leaves the worker.
 ENV PYTHONDONTWRITEBYTECODE=1 \
     PYTHONUNBUFFERED=1 \
     PIP_NO_CACHE_DIR=1 \
-    PIP_DISABLE_PIP_VERSION_CHECK=1
+    PIP_DISABLE_PIP_VERSION_CHECK=1 \
+    ORT_DISABLE_TELEMETRY=1
 
 WORKDIR /app
 
diff --git a/PROGRESS.md b/PROGRESS.md
index c6f8ff2..d24d2d7 100644
--- a/PROGRESS.md
+++ b/PROGRESS.md
@@ -2,7 +2,7 @@
 
 > Living tracker. **Read before starting; update when you finish.** Tick a box only when the work is done **and verified** (say how in the changelog). `AGENTS/` describes the intended design; this file says where reality is. How to build each remaining handler: `AGENTS/HANDLER_GUIDE.md`.
 
-**Last updated:** 2026-11-24 · Contract pinned: **1.2.0** (platform `develop` @ `801d219`) · Target runtime: **Python 3.12** · Branch with the current work: `feature/SEV-0-worker-groundwork` (local, not pushed)
+**Last updated:** 2026-11-26 · Contract pinned: **1.2.0** (platform `develop` @ `801d219`) · Target runtime: **Python 3.12** · Branch with the current work: `feature/SEV-0-garment-process-pipeline` (local, not pushed)
 
 Platform release candidate: **2026-12-11** (`serendeva-platform/PROGRESS.md`).
 
@@ -15,7 +15,7 @@ Platform release candidate: **2026-12-11** (`serendeva-platform/PROGRESS.md`).
 | Foundation: layout, config, logging, exceptions, Docker, compose | **Done** |
 | Contract & queue plumbing: schema vendoring, generated models, registry, parse/build, dispatcher + retry protocol, BullMQ consumer, health | **Done**; verified locally against the real API, Postgres and Redis for one job type |
 | Handlers | **1 of 7 exists** (`outfit:recommend`), and it ranks with the **rule-based scorer** (`fim-rules-1.0.0`) and explains each outfit from the factors that scored it |
-| Real models / providers (Claude Vision, MediaPipe, mesh, try-on, background removal) | **None built**; the adapter folders are empty |
+| Real models / providers | **FashionCLIP** garment classifier built and run on real photos (local, 2026-11-26), not wired yet; background removal, MediaPipe, mesh, try-on: none built |
 | Storage | R2 adapter written, unit-tested and **run once against a real staging bucket** (2026-11-14); repeatable check `scripts/verify_object_store.py` (2026-11-18); no registered handler uses it yet |
 | Quality gates (CI, lint, types, structured logs) | CI workflow **added, not yet run on GitHub** (2026-11-18); lint, types and structured logs not built |
 
@@ -61,7 +61,7 @@ Build order and per-job recipes: `AGENTS/HANDLER_GUIDE.md` §3 and §5. "Platfor
 
 | Order | Job type | Queue | Handler | Platform today | Needs |
 |---|---|---|---|---|---|
-| 1 | `garment:process` | `garment` | [ ] handler + tests built (2026-11-05), **not registered** | Enqueued on every upload; listens; trusts classification only at confidence ≥ 0.6 | Real adapters for `BackgroundRemoverPort` (provider undecided), `GarmentClassifierPort` (Claude), `GarmentImagingPort` (Pillow + scikit-learn); then register in `dependencies/queue.py` |
+| 1 | `garment:process` | `garment` | [ ] handler + tests built (2026-11-05), **not registered** | Enqueued on every upload; listens; trusts classification only at confidence ≥ 0.6 | Real adapters for `BackgroundRemoverPort` (provider undecided), `GarmentClassifierPort` (FashionCLIP, built 2026-11-26), `GarmentImagingPort` (Pillow + scikit-learn, built); then register in `dependencies/queue.py` |
 | 2 | `outfit:recommend` | `outfit` | [x] built, rule-based scoring and reasoning | Enqueued; listens; persists outfits; push | Tune the weights against real wardrobes; Phase 2 scorer (Polyvore GNN) |
 | 3 | `avatar:generate` | `avatar` | [ ] | Enqueued for the photo-based and measurements-based flows; listens | MediaPipe landmarks, mesh builder (design undecided), photo deletion + `photosDeleted`, final keys written last |
 | 4 | `avatar:render-try-on` | `avatar` | [ ] | Enqueued; listens; accepts keys only inside the try-on job folder | Try-on provider (Replicate IDM-VTON planned); needs 1 and 3 |
@@ -83,7 +83,7 @@ Build order and per-job recipes: `AGENTS/HANDLER_GUIDE.md` §3 and §5. "Platfor
 - [x] Slot-aware combination builder (`fim/usecases/outfit_candidates.py`, BL-105; bounded, deterministic, `max_results` honoured; verified in the Python 3.12 container, see changelog 2026-11-14)
 - [x] Rule-based scorer (`fim/adapters/rule_based/`, BL-106): colour harmony, occasion formality, style coherence, weather, season, preferred styles, disliked colours, repetition, under-worn and favourite; diversity in `usecases/outfit_selection.py`; selected by `SCORER_ADAPTER` (default `rule`)
 - [x] Real `reasoning` text built from the scorer's reasons (BL-107; the generic sentence remains only for a scorer with nothing decisive to say, such as the mock)
-- [ ] Claude Vision classifier adapter
+- [x] Garment classifier adapter: **FashionCLIP 2.0, local ONNX** (owner decision 2026-11-26, replaces the planned Claude Vision adapter); run on real photos, not wired yet
 - [x] Typed ports for `garment:process`: `BackgroundRemoverPort`, `GarmentClassifierPort`, `GarmentImagingPort`
 - [x] Imaging adapter `PillowImaging` (WebP thumbnail <= 200 KB, K-Means dominant colours; deterministic, off the event loop)
 - [x] Typed ports for the body, avatar and 3D jobs: `BodyMeasurementEstimatorPort`, `BodyMeshBuilderPort`, `TryOnRendererPort`, `Garment3dGeneratorPort` (no adapters; a mesh-thumbnail renderer port is not defined until rendering is decided)
@@ -92,7 +92,7 @@ Build order and per-job recipes: `AGENTS/HANDLER_GUIDE.md` §3 and §5. "Platfor
 - [ ] MediaPipe landmark adapter
 - [ ] Body mesh builder (Phase 1 design decision)
 - [ ] Try-on renderer adapter
-- [ ] Phase 2 models (FashionCLIP, SAM, Polyvore GNN, SMPL-X)
+- [ ] Phase 2 models (SAM, Polyvore GNN, SMPL-X)
 
 ## 6. Verification Status
 
@@ -128,7 +128,7 @@ Found by reading the code on 2026-11-01; the resolutions are in `AGENTS/HANDLER_
 ## 9. Next Up (in order)
 
 1. Shared groundwork G1–G7 (`HANDLER_GUIDE.md` §2): code done on `feature/SEV-0-worker-groundwork` (storage check, typed ports, fixtures, CI workflow, weights policy). Done 2026-11-24: Docker image build and start, storage check 6/6 against local S3. Still to run: the storage check against real R2 (needs the worker token in a local `.env`) and CI's first run on GitHub.
-2. `garment:process` (blocks every wardrobe upload). Decide the background-removal provider first.
+2. `garment:process` (blocks every wardrobe upload), on `feature/SEV-0-garment-process-pipeline`: imaging adapter brought in, FashionCLIP classifier built. Next: background removal (`rembg`, photo test first), wiring + `GARMENT_PROCESS_ENABLED`, weights mount in compose, full local run. Label tuning needs more test photos (shoes, bags, jackets, sportswear, own phone photos).
 3. Rule-based outfit scorer and the wider recommender port.
 4. CI (G6): merge the workflow and watch its first run.
 5. `avatar:generate`, then `avatar:render-try-on`. Both need owner decisions (mesh approach; try-on provider and budget).
@@ -137,6 +137,7 @@ Open decisions for the owner are collected in `AGENTS/HANDLER_GUIDE.md` §5 (bac
 
 ## 10. Changelog
 
+- 2026-11-26 — Garment classifier: **FashionCLIP 2.0, local** (branch `feature/SEV-0-garment-process-pipeline`; owner decision: no paid API, so not Claude). `worker/adapters/fashion_clip/`: `FashionClipModel` loads the pinned ONNX export once (no PyTorch), encodes every label sentence once, then per garment encodes only the photo (cut-out cropped to its visible pixels, centred on a white square) and compares. Category = the contract category whose labels sum highest, confidence = that sum; tag = closest label; style only at probability ≥ 0.4; fabric null. `FashionClipClassifier` runs it through `run_blocking`. Labels in `labels.py`: a first test put a navy wrap maxi dress at TOP 0.80 ("kurta"); after adding dress shapes it is DRESS 0.89. New `worker/utils/model_weights.py` (layout + size/SHA-256 check, `ConfigurationError` naming model and file), `scripts/fetch_model_weights.py` (resumable, verified before it is moved into place), `scripts/evaluate_garment_classifier.py` (real adapter on a photo folder; `CATEGORY_...` file names give an accuracy count), setting `MODEL_WEIGHTS_DIR`, manifest rows in `TECH_STACK.md` §3.2 (mounted, not baked: 606 MB), `THIRD_PARTY_NOTICES.md` (MIT). New pins `onnxruntime==1.31.1`, `tokenizers==0.23.3` (owner approved; tokenizers also installs `huggingface-hub`, which nothing calls). onnxruntime's usage telemetry is switched off (`ORT_DISABLE_TELEMETRY=1` in the image and in the adapter; without it, it started on import). **Verified** (Linux, worker image, Python 3.12): contract check; 334 passed, 9 skipped, 1 xfailed without the model, 336 passed with it (the opt-in real test also checks that pre-encoded sentences score like the model's own full run); real model on 10 photos: every category right or defensible (the overshirt is TOP 0.60 vs OUTERWEAR; a photo of a top and a skirt worn together says BOTTOM), about 71 ms per photo, load incl. SHA-256 check 1.9 s, peak memory 971 MB. **Not verified:** footwear, accessories, outerwear, activewear, innerwear (no such photos yet); own phone photos; behaviour on real cut-outs (no remover yet); not wired, so no job uses it. Worker image now 872 MB (343 MB before the imaging work; model not included).
 - 2026-11-24 — Storage check run against the local S3 stand-in (adobe/s3mock 5.2.3 on `localhost:9090`, bucket `serendeva-dev`): **6/6 passed**, bucket empty afterwards. First run found two problems. (1) Every upload failed: botocore sends `Expect: 100-continue`, s3mock (Tomcat) answers `HTTP/1.1 100` without a reason phrase, and botocore 1.35.99 only accepts `HTTP/1.1 100 Continue` (`_is_100_continue_status`), so it drops the connection. This would also have broken every worker upload in the local compose stack. Fix: `R2ObjectStore.from_settings` turns the expect header off for plain `http://` endpoints only; real R2 over https is unchanged (tests check both). Note: the "failed" uploads had still landed in the bucket, which is why the check records a key before uploading it. (2) `storage_check._describe` crashed on errors whose `response` is `None` (botocore connection errors) instead of reporting a failed check: fixed, with a test. Then, with `datamodel-code-generator` added to the worker image: contract `--check` OK and 283 passed, 7 skipped, 1 xfailed.
 - 2026-11-24 — Welcome page at `GET /` (owner request; same branch). `worker/routes/home.py` serves the owner's page from `feature/fastapi-skeleton` (`worker/static/index.html`, removed in `d834fde`) with a status strip: name, version, environment, job listener on (queues) / down / off, uptime. Values are HTML-escaped; `Cache-Control: no-store`; no settings values, credentials, job or user data; the Google Fonts preconnect links dropped so the page loads nothing from other sites. Not in the OpenAPI schema; `/health/` stays the probe. Rule in `AGENT_GUIDELINES.md` §2.1 and the table in `OPERATIONS_AND_RELIABILITY.md` §2 updated. **Verified:** 10 new tests pass; full suite inside the worker image (Python 3.12.16, Linux): 279 passed, 7 skipped, 1 xfailed, plus 1 failure that is only the missing dev tool `datamodel-code-generator` in the runtime image (contract files unchanged); rebuilt image answers `GET /` 200 with the status strip and `GET /health/` 200. Also: the Docker image build and container start are now verified (a corrupted local `python:3.12-slim` layer was re-pulled first).
 - 2026-11-18 — Worker groundwork (branch `feature/SEV-0-worker-groundwork`, from `develop` @ `3e6fe60`). **G1/G2:** `scripts/verify_object_store.py` + `worker/utils/storage_check.py` run upload-and-compare, rewrite, delete-then-missing, never-written object and refused prefixes against whatever store the `R2_*` settings name, under a fresh `tmp/storage-check/<id>/` prefix that is always cleaned up; prints no credentials, hosts or keys; exit 0/1/2. **G3:** typed ports `BodyMeasurementEstimatorPort`, `BodyMeshBuilderPort`, `TryOnRendererPort`, `Garment3dGeneratorPort` (shapes taken from the contract; no landmark format and no thumbnail renderer invented); the five pre-contract ports marked `LEGACY`; new `ReferenceObjectNotFoundError` mapped to `REFERENCE_OBJECT_NOT_FOUND`, so every contract error code now has a domain exception (test enforces it). **G4:** `run_blocking` reviewed, unchanged; new test that the event loop keeps running during blocking work. **G5:** job/success/failure fixtures for `avatar:generate` (photo and measurements flows), `avatar:render-try-on` and `body:measure` shaped from the platform producers, and contract-only ones for `garment:generate-3d` and `catalog:process`; provenance in the fixtures README. The two outfit result fixtures said `entityId: "DAILY"`, but the dispatcher sends `null` for outfit jobs: corrected. Found: the generated `VendorHints` model requires fields the schema makes optional, so a `catalog:process` job with `vendorHints: {}` (the schema default) cannot be parsed; documented by a strict xfail test, not fixed (generator change; no producer yet). **G6:** `.github/workflows/ci.yml`: Python 3.12 tests, contract `--check`, worker image build and a `/health/` smoke test; no secrets; drafts and `develop` pushes skipped. **G7:** model-weights policy in `TECH_STACK.md` §3.2; `weights/` and `models/` excluded from the Docker build context. No dependency added. **Verified:** contract check and the suite on Python 3.12.7 (local venv from the pinned requirements): 270 passed, 7 skipped (real-R2, opt-in), 1 xfailed (develop baseline: 213 passed); the new dispatcher-mapping and event-loop tests were seen failing against a broken version; the worker started with `QUEUE_CONSUMER_ENABLED=false` and no reachable Redis and answered `GET /health/` (the CI smoke-test assumption). **Not verified:** Docker image build (Docker not running), the storage check against local S3 or real R2 (no Docker, no `.env`), the CI workflow on GitHub, the container command of `TESTING_AND_VERIFICATION.md` §2.
diff --git a/THIRD_PARTY_NOTICES.md b/THIRD_PARTY_NOTICES.md
new file mode 100644
index 0000000..e26c068
--- /dev/null
+++ b/THIRD_PARTY_NOTICES.md
@@ -0,0 +1,37 @@
+# Third-party notices
+
+Model weights the worker runs but does not ship in this repository. Each is downloaded by
+`scripts/fetch_model_weights.py` from its pinned source (manifest: `AGENTS/TECH_STACK.md` §3.2). Their
+licences require the notices below to accompany any copy.
+
+## FashionCLIP 2.0 (garment classifier)
+
+- Source: <https://huggingface.co/patrickjohncyh/fashion-clip>, revision `7e3ba62ce16b379a1ab479346b66f192e76f51b7`
+  (ONNX export: `onnx/model.onnx`, `onnx/tokenizer.json`, `onnx/preprocessor_config.json`)
+- Paper: Chia et al., "Contrastive language and vision learning of general fashion concepts",
+  *Scientific Reports* (2022), <https://www.nature.com/articles/s41598-022-23052-9>
+- Licence: MIT
+
+```text
+MIT License
+
+Copyright (c) 2023 Patrick John Chia
+
+Permission is hereby granted, free of charge, to any person obtaining a copy
+of this software and associated documentation files (the "Software"), to deal
+in the Software without restriction, including without limitation the rights
+to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
+copies of the Software, and to permit persons to whom the Software is
+furnished to do so, subject to the following conditions:
+
+The above copyright notice and this permission notice shall be included in all
+copies or substantial portions of the Software.
+
+THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
+IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
+FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
+AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
+LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
+OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
+SOFTWARE.
+```
diff --git a/requirements-ai.txt b/requirements-ai.txt
index c1765ca..c21d668 100644
--- a/requirements-ai.txt
+++ b/requirements-ai.txt
@@ -21,11 +21,8 @@ open3d==0.18.0                 # 3D mesh manipulation + .glb export
 # scikit-learn is now in requirements.txt (garment:process colours)
 webcolors==24.11.1             # hex code → colour name mapping
  
-# ── Phase 2 — FashionCLIP (install when ready for Phase 2) ──────────
-# torch==2.5.1                 # PyTorch — 800MB, install last
-# torchvision==0.20.1
-# transformers==4.47.1         # HuggingFace model hub
-# marqo                        # FashionCLIP wrapper by Marqo
+# ── FashionCLIP: now the garment classifier, in requirements.txt (onnxruntime + tokenizers; the ONNX
+# export needs no torch, torchvision or transformers) ──────────────────
  
 # ── Phase 2 — Background Removal (install when building SAM adapter) ─
 # segment-anything==1.0        # Meta SAM — requires torch above
\ No newline at end of file
diff --git a/requirements.txt b/requirements.txt
index a675ac0..ae9f476 100644
--- a/requirements.txt
+++ b/requirements.txt
@@ -38,3 +38,7 @@ boto3==1.35.86                 # S3-compatible client for Cloudflare R2 (worker
 Pillow==11.0.0                 # decode cut-outs, WebP thumbnails
 scikit-learn==1.6.0            # K-Means for dominant garment colours (pulls in scipy, ~100 MB installed)
 numpy==2.5.4                   # pixel arrays; imported directly by the imaging adapter
+
+# ── Local garment classifier (FashionCLIP 2.0, ONNX; weights mounted, see TECH_STACK.md §3.2) ──
+onnxruntime==1.31.1            # runs the ONNX model on CPU (background removal will use it too)
+tokenizers==0.23.3             # turns the label sentences into CLIP tokens (no transformers/torch needed)
diff --git a/scripts/evaluate_garment_classifier.py b/scripts/evaluate_garment_classifier.py
new file mode 100644
index 0000000..d4856f7
--- /dev/null
+++ b/scripts/evaluate_garment_classifier.py
@@ -0,0 +1,95 @@
+"""Run the real FashionCLIP classifier on a folder of garment photos and print what it decides.
+
+For tuning ``worker/adapters/fashion_clip/labels.py``: run it, change a label, run it again, compare.
+It uses the worker's own adapter (same preparation, same labels, same maths), not a copy.
+
+    MODEL_WEIGHTS_DIR=weights python scripts/evaluate_garment_classifier.py ~/Desktop/garments
+
+Name a photo after its true category to get an accuracy count, e.g. ``DRESS_navy-maxi.webp`` or
+``top-polo.jpg`` (the part before the first ``_`` or ``-``, any case). Other names are shown, not counted.
+Photos are read locally and never leave the machine. Photos still have their background here, while the
+pipeline classifies the cut-out, so real results should be at least as good.
+
+Exit code: 0 the run completed, 2 the model files are missing or wrong.
+"""
+from __future__ import annotations
+
+import io
+import re
+import sys
+import time
+from pathlib import Path
+
+ROOT = Path(__file__).resolve().parents[1]
+if str(ROOT) not in sys.path:
+    sys.path.insert(0, str(ROOT))  # so `python scripts/evaluate_garment_classifier.py` works from the repo root
+
+from PIL import Image, ImageOps  # noqa: E402
+
+from shared.exceptions import ConfigurationError, SerendevaException  # noqa: E402
+from worker.adapters.fashion_clip.fashion_clip_classifier import FashionClipModel  # noqa: E402
+from worker.adapters.fashion_clip.labels import CATEGORY_LABELS  # noqa: E402
+from worker.config import Settings  # noqa: E402
+
+PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp"}
+
+
+def expected_category(name: str) -> str | None:
+    prefix = re.split(r"[_\-\s.]", name, maxsplit=1)[0].upper()
+    return prefix if prefix in CATEGORY_LABELS else None
+
+
+def as_png(path: Path) -> bytes:
+    """What the classifier receives in the pipeline is a PNG; upright, as the platform stores it."""
+    buffer = io.BytesIO()
+    ImageOps.exif_transpose(Image.open(path)).save(buffer, format="PNG")
+    return buffer.getvalue()
+
+
+def main(argv: list[str]) -> int:
+    if len(argv) != 1:
+        print(__doc__)
+        return 2
+    photos = sorted(p for p in Path(argv[0]).expanduser().iterdir() if p.suffix.lower() in PHOTO_TYPES)
+    started = time.perf_counter()
+    try:
+        model = FashionClipModel.load(Settings().MODEL_WEIGHTS_DIR)
+    except ConfigurationError as error:
+        print(error)
+        return 2
+    print(f"Model loaded in {time.perf_counter() - started:.1f}s, {len(photos)} photos\n")
+
+    header = f"{'photo':34} {'category':11} {'conf':>5}  {'tag':14} {'style':13} {'ms':>5}  check"
+    print(header)
+    print("-" * len(header))
+    right = counted = 0
+    times: list[float] = []
+    for photo in photos:
+        try:
+            png = as_png(photo)
+            t0 = time.perf_counter()
+            result = model.classify(png)
+            times.append((time.perf_counter() - t0) * 1000)
+        except (OSError, SerendevaException) as error:
+            print(f"{photo.name[:34]:34} skipped ({type(error).__name__})")
+            continue
+        expected = expected_category(photo.name)
+        check = ""
+        if expected:
+            counted += 1
+            right += result.category == expected
+            check = "ok" if result.category == expected else f"WRONG (is {expected})"
+        if result.confidence < 0.6:
+            check += "  (user confirms: below 0.6)"
+        print(f"{photo.name[:34]:34} {result.category:11} {result.confidence:5.2f}  {result.tags[0][:14]:14} "
+              f"{result.style or '-':13} {times[-1]:5.0f}  {check}")
+
+    if times:
+        print(f"\nAverage {sum(times) / len(times):.0f} ms per photo")
+    if counted:
+        print(f"Category right: {right}/{counted} of the photos named after their category")
+    return 0
+
+
+if __name__ == "__main__":
+    sys.exit(main(sys.argv[1:]))
diff --git a/scripts/fetch_model_weights.py b/scripts/fetch_model_weights.py
new file mode 100644
index 0000000..842bca4
--- /dev/null
+++ b/scripts/fetch_model_weights.py
@@ -0,0 +1,88 @@
+"""Download the pinned local model weights and check their SHA-256 (TECH_STACK.md §3.2).
+
+    # on a Mac, into the repo's git-ignored weights/ folder:
+    MODEL_WEIGHTS_DIR=weights python scripts/fetch_model_weights.py
+
+    # on the server, into the folder the worker container mounts read-only:
+    MODEL_WEIGHTS_DIR=/opt/serendeva/weights python scripts/fetch_model_weights.py
+
+A file already present with the right size and SHA-256 is kept. A download goes to ``<file>.part`` and
+resumes from there after an interruption (slow links); it is moved into place only once its SHA-256
+matches, so a broken download can never pass for the model. Prints model, file names and sizes only.
+
+Exit code: 0 every file is in place and verified, 1 a download failed or did not match.
+"""
+from __future__ import annotations
+
+import sys
+import urllib.request
+from collections.abc import Callable
+from pathlib import Path
+from typing import Any
+
+ROOT = Path(__file__).resolve().parents[1]
+if str(ROOT) not in sys.path:
+    sys.path.insert(0, str(ROOT))  # so `python scripts/fetch_model_weights.py` works from the repo root
+
+from worker.adapters.fashion_clip.weights import FASHION_CLIP  # noqa: E402
+from worker.config import Settings  # noqa: E402
+from worker.utils.model_weights import ModelWeights, WeightsFile, matches  # noqa: E402
+
+MODELS: tuple[ModelWeights, ...] = (FASHION_CLIP,)
+_CHUNK = 1024 * 1024
+
+
+class FetchError(Exception):
+    """A file could not be downloaded or did not match its pin. The message names the file only."""
+
+
+def fetch(file: WeightsFile, folder: Path, *, opener: Callable[..., Any] | None = None) -> str:
+    """Make ``folder/file.name`` the pinned file. Returns "kept" or "downloaded"; raises FetchError."""
+    opener = opener or urllib.request.urlopen
+    target = folder / file.name
+    if matches(target, file):
+        return "kept"
+    folder.mkdir(parents=True, exist_ok=True)
+    partial = target.with_name(f"{file.name}.part")
+    have = partial.stat().st_size if partial.exists() else 0
+    if have > file.size:  # not a prefix of this file: start again
+        partial.unlink()
+        have = 0
+
+    if have < file.size:
+        headers = {"Range": f"bytes={have}-"} if have else {}
+        try:
+            with opener(urllib.request.Request(file.url, headers=headers), timeout=60) as response:
+                if have and getattr(response, "status", 200) != 206:
+                    have = 0  # the server ignored the range and sent the whole file
+                with partial.open("ab" if have else "wb") as out:
+                    while chunk := response.read(_CHUNK):
+                        out.write(chunk)
+        except OSError as error:  # URLError, timeouts and connection resets are all OSErrors
+            raise FetchError(f"{file.name}: download interrupted ({type(error).__name__}); run again to resume") from None
+
+    if not matches(partial, file):
+        partial.unlink(missing_ok=True)
+        raise FetchError(f"{file.name}: the downloaded file does not match its pinned SHA-256 (deleted)")
+    partial.replace(target)
+    return "downloaded"
+
+
+def main() -> int:
+    weights_dir = Path(Settings().MODEL_WEIGHTS_DIR)
+    print(f"Model weights folder: {weights_dir}\n")
+    failed = False
+    for model in MODELS:
+        for file in model.files:
+            try:
+                outcome = fetch(file, model.folder(weights_dir))
+            except FetchError as error:
+                print(f"FAIL  {model.label}  {error}")
+                failed = True
+            else:
+                print(f"OK    {model.label}  {file.name}  {file.size / 1e6:.1f} MB  ({outcome})")
+    return 1 if failed else 0
+
+
+if __name__ == "__main__":
+    sys.exit(main())
diff --git a/tests/worker/test_fashion_clip_classifier.py b/tests/worker/test_fashion_clip_classifier.py
new file mode 100644
index 0000000..84d795e
--- /dev/null
+++ b/tests/worker/test_fashion_clip_classifier.py
@@ -0,0 +1,263 @@
+"""The FashionCLIP adapter's own logic, on a fake model: offline, no weights, no onnxruntime.
+
+The fake model gives every sentence its own direction (a one-hot vector), and a photo is "like" the
+sentences we say it is like, so every expected answer can be worked out by hand. The real model is
+exercised in test_fashion_clip_real.py (opt-in) and scripts/evaluate_garment_classifier.py.
+"""
+from __future__ import annotations
+
+import asyncio
+import io
+import json
+import typing
+from pathlib import Path
+
+import numpy as np
+import pytest
+from PIL import Image
+
+from shared.contracts import parse_result
+from shared.contracts.generated import Classification
+from shared.exceptions import BackgroundRemovalError, ClassificationFailedError
+from worker.adapters.fashion_clip import fashion_clip_classifier as module
+from worker.adapters.fashion_clip.fashion_clip_classifier import FashionClipClassifier, FashionClipModel
+from worker.adapters.fashion_clip.labels import CATEGORY_LABELS, PROMPT, STYLE_LABELS, tag_for
+from worker.jobs.dispatcher import JobDispatcher
+from worker.jobs.handlers.garment_process import GarmentProcessHandler
+
+# CLIP's real preprocessing values (preprocessor_config.json of the pinned revision).
+PREPROCESSING = {
+    "crop_size": {"height": 224, "width": 224},
+    "rescale_factor": 1 / 255,
+    "image_mean": [0.48145466, 0.4578275, 0.40821073],
+    "image_std": [0.26862954, 0.26130258, 0.27577711],
+}
+SENTENCES = (
+    [PROMPT.format(label) for labels in CATEGORY_LABELS.values() for label in labels]
+    + [PROMPT.format(text) for text in STYLE_LABELS.values()]
+    + [PROMPT.format("clothing")]
+)
+DIM = len(SENTENCES)
+
+
+class Encoding:
+    def __init__(self, index: int) -> None:
+        self.ids, self.attention_mask = [index], [1]
+
+
+class FakeTokenizer:
+    def encode_batch(self, sentences: list[str]) -> list[Encoding]:
+        return [Encoding(SENTENCES.index(sentence)) for sentence in sentences]
+
+
+class FakeSession:
+    """Answers like the exported CLIP model: unit-free embeddings and logits = 100 * cosine."""
+
+    def __init__(self) -> None:
+        self.image = np.ones(DIM, dtype=np.float32)  # what the next photo "looks like"
+        self.calls: list[list[str]] = []
+
+    def run(self, outputs: list[str], feed: dict[str, np.ndarray]) -> list[np.ndarray]:
+        self.calls.append(outputs)
+        assert feed["pixel_values"].shape == (1, 3, 224, 224)
+        text = np.eye(DIM, dtype=np.float32)[feed["input_ids"][:, 0]]
+        image = self.image[None]
+        norm = np.linalg.norm(image)
+        cosine = (image / norm) @ text.T if norm else np.zeros((1, len(text)), dtype=np.float32)
+        values = {"text_embeds": text, "image_embeds": image, "logits_per_image": 100 * cosine}
+        return [values[name] for name in outputs]
+
+
+def looks_like(**weights: float) -> np.ndarray:
+    """A photo embedding close to the given labels/styles, e.g. looks_like(jeans=1, CASUAL=1)."""
+    vector = np.zeros(DIM, dtype=np.float32)
+    for name, weight in weights.items():
+        sentence = PROMPT.format(STYLE_LABELS.get(name, name.replace("_", " ")))
+        vector[SENTENCES.index(sentence)] = weight
+    return vector
+
+
+def png(size: tuple[int, int] = (60, 80), colour: tuple[int, int, int, int] = (200, 30, 30, 255)) -> bytes:
+    buffer = io.BytesIO()
+    Image.new("RGBA", size, colour).save(buffer, format="PNG")
+    return buffer.getvalue()
+
+
+@pytest.fixture
+def session() -> FakeSession:
+    return FakeSession()
+
+
+@pytest.fixture
+def model(session: FakeSession) -> FashionClipModel:
+    return FashionClipModel(session, FakeTokenizer(), PREPROCESSING)
+
+
+# ── the label vocabulary against the contract ────────────────────────────────
+
+def test_every_category_and_style_is_a_contract_value_and_every_category_has_labels() -> None:
+    categories = typing.get_args(Classification.model_fields["category"].annotation)
+    styles = typing.get_args(typing.get_args(Classification.model_fields["style"].annotation)[0])
+    assert set(CATEGORY_LABELS) == set(categories)  # all eight, nothing invented
+    assert set(STYLE_LABELS) <= set(styles)
+    assert all(CATEGORY_LABELS[c] for c in CATEGORY_LABELS)
+
+
+def test_labels_are_unique_and_become_clean_tags() -> None:
+    labels = [label for group in CATEGORY_LABELS.values() for label in group]
+    assert len(labels) == len(set(labels))  # a label in two categories would split its own score
+    assert tag_for("a saree") == "saree" and tag_for("jeans") == "jeans" and tag_for("an apron") == "apron"
+    assert all(tag_for(label) == tag_for(label).lower() for label in labels)
+
+
+# ── loading ──────────────────────────────────────────────────────────────────
+
+def test_sentences_are_encoded_once_at_load_and_photos_need_only_the_image_output(model, session) -> None:  # noqa: ANN001
+    assert session.calls == [["text_embeds", "image_embeds", "logits_per_image"]]
+    session.image = looks_like(jeans=1.0)
+    model.classify(png())
+    assert session.calls[-1] == ["image_embeds"]
+    assert model._scale == pytest.approx(100.0)  # read back from the model, not hard-coded
+
+
+def test_loading_without_the_weights_fails_clearly_with_telemetry_already_off(tmp_path, monkeypatch) -> None:  # noqa: ANN001
+    from shared.exceptions import ConfigurationError
+
+    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)
+    with pytest.raises(ConfigurationError, match="fashion-clip@7e3ba62: model.onnx is missing"):
+        FashionClipModel.load(tmp_path)
+    assert module.os.environ["ORT_DISABLE_TELEMETRY"] == "1"
+
+
+# ── deciding ─────────────────────────────────────────────────────────────────
+
+def test_a_clear_photo_gets_its_category_tag_style_and_high_confidence(model, session) -> None:  # noqa: ANN001
+    session.image = looks_like(**{"a saree": 1.0, "TRADITIONAL": 1.0})
+    result = model.classify(png())
+    assert (result.category, result.tags, result.style) == ("DRESS", ("saree",), "TRADITIONAL")
+    assert result.confidence > 0.99 and result.fabric is None
+
+
+def test_confidence_adds_up_the_labels_of_one_category(model, session) -> None:  # noqa: ANN001
+    # Half t-shirt, half shirt: each label alone is ~0.5, but both are TOP, so TOP is ~1.0.
+    session.image = looks_like(**{"a t-shirt": 1.0, "a shirt": 0.999})
+    result = model.classify(png())
+    assert result.category == "TOP" and result.confidence > 0.99
+    assert result.tags == ("t-shirt",)  # the closest single label
+
+
+def test_an_unsure_photo_is_still_answered_with_its_true_low_confidence(model, session) -> None:  # noqa: ANN001
+    session.image = looks_like(**{"jeans": 1.0, "a dress": 1.0, "a jacket": 1.0})
+    result = model.classify(png())
+    assert result.confidence == pytest.approx(1 / 3, abs=0.01)  # the platform will ask the user
+
+
+def test_no_style_is_sent_when_none_is_clearly_ahead(model, session) -> None:  # noqa: ANN001
+    session.image = looks_like(jeans=1.0)  # says nothing about style: all eight equally likely
+    assert model.classify(png()).style is None
+
+
+def test_a_model_answer_without_direction_is_a_classification_failure(model, session) -> None:  # noqa: ANN001
+    session.image = np.zeros(DIM, dtype=np.float32)
+    with pytest.raises(ClassificationFailedError):
+        model.classify(png())
+
+
+# ── preparing the cut-out ────────────────────────────────────────────────────
+
+def channel_values(rgb: tuple[int, int, int]) -> np.ndarray:
+    return (np.array(rgb, dtype=np.float32) / 255 - PREPROCESSING["image_mean"]) / PREPROCESSING["image_std"]
+
+
+def test_the_garment_is_cropped_out_of_the_transparency_and_centred_on_white(model) -> None:  # noqa: ANN001
+    canvas = Image.new("RGBA", (300, 300), (0, 0, 0, 0))  # transparent "removed background"
+    canvas.paste(Image.new("RGBA", (40, 80), (200, 30, 30, 255)), (10, 200))  # a tall garment in a corner
+    buffer = io.BytesIO()
+    canvas.save(buffer, format="PNG")
+    pixels = model.prepare(buffer.getvalue())[0]  # (3, 224, 224)
+    assert pixels.shape == (3, 224, 224)
+    # cropped to 40x80, padded to an 80x80 white square: red in the middle, white at the sides
+    np.testing.assert_allclose(pixels[:, 112, 112], channel_values((200, 30, 30)), atol=0.02)
+    np.testing.assert_allclose(pixels[:, 112, 5], channel_values((255, 255, 255)), atol=0.02)
+    # the black of the transparent pixels never reaches the model
+    assert not np.allclose(pixels[:, 112, 5], channel_values((0, 0, 0)), atol=0.1)
+
+
+def test_an_opaque_photo_is_used_whole(model) -> None:  # noqa: ANN001
+    pixels = model.prepare(png(size=(100, 100), colour=(10, 120, 200, 255)))[0]
+    np.testing.assert_allclose(pixels[:, 0, 0], channel_values((10, 120, 200)), atol=0.02)
+
+
+@pytest.mark.parametrize(
+    "cutout",
+    [b"not an image", png(colour=(255, 0, 0, 0))],  # unreadable; fully transparent (nothing left)
+    ids=["unreadable", "nothing-visible"],
+)
+def test_a_cutout_it_cannot_use_is_a_background_removal_failure(model, cutout: bytes) -> None:  # noqa: ANN001
+    with pytest.raises(BackgroundRemovalError):
+        model.prepare(cutout)
+
+
+def test_an_oversized_cutout_is_refused_before_it_is_decoded(model, monkeypatch) -> None:  # noqa: ANN001
+    monkeypatch.setattr(module, "MAX_PIXELS", 100)
+    with pytest.raises(BackgroundRemovalError, match="too large"):
+        model.prepare(png(size=(20, 20)))
+
+
+# ── the async adapter and the pipeline ───────────────────────────────────────
+
+async def test_classification_runs_off_the_event_loop_with_a_deadline() -> None:
+    class Slow:
+        def classify(self, cutout_png: bytes):  # noqa: ANN201
+            import time
+
+            time.sleep(0.5)
+
+    with pytest.raises(TimeoutError):
+        await FashionClipClassifier(Slow(), timeout_s=0.05).classify(b"x")  # type: ignore[arg-type]
+
+
+async def test_its_answer_goes_through_the_real_handler_and_dispatcher_as_a_valid_platform_result(
+    model, session  # noqa: ANN001
+) -> None:
+    fixtures = Path(__file__).parents[1] / "contracts/fixtures"
+    job = json.loads((fixtures / "garment_process_job.json").read_text())
+    cutout = png()
+
+    class Store:
+        objects = {job["data"]["originalImageKey"]: b"photo"}
+
+        async def get_bytes(self, key: str) -> bytes:
+            return self.objects[key]
+
+        async def put_bytes(self, key: str, body: bytes, content_type: str) -> None:
+            self.objects[key] = body
+
+        async def delete(self, key: str) -> None: ...
+
+    class Remover:
+        async def remove_background(self, image: bytes) -> bytes:
+            return cutout
+
+    class Imaging:
+        async def dominant_colors(self, cutout_png: bytes) -> tuple[str, ...]:
+            return ("#C81E1E",)
+
+        async def thumbnail_webp(self, cutout_png: bytes) -> bytes:
+            return b"webp"
+
+    session.image = looks_like(jeans=1.0, CASUAL=1.0)
+    handler = GarmentProcessHandler(Store(), Remover(), FashionClipClassifier(model), Imaging())
+    dispatcher = JobDispatcher([handler], worker_version="serendeva-ai@test")
+    envelope = await dispatcher.process(job_name="garment:process", job_id=job["jobId"], data=job,
+                                        attempts_made=0, max_attempts=3)
+    parse_result(envelope, expected_job_id=job["jobId"])  # the platform's own validation
+    classification = envelope["result"]["classification"]
+    assert (classification["category"], classification["style"], classification["tags"]) == (
+        "BOTTOM", "CASUAL", ["jeans"])
+    assert classification["fabric"] is None and classification["primaryColor"] == "#C81E1E"
+
+
+def test_the_adapter_reports_the_pinned_model_version(model) -> None:  # noqa: ANN001
+    assert FashionClipClassifier(model).model_version == "fashion-clip@7e3ba62"
+    assert asyncio.iscoroutinefunction(FashionClipClassifier.classify)
diff --git a/tests/worker/test_fashion_clip_real.py b/tests/worker/test_fashion_clip_real.py
new file mode 100644
index 0000000..9dac32d
--- /dev/null
+++ b/tests/worker/test_fashion_clip_real.py
@@ -0,0 +1,73 @@
+"""The real FashionCLIP model (opt-in): runs only when its pinned files are in MODEL_WEIGHTS_DIR.
+
+    MODEL_WEIGHTS_DIR=weights python -m pytest tests/worker/test_fashion_clip_real.py
+
+Skipped in CI and anywhere the ~610 MB model is absent. Checks what the fake-model tests cannot: that the
+real files load, that encoding the sentences once gives the same scores as the model's own full run, and
+that a real answer is valid for the contract.
+"""
+from __future__ import annotations
+
+import io
+import os
+
+import numpy as np
+import pytest
+from PIL import Image, ImageDraw
+
+from shared.contracts.generated import Classification
+from worker.adapters.fashion_clip.weights import FASHION_CLIP
+from worker.utils.model_weights import matches
+
+WEIGHTS_DIR = os.environ.get("MODEL_WEIGHTS_DIR", "")
+_FOLDER = FASHION_CLIP.folder(WEIGHTS_DIR) if WEIGHTS_DIR else None
+pytestmark = pytest.mark.skipif(
+    _FOLDER is None or not (_FOLDER / "model.onnx").is_file(),
+    reason="FashionCLIP weights not present (set MODEL_WEIGHTS_DIR and run scripts/fetch_model_weights.py)",
+)
+
+
+@pytest.fixture(scope="module")
+def model():  # noqa: ANN201
+    from worker.adapters.fashion_clip.fashion_clip_classifier import FashionClipModel
+
+    assert all(matches(_FOLDER / f.name, f) for f in FASHION_CLIP.files)  # type: ignore[operator]
+    return FashionClipModel.load(WEIGHTS_DIR)
+
+
+def trousers_png() -> bytes:
+    """A crude pair of blue trousers on a transparent background."""
+    image = Image.new("RGBA", (300, 500), (0, 0, 0, 0))
+    draw = ImageDraw.Draw(image)
+    draw.rectangle((60, 20, 240, 90), fill=(40, 70, 140, 255))  # waistband
+    draw.polygon([(60, 90), (145, 90), (130, 480), (70, 480)], fill=(40, 70, 140, 255))  # left leg
+    draw.polygon([(155, 90), (240, 90), (230, 480), (170, 480)], fill=(40, 70, 140, 255))  # right leg
+    buffer = io.BytesIO()
+    image.save(buffer, format="PNG")
+    return buffer.getvalue()
+
+
+def test_sentences_encoded_once_score_exactly_like_the_models_own_full_run(model) -> None:  # noqa: ANN001
+    pixels = model.prepare(trousers_png())
+    ours = model.scores(pixels)
+    ids, mask = model._tokens(_all_sentences())
+    (full,) = model._session.run(["logits_per_image"], {"input_ids": ids, "attention_mask": mask, "pixel_values": pixels})
+    np.testing.assert_allclose(ours, full[0], rtol=1e-3, atol=1e-2)
+
+
+def test_a_real_answer_is_valid_for_the_contract(model) -> None:  # noqa: ANN001
+    result = model.classify(trousers_png())
+    Classification.model_validate({
+        "category": result.category, "style": result.style, "primaryColor": "#28468C",
+        "secondaryColor": None, "colorPalette": ["#28468C"], "fabric": result.fabric,
+        "tags": list(result.tags), "confidence": result.confidence,
+    })
+    assert 0.0 <= result.confidence <= 1.0 and len(result.tags) == 1
+
+
+def _all_sentences() -> list[str]:
+    from worker.adapters.fashion_clip.labels import CATEGORY_LABELS, PROMPT, STYLE_LABELS
+
+    return [PROMPT.format(label) for labels in CATEGORY_LABELS.values() for label in labels] + [
+        PROMPT.format(text) for text in STYLE_LABELS.values()
+    ]
diff --git a/tests/worker/test_model_weights.py b/tests/worker/test_model_weights.py
new file mode 100644
index 0000000..4c94bc1
--- /dev/null
+++ b/tests/worker/test_model_weights.py
@@ -0,0 +1,150 @@
+"""Pinned model files: the startup check and the download script. Offline (the network is faked)."""
+from __future__ import annotations
+
+import hashlib
+import importlib.util
+import io
+import re
+from pathlib import Path
+
+import pytest
+
+from shared.exceptions import ConfigurationError
+from worker.adapters.fashion_clip.weights import FASHION_CLIP
+from worker.utils.model_weights import ModelWeights, WeightsFile, verify
+
+ROOT = Path(__file__).resolve().parents[2]
+CONTENT = b"pretend model bytes " * 1000
+
+
+def pinned(content: bytes = CONTENT, name: str = "model.onnx") -> WeightsFile:
+    return WeightsFile(name, "https://example.invalid/model.onnx", hashlib.sha256(content).hexdigest(), len(content))
+
+
+def weights(*files: WeightsFile) -> ModelWeights:
+    return ModelWeights("demo-model", "abc1234", "MIT", files)
+
+
+# ── verify ───────────────────────────────────────────────────────────────────
+
+def test_verify_returns_the_version_folder_when_every_file_matches(tmp_path: Path) -> None:
+    model = weights(pinned())
+    folder = model.folder(tmp_path)
+    folder.mkdir(parents=True)
+    (folder / "model.onnx").write_bytes(CONTENT)
+    assert verify(model, tmp_path) == tmp_path / "demo-model" / "abc1234"
+
+
+def test_a_missing_file_names_the_model_the_file_and_the_fix_but_not_the_path(tmp_path: Path) -> None:
+    with pytest.raises(ConfigurationError) as error:
+        verify(weights(pinned()), tmp_path)
+    message = str(error.value)
+    assert "demo-model@abc1234: model.onnx is missing" in message and "fetch_model_weights.py" in message
+    assert str(tmp_path) not in message
+
+
+@pytest.mark.parametrize("on_disk", [CONTENT[:-1], CONTENT[:-1] + b"X"], ids=["truncated", "swapped"])
+def test_a_truncated_or_changed_file_is_refused(tmp_path: Path, on_disk: bytes) -> None:
+    model = weights(pinned())
+    model.folder(tmp_path).mkdir(parents=True)
+    (model.folder(tmp_path) / "model.onnx").write_bytes(on_disk)
+    with pytest.raises(ConfigurationError, match="does not match its pinned SHA-256"):
+        verify(model, tmp_path)
+
+
+def test_fashion_clip_is_pinned_to_a_commit_and_to_its_published_hash() -> None:
+    assert FASHION_CLIP.label == "fashion-clip@7e3ba62"
+    assert [f.name for f in FASHION_CLIP.files] == ["model.onnx", "tokenizer.json", "preprocessor_config.json"]
+    for file in FASHION_CLIP.files:
+        assert re.search(r"/resolve/[0-9a-f]{40}/onnx/", file.url), file.url  # never a branch like main
+        assert re.fullmatch(r"[0-9a-f]{64}", file.sha256) and file.size > 0
+    # Hugging Face's own SHA-256 for model.onnx at that revision
+    assert FASHION_CLIP.files[0].sha256 == "dc4c724479e49d1da9598969125353113a341bd4fd5a1dbc7d528d3f1545bba9"
+
+
+# ── the download script ─────────────────────────────────────────────────────
+
+def load_script():  # noqa: ANN201
+    spec = importlib.util.spec_from_file_location("fetch_model_weights", ROOT / "scripts/fetch_model_weights.py")
+    module = importlib.util.module_from_spec(spec)
+    spec.loader.exec_module(module)  # type: ignore[union-attr]
+    return module
+
+
+class Response(io.BytesIO):
+    def __init__(self, body: bytes, status: int = 200) -> None:
+        super().__init__(body)
+        self.status = status
+
+
+class Server:
+    """Serves CONTENT, honouring Range unless told not to; records what was asked."""
+
+    def __init__(self, body: bytes = CONTENT, *, honour_range: bool = True, fail: bool = False) -> None:
+        self.body, self.honour_range, self.fail, self.requests = body, honour_range, fail, []
+
+    def __call__(self, request, timeout: float) -> Response:  # noqa: ANN001
+        self.requests.append(request.get_header("Range"))
+        if self.fail:
+            raise TimeoutError("timed out")
+        wanted = request.get_header("Range")
+        if wanted and self.honour_range:
+            start = int(wanted.removeprefix("bytes=").removesuffix("-"))
+            return Response(self.body[start:], status=206)
+        return Response(self.body)
+
+
+def test_a_fresh_download_is_verified_and_moved_into_place(tmp_path: Path) -> None:
+    script, server = load_script(), Server()
+    assert script.fetch(pinned(), tmp_path, opener=server) == "downloaded"
+    assert (tmp_path / "model.onnx").read_bytes() == CONTENT and not (tmp_path / "model.onnx.part").exists()
+    assert server.requests == [None]
+
+
+def test_a_verified_file_is_kept_without_any_network(tmp_path: Path) -> None:
+    (tmp_path / "model.onnx").write_bytes(CONTENT)
+    server = Server()
+    assert load_script().fetch(pinned(), tmp_path, opener=server) == "kept"
+    assert server.requests == []
+
+
+def test_an_interrupted_download_resumes_from_where_it_stopped(tmp_path: Path) -> None:
+    (tmp_path / "model.onnx.part").write_bytes(CONTENT[:5000])
+    server = Server()
+    assert load_script().fetch(pinned(), tmp_path, opener=server) == "downloaded"
+    assert server.requests == ["bytes=5000-"]
+    assert (tmp_path / "model.onnx").read_bytes() == CONTENT
+
+
+def test_a_server_that_ignores_the_range_gives_a_clean_restart(tmp_path: Path) -> None:
+    (tmp_path / "model.onnx.part").write_bytes(CONTENT[:5000])
+    assert load_script().fetch(pinned(), tmp_path, opener=Server(honour_range=False)) == "downloaded"
+    assert (tmp_path / "model.onnx").read_bytes() == CONTENT  # not the first 5000 bytes twice
+
+
+def test_a_download_that_does_not_match_is_deleted_and_never_becomes_the_model(tmp_path: Path) -> None:
+    script = load_script()
+    with pytest.raises(script.FetchError, match="does not match its pinned SHA-256"):
+        script.fetch(pinned(), tmp_path, opener=Server(body=b"something else entirely"))
+    assert list(tmp_path.iterdir()) == []
+
+
+def test_a_network_failure_keeps_the_partial_file_for_the_next_run(tmp_path: Path) -> None:
+    (tmp_path / "model.onnx.part").write_bytes(CONTENT[:5000])
+    script = load_script()
+    with pytest.raises(script.FetchError, match="run again to resume"):
+        script.fetch(pinned(), tmp_path, opener=Server(fail=True))
+    assert (tmp_path / "model.onnx.part").stat().st_size == 5000 and not (tmp_path / "model.onnx").exists()
+
+
+def test_the_script_reports_each_file_and_exits_1_on_a_failure(tmp_path: Path, monkeypatch, capsys) -> None:  # noqa: ANN001
+    script = load_script()
+    monkeypatch.setenv("MODEL_WEIGHTS_DIR", str(tmp_path))
+    monkeypatch.setattr(script, "MODELS", (weights(pinned()),))
+    monkeypatch.setattr(script.urllib.request, "urlopen", Server())
+    assert script.main() == 0
+    assert "OK    demo-model@abc1234  model.onnx" in capsys.readouterr().out
+    monkeypatch.setattr(script, "MODELS", (weights(pinned(name="other.onnx")),))
+    monkeypatch.setattr(script.urllib.request, "urlopen", Server(fail=True))
+    assert script.main() == 1
+    assert "FAIL  demo-model@abc1234  other.onnx: download interrupted" in capsys.readouterr().out
diff --git a/worker/adapters/fashion_clip/__init__.py b/worker/adapters/fashion_clip/__init__.py
new file mode 100644
index 0000000..e69de29
diff --git a/worker/adapters/fashion_clip/fashion_clip_classifier.py b/worker/adapters/fashion_clip/fashion_clip_classifier.py
new file mode 100644
index 0000000..4908b0a
--- /dev/null
+++ b/worker/adapters/fashion_clip/fashion_clip_classifier.py
@@ -0,0 +1,207 @@
+"""GarmentClassifierPort backed by FashionCLIP 2.0, run locally with onnxruntime (no paid API, no upload).
+
+How it decides (zero-shot, nothing is trained here): the model turns a photo into 512 numbers and a
+sentence into 512 numbers, so that a photo and a sentence that mean the same thing get similar numbers.
+
+* At load time, every label sentence from ``labels.py`` is encoded once and kept.
+* Per garment, only the photo is encoded and compared with the stored sentences:
+  - ``category``   the contract category whose labels together are most likely; that probability is the
+                   ``confidence`` (the platform asks the user to confirm below 0.6)
+  - ``tags``       the closest label inside that category ("jeans", "saree", ...)
+  - ``style``      the closest style sentence, or None when no style is clearly ahead
+  - ``fabric``     None: a photo does not show it reliably
+  Colours are not decided here: the imaging adapter measures them from pixels.
+
+The cut-out is cropped to the garment and put on a white square first: the model was trained on product
+photos on white backgrounds, and padding (not cropping) keeps a long dress whole.
+
+The model is loaded once (``FashionClipModel.load``) and shared; inference is CPU work, so the async
+``classify`` hands it to ``run_blocking``. onnxruntime sessions are safe to call from several threads.
+"""
+from __future__ import annotations
+
+import io
+import json
+import os
+from pathlib import Path
+from typing import Any
+
+import numpy as np
+from PIL import Image, UnidentifiedImageError
+
+from shared.exceptions import BackgroundRemovalError, ClassificationFailedError
+from worker.adapters.fashion_clip.labels import (
+    CATEGORY_LABELS,
+    PROMPT,
+    STYLE_LABELS,
+    STYLE_MIN_PROBABILITY,
+    tag_for,
+)
+from worker.adapters.fashion_clip.weights import FASHION_CLIP
+from worker.ports.outbound.garment_classifier import GarmentClassification
+from worker.utils.blocking import run_blocking
+from worker.utils.model_weights import verify
+
+MAX_PIXELS = 50_000_000  # same guard as the imaging adapter
+_ALPHA_VISIBLE = 128  # pixels at least this opaque are garment; the rest is removed background
+_END_OF_TEXT = "<|endoftext|>"  # CLIP pads with its end-of-text token
+_MAX_TOKENS = 77  # CLIP's text length
+
+
+def _softmax(scores: np.ndarray) -> np.ndarray:
+    shifted = np.exp(scores - scores.max())
+    return shifted / shifted.sum()
+
+
+def _unit(vectors: np.ndarray) -> np.ndarray:
+    return vectors / np.linalg.norm(vectors, axis=-1, keepdims=True)
+
+
+class FashionClipModel:
+    """The loaded model and the pre-encoded label sentences. Blocking calls: build once, share."""
+
+    def __init__(self, session: Any, tokenizer: Any, preprocessing: dict[str, Any]) -> None:
+        self._session = session
+        self._tokenizer = tokenizer
+        self._size = int(preprocessing["crop_size"]["height"])
+        self._rescale = float(preprocessing["rescale_factor"])
+        self._mean = np.array(preprocessing["image_mean"], dtype=np.float32)
+        self._std = np.array(preprocessing["image_std"], dtype=np.float32)
+
+        self._labels = [(category, label) for category, labels in CATEGORY_LABELS.items() for label in labels]
+        self._styles = list(STYLE_LABELS)
+        sentences = [PROMPT.format(label) for _, label in self._labels]
+        sentences += [PROMPT.format(STYLE_LABELS[style]) for style in self._styles]
+        self._text, self._scale = self._encode_sentences(sentences)
+        # The exported model always takes some text with the photo; one short sentence keeps that cheap.
+        self._one_ids, self._one_mask = self._tokens([PROMPT.format("clothing")])
+
+    @classmethod
+    def load(cls, weights_dir: str | Path, *, threads: int = 0) -> FashionClipModel:
+        """Check the pinned files (ConfigurationError if wrong or missing), then load them.
+
+        ``threads=0`` lets onnxruntime pick; a smaller number caps the CPU one inference may use.
+        """
+        # No usage telemetry leaves the worker. The variable must be set before onnxruntime is first
+        # imported (Dockerfile.worker sets it too); the call covers an import that happened earlier.
+        os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
+        import onnxruntime  # imported lazily: unit tests and the other job types never need it
+        from tokenizers import Tokenizer
+
+        onnxruntime.disable_telemetry_events()
+        folder = verify(FASHION_CLIP, weights_dir)
+        options = onnxruntime.SessionOptions()
+        options.intra_op_num_threads = threads
+        session = onnxruntime.InferenceSession(
+            str(folder / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"]
+        )
+        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
+        tokenizer.enable_padding(pad_id=tokenizer.token_to_id(_END_OF_TEXT), pad_token=_END_OF_TEXT)
+        tokenizer.enable_truncation(max_length=_MAX_TOKENS)
+        preprocessing = json.loads((folder / "preprocessor_config.json").read_text(encoding="utf-8"))
+        return cls(session, tokenizer, preprocessing)
+
+    # ── load-time work ───────────────────────────────────────────────────────
+
+    def _tokens(self, sentences: list[str]) -> tuple[np.ndarray, np.ndarray]:
+        encoded = self._tokenizer.encode_batch(sentences)
+        ids = np.array([e.ids for e in encoded], dtype=np.int64)
+        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
+        return ids, mask
+
+    def _encode_sentences(self, sentences: list[str]) -> tuple[np.ndarray, float]:
+        """Unit vectors for every sentence, plus the model's own scale for turning similarity into scores.
+
+        The scale is read back from the model's full output instead of being hard-coded (it is ~100).
+        """
+        ids, mask = self._tokens(sentences)
+        blank = np.zeros((1, 3, self._size, self._size), dtype=np.float32)
+        text, image, logits = self._session.run(
+            ["text_embeds", "image_embeds", "logits_per_image"],
+            {"input_ids": ids, "attention_mask": mask, "pixel_values": blank},
+        )
+        text = _unit(np.asarray(text, dtype=np.float32))
+        cosine = (text @ _unit(np.asarray(image, dtype=np.float32))[0]).astype(np.float64)
+        logits = np.asarray(logits, dtype=np.float64)[0]
+        scale = float(cosine @ logits / (cosine @ cosine))  # least-squares fit of logits = scale * cosine
+        return text, scale
+
+    # ── per garment ──────────────────────────────────────────────────────────
+
+    def prepare(self, cutout_png: bytes) -> np.ndarray:
+        """Cut-out bytes -> the model's input: garment cropped, centred on a white square, normalised."""
+        try:
+            image = Image.open(io.BytesIO(cutout_png))
+            if image.width * image.height > MAX_PIXELS:  # header only; nothing decoded yet
+                raise BackgroundRemovalError("The cut-out is too large to process")
+            image.load()
+        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
+            raise BackgroundRemovalError("The cut-out could not be read") from None
+
+        rgba = image.convert("RGBA")
+        visible = rgba.getchannel("A").point(lambda alpha: 255 if alpha >= _ALPHA_VISIBLE else 0)
+        box = visible.getbbox()
+        if box is None:
+            raise BackgroundRemovalError("The cut-out has no visible pixels")
+        rgba = rgba.crop(box)
+        on_white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
+        on_white.alpha_composite(rgba)
+        garment = on_white.convert("RGB")
+
+        side = max(garment.size)
+        square = Image.new("RGB", (side, side), (255, 255, 255))
+        square.paste(garment, ((side - garment.width) // 2, (side - garment.height) // 2))
+        square = square.resize((self._size, self._size), Image.Resampling.BICUBIC)
+
+        pixels = np.asarray(square, dtype=np.float32) * self._rescale
+        pixels = (pixels - self._mean) / self._std
+        return pixels.transpose(2, 0, 1)[None]  # (1, 3, size, size)
+
+    def scores(self, pixels: np.ndarray) -> np.ndarray:
+        """One score per stored sentence (label sentences first, then style sentences)."""
+        (image,) = self._session.run(
+            ["image_embeds"], {"input_ids": self._one_ids, "attention_mask": self._one_mask, "pixel_values": pixels}
+        )
+        image = np.asarray(image, dtype=np.float64)[0]
+        norm = float(np.linalg.norm(image))
+        if not np.isfinite(norm) or norm == 0.0:
+            raise ClassificationFailedError("The classifier returned no usable answer")
+        return self._scale * (self._text.astype(np.float64) @ (image / norm))
+
+    def classify(self, cutout_png: bytes) -> GarmentClassification:
+        scores = self.scores(self.prepare(cutout_png))
+        label_probabilities = _softmax(scores[: len(self._labels)])
+        style_probabilities = _softmax(scores[len(self._labels):])
+
+        by_category: dict[str, float] = {}
+        for (category, _), probability in zip(self._labels, label_probabilities):
+            by_category[category] = by_category.get(category, 0.0) + float(probability)
+        category = max(by_category, key=by_category.__getitem__)
+        closest = max(
+            (i for i, (c, _) in enumerate(self._labels) if c == category), key=lambda i: label_probabilities[i]
+        )
+        best_style = int(style_probabilities.argmax())
+        style = self._styles[best_style] if style_probabilities[best_style] >= STYLE_MIN_PROBABILITY else None
+
+        return GarmentClassification(
+            category=category,
+            style=style,
+            fabric=None,
+            tags=(tag_for(self._labels[closest][1]),),
+            confidence=round(min(1.0, max(0.0, by_category[category])), 4),
+        )
+
+
+class FashionClipClassifier:
+    """The async adapter the handler uses."""
+
+    def __init__(self, model: FashionClipModel, *, timeout_s: float = 20.0) -> None:
+        self._model = model
+        self._timeout_s = timeout_s
+
+    @property
+    def model_version(self) -> str:
+        return FASHION_CLIP.label
+
+    async def classify(self, cutout_png: bytes) -> GarmentClassification:
+        return await run_blocking(self._model.classify, cutout_png, timeout_s=self._timeout_s)
diff --git a/worker/adapters/fashion_clip/labels.py b/worker/adapters/fashion_clip/labels.py
new file mode 100644
index 0000000..d380440
--- /dev/null
+++ b/worker/adapters/fashion_clip/labels.py
@@ -0,0 +1,54 @@
+"""What FashionCLIP is asked: the label sentences behind each contract category and style.
+
+Each label is completed to ``PROMPT`` ("a photo of <label>"). A category gets several concrete labels
+("jeans", "a skirt", ...) because the model knows garments by their everyday names far better than by
+"a bottom". A category's confidence is the sum of its labels' probabilities, and its closest label
+becomes the garment's tag (article dropped: "a saree" -> "saree").
+
+Tuning: change a label, then run ``scripts/evaluate_garment_classifier.py`` on the photo set and compare
+the table before and after (see PROGRESS.md for the latest run). Keys must stay the contract's enum
+values; a test enforces it.
+"""
+
+PROMPT = "a photo of {}"
+
+CATEGORY_LABELS: dict[str, tuple[str, ...]] = {
+    "TOP": (
+        "a t-shirt", "a shirt", "a blouse", "a sweater", "a hoodie", "a tank top", "a polo shirt",
+        "a crop top", "a kurta",
+    ),
+    "BOTTOM": ("jeans", "trousers", "shorts", "a skirt", "a sarong"),
+    # A long dress is easily taken for a kurta (a long tunic): the extra dress shapes counter that.
+    "DRESS": (
+        "a dress", "a maxi dress", "a long dress", "a wrap dress", "a shirt dress", "a jumpsuit",
+        "a saree", "a gown",
+    ),
+    "OUTERWEAR": ("a jacket", "a coat", "a blazer", "a cardigan", "a denim jacket"),
+    "FOOTWEAR": ("sneakers", "shoes", "high heels", "sandals", "boots", "slippers"),
+    "ACCESSORY": ("a handbag", "a backpack", "a belt", "a hat", "a cap", "a watch", "a scarf", "sunglasses"),
+    "INNERWEAR": ("underwear", "a bra", "boxer shorts", "socks"),
+    "ACTIVEWEAR": ("a sports bra", "gym leggings", "track pants", "a sports jersey"),
+}
+
+STYLE_LABELS: dict[str, str] = {
+    "CASUAL": "casual clothing",
+    "FORMAL": "formal clothing",
+    "SMART_CASUAL": "smart casual clothing",
+    "SPORTY": "sportswear",
+    "TRADITIONAL": "traditional clothing",
+    "STREETWEAR": "streetwear",
+    "BOHEMIAN": "bohemian clothing",
+    "VINTAGE": "vintage clothing",
+}
+
+# Style is optional in the contract. Below this probability no style is clearly ahead, so none is sent
+# rather than a guess the outfit scorer would then trust.
+STYLE_MIN_PROBABILITY = 0.4
+
+
+def tag_for(label: str) -> str:
+    """The tag a label becomes: lower case, without a leading article."""
+    for article in ("a ", "an "):
+        if label.startswith(article):
+            return label[len(article):]
+    return label
diff --git a/worker/adapters/fashion_clip/weights.py b/worker/adapters/fashion_clip/weights.py
new file mode 100644
index 0000000..ac305c5
--- /dev/null
+++ b/worker/adapters/fashion_clip/weights.py
@@ -0,0 +1,39 @@
+"""The pinned FashionCLIP files (manifest row in TECH_STACK.md §3.2).
+
+FashionCLIP 2.0 by Patrick John Chia et al., MIT licence (notice in THIRD_PARTY_NOTICES.md), published on
+Hugging Face as ``patrickjohncyh/fashion-clip``. We use only the ready-made ONNX export, pinned to commit
+``7e3ba62``, so no PyTorch is needed. The SHA-256 of ``model.onnx`` is the one Hugging Face publishes for
+that file; the two small files were checked against Hugging Face's own hashes at that revision.
+
+Kept apart from the classifier so the download script can read it without loading onnxruntime.
+"""
+from worker.utils.model_weights import ModelWeights, WeightsFile
+
+REVISION = "7e3ba62ce16b379a1ab479346b66f192e76f51b7"
+_BASE = f"https://huggingface.co/patrickjohncyh/fashion-clip/resolve/{REVISION}/onnx"
+
+FASHION_CLIP = ModelWeights(
+    model="fashion-clip",
+    version=REVISION[:7],
+    licence="MIT, Copyright (c) 2023 Patrick John Chia",
+    files=(
+        WeightsFile(
+            "model.onnx",
+            f"{_BASE}/model.onnx",
+            "dc4c724479e49d1da9598969125353113a341bd4fd5a1dbc7d528d3f1545bba9",
+            605_804_513,
+        ),
+        WeightsFile(
+            "tokenizer.json",
+            f"{_BASE}/tokenizer.json",
+            "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
+            2_224_119,
+        ),
+        WeightsFile(
+            "preprocessor_config.json",
+            f"{_BASE}/preprocessor_config.json",
+            "5df7e578c37e907a431daf47fd592fc49fa50d23ed4c41285a0a34a58a9d2e06",
+            468,
+        ),
+    ),
+)
diff --git a/worker/config.py b/worker/config.py
index fad4bc5..4dbe482 100644
--- a/worker/config.py
+++ b/worker/config.py
@@ -47,6 +47,10 @@ class Settings(BaseAppSettings):
     FIM_ADAPTER: str = "in_process"
     FIM_SERVICE_URL: str = "http://localhost:8001"
 
+    # Local model files (TECH_STACK.md §3.2): ${MODEL_WEIGHTS_DIR}/<model>/<version>/<file>. In containers a
+    # read-only mount; on a Mac point it at the repo's git-ignored weights/ folder.
+    MODEL_WEIGHTS_DIR: str = "/opt/serendeva/weights"
+
     # Adapter selection — change this to switch AI phases
     CLASSIFIER_ADAPTER: str = "claude"   # mock | claude | fashionclip | custom
 
diff --git a/worker/utils/model_weights.py b/worker/utils/model_weights.py
new file mode 100644
index 0000000..c33de11
--- /dev/null
+++ b/worker/utils/model_weights.py
@@ -0,0 +1,70 @@
+"""Find and check local model weights (TECH_STACK.md §3.2).
+
+The one place that knows the on-disk layout ``${MODEL_WEIGHTS_DIR}/<model>/<version>/<file>`` and checks
+each file's size and SHA-256 against its pinned manifest entry. A missing, truncated or swapped file stops
+the worker when the adapter is wired (before any job is taken), instead of producing wrong results later.
+
+Used by the adapters at load time and by ``scripts/fetch_model_weights.py``. Messages name the model and
+the file, never a full path or a URL.
+"""
+from __future__ import annotations
+
+import hashlib
+from dataclasses import dataclass
+from pathlib import Path
+
+from shared.exceptions import ConfigurationError
+
+_CHUNK = 1024 * 1024
+
+
+@dataclass(frozen=True)
+class WeightsFile:
+    name: str  # file name inside the model's version folder
+    url: str  # pinned source: a Hugging Face file at a commit revision, never a branch
+    sha256: str
+    size: int  # bytes
+
+
+@dataclass(frozen=True)
+class ModelWeights:
+    model: str  # folder name, e.g. "fashion-clip"
+    version: str  # folder name, e.g. the pinned revision "7e3ba62"
+    licence: str
+    files: tuple[WeightsFile, ...]
+
+    @property
+    def label(self) -> str:
+        """``<model>@<version>``: how logs (and, where the contract has one, ``modelVersion``) name it."""
+        return f"{self.model}@{self.version}"
+
+    def folder(self, weights_dir: str | Path) -> Path:
+        return Path(weights_dir) / self.model / self.version
+
+
+def sha256_of(path: Path) -> str:
+    digest = hashlib.sha256()
+    with path.open("rb") as handle:
+        while chunk := handle.read(_CHUNK):
+            digest.update(chunk)
+    return digest.hexdigest()
+
+
+def matches(path: Path, file: WeightsFile) -> bool:
+    """True when ``path`` is exactly the pinned file (size first: it is free and catches a truncation)."""
+    return path.is_file() and path.stat().st_size == file.size and sha256_of(path) == file.sha256
+
+
+def verify(weights: ModelWeights, weights_dir: str | Path) -> Path:
+    """Return the model's folder after checking every pinned file in it; ConfigurationError otherwise."""
+    folder = weights.folder(weights_dir)
+    for file in weights.files:
+        path = folder / file.name
+        if not path.is_file():
+            raise ConfigurationError(
+                f"{weights.label}: {file.name} is missing from MODEL_WEIGHTS_DIR "
+                "(run scripts/fetch_model_weights.py)"
+            )
+        if not matches(path, file):
+            raise ConfigurationError(f"{weights.label}: {file.name} does not match its pinned SHA-256")
+    return folder
