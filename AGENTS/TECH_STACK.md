# Séréndeva AI — Tech Stack

> What the AI engine is built with, why, and the version rules. Pins live in `requirements*.txt`; this is the rationale.

---

## 1. Runtime

| Layer | Choice | Why |
|---|---|---|
| Language | **Python 3.12** | Ecosystem for CV/3D/ML (MediaPipe, OpenCV, Open3D, PyTorch, Hugging Face); pinned wheels exist for 3.12 |
| Container base | `python:3.12-slim` | Small, official, glibc (native wheels work) |
| Web framework | **FastAPI** `0.115.5` on **uvicorn** `0.32.1` | Async-native; used only for health probes and (dev) debug routes. It is also the host process that runs the consumer |
| Validation | **Pydantic** `2.10.3`, **pydantic-settings** `2.7.0` | Typed models and env-based settings |
| Contract validation | **jsonschema** `4.23.0` + `rfc3339-validator` | Validate messages against the platform's JSON Schema before typed conversion |
| HTTP client | **httpx** `0.28.1` | Async; used by the signed callback client and (later) provider adapters |

---

## 2. Queue & Storage

| Concern | Choice | Notes |
|---|---|---|
| Queue consumer | **`bullmq` (Python) `3.4.6`** | Speaks the same Redis protocol as the platform's Node `bullmq` `^5.80`. The Python port is the only maintained BullMQ consumer for Python; its feature set trails Node's — verify any option (backoff, lock settings) in the integration rig, not by assumption |
| Redis client | **`redis` `8.1.0`** | Required by `bullmq` |
| Redis host | **Upstash** (prod), Docker `redis:7` (dev) | Chosen by the platform; the worker just needs a URL. Count commands (billed per command) |
| Object storage | **Cloudflare R2** via **`boto3` `1.35.86`** (S3 API) | Own scoped credential; egress-free; same bucket as the platform |

Why BullMQ and not something Python-native (Celery/RQ/Arq)? The queue is the **contract** between a TypeScript producer and a Python consumer. The platform already produces BullMQ jobs with its envelope, retries and events; the consumer must read exactly that. Replacing the queue would mean redefining the contract on both sides for no benefit.

---

## 3. AI & Vision (installed per phase from `requirements-ai.txt`)

| Capability | Library / model | Phase | Status |
|---|---|---|---|
| Clothing classification | **FashionCLIP 2.0, local** (ONNX export, `onnxruntime`; owner decision 2026-11-26, no paid API). Adapter in `worker/adapters/fashion_clip/` | 1 | adapter built; handler registered (2026-12-20); rig run pending |
| Body landmarks | **MediaPipe** `1.5.0` (decision 0002), pose landmarker `lite` | 1 | adapter in `worker/adapters/mediapipe/` (BL-109); proportions only, not checked on real people |
| Image ops | **Pillow** `11.0.0`; OpenCV only as the `opencv-contrib-python` that MediaPipe brings (do not add a second `cv2` package) | 1 | Pillow in use |
| Mesh / `.glb` | **trimesh** `5.2.5` (numpy only), a procedural mannequin; Open3D rejected (400 MB, and `0.18.0` has no Python 3.12 wheel) | 1 | adapter in `worker/adapters/mannequin/` (BL-110) |
| Colour extraction | **scikit-learn** `1.6.0` (K-Means), **webcolors** | 1 | planned |
| Clothing embeddings | **FashionCLIP** (Marqo) | 2 | planned |
| Background removal | **BiRefNet 512** (ONNX) run with `onnxruntime`, local, no `rembg` (decision 0003); **U²-Netp** kept as the fallback (`BACKGROUND_REMOVER_ADAPTER=u2netp`); a garment segmenter for people wearing the garment later | 1 | adapters in `worker/adapters/birefnet/` and `worker/adapters/u2netp/`; compared on 100 real photos (decision 0003); not measured on the deploy server |
| Heavy ML runtime | **PyTorch**, torchvision, transformers | 2 | commented out |
| 3D garment generation | **Replicate** (hosted) | 1–2 | planned |
| Body model | **SMPL-X** | 2 | planned |
| Outfit scoring | rules → Polyvore GNN → custom model | 1 → 2 → 3 | rule-based scorer (phase 1) built; `MockScorer` for tests |

The phase plan (`architecture.md` §"three phases") is: **Phase 1** — managed APIs and light libraries so the product works at launch; **Phase 2** — open-source models run on our hardware, replacing paid calls where quality allows; **Phase 3** — our own trained models. The ports/adapters layering is what makes each swap a one-adapter change.

### 3.1 Rules for adding any AI dependency

1. Ask first (`AGENT_GUIDELINES.md` §2.5).
2. Put it in `requirements-ai.txt`, pinned.
3. Confirm it installs on **Python 3.12 / linux x86_64** inside `python:3.12-slim` (some need extra system libraries — add them to the Dockerfile's apt line, not to the host).
4. State image-size and RAM impact in the PR.
5. Wrap it in a port + adapter; the use case never imports it.
6. Never download model weights at request time. Follow §3.2.

### 3.2 Model weights and hosted models (policy)

This is the authoritative policy for every model the worker uses (G7). The first local model is FashionCLIP
(garment classifier, owner decision 2026-11-26; `docs/decisions/0001-phase-1-providers-and-dependencies.md`);
the other models are added to the manifest below with their adapters (`HANDLER_GUIDE.md` §5). It describes rules,
not a loader: each adapter loads its own model.

**Two kinds of model, handled differently:**

| | Hosted provider (Claude, Replicate) | Local model (ONNX, MediaPipe `.task`, SMPL-X `.npz`, …) |
|---|---|---|
| What is pinned | the provider's model id or version string, in a setting; the SDK version in `requirements*.txt` | the weights file: version, source URL and SHA-256, in the manifest below |
| Where it lives | at the provider | inside the image (default) or on a read-only mount, under `MODEL_WEIGHTS_DIR` |
| Credentials | an env var held only by the worker (`SECURITY.md`) | none |
| Does data leave the droplet? | yes: only through the adapter, the minimum (a cut-out, never ids or keys) | no |
| Reported to the platform as | `modelVersion` = the provider's model id | `modelVersion` = `<model>@<version>` |
| Missing at startup | the handler is not registered, or startup fails with `ConfigurationError` naming the setting | startup fails: the job is never taken |

**Rules for local weights:**

1. **Source.** Only an official release artifact: a GitHub release asset, or a Hugging Face file pinned to a commit
   revision. Never `latest`, a branch name or a mirror nobody controls.
2. **Pin.** The PR that adds the adapter adds a manifest row: model, version or revision, exact URL, file name,
   size, SHA-256 and licence.
3. **Integrity.** Download during `docker build` and check the SHA-256 in the same `RUN` step (`sha256sum -c`), so a
   changed or truncated file fails the build. At startup the adapter checks that the file is present before its
   handler is registered.
4. **Location.** `${MODEL_WEIGHTS_DIR}/<model>/<version>/<file>`, default `/opt/serendeva/weights`, owned by root,
   read-only, readable by the unprivileged runtime user (uid 10001). `MODEL_WEIGHTS_DIR` is a worker setting
   (`worker/config.py`, `.env.example`).
5. **Provisioning.** Weights are on disk before the consumer takes a job. A model is loaded once, when its handler
   is wired in `dependencies/`, and reused; never per job, never per request. The running worker downloads
   nothing, so a cold start never depends on a third party being up.
6. **Mount instead of bake** only when a file is too large for the image or its licence forbids redistribution in
   an image. The mount uses the same path, read-only, provisioned by the deploy runbook
   (`OPERATIONS_AND_RELIABILITY.md` §8), and the SHA-256 is checked at startup instead of at build.
7. **Licence first.** Read the licence before the manifest row exists. SMPL-X, for example, is licensed for
   non-commercial use unless a commercial licence is obtained: an owner decision before it reaches production.
8. **Local development.** `weights/` at the repo root is git-ignored and excluded from the Docker build context;
   point `MODEL_WEIGHTS_DIR` at it. Weights are never committed. With Docker, `docker compose run --rm --build weights`
   runs `scripts/fetch_model_weights.py` in a one-shot container (as root, so the files are root-owned) into the
   named volume `serendeva-ai-model-weights`, which the worker mounts read-only at `/opt/serendeva/weights`;
   `MODEL_WEIGHTS_SOURCE=./weights` mounts the git-ignored folder instead (README.md).
9. **Updating.** A new version is a new directory, a new manifest row and a new `modelVersion`. Never overwrite a
   file in place: results must stay traceable to the exact weights that produced them.

**Manifest of local weights** (the same values live in code: `worker/adapters/fashion_clip/weights.py`)

| Model | Version / revision | Source URL | File | Size | SHA-256 | Licence | Adapter |
|---|---|---|---|---|---|---|---|
| FashionCLIP 2.0 | `7e3ba62` (`7e3ba62ce16b379a1ab479346b66f192e76f51b7`) | `https://huggingface.co/patrickjohncyh/fashion-clip/resolve/<revision>/onnx/model.onnx` | `model.onnx` | 605,804,513 B | `dc4c724479e49d1da9598969125353113a341bd4fd5a1dbc7d528d3f1545bba9` | MIT | the garment classifier (BL-100, next pull request) |
| FashionCLIP 2.0 | `7e3ba62` | `…/resolve/<revision>/onnx/tokenizer.json` | `tokenizer.json` | 2,224,119 B | `f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd` | MIT | same |
| FashionCLIP 2.0 | `7e3ba62` | `…/resolve/<revision>/onnx/preprocessor_config.json` | `preprocessor_config.json` | 468 B | `5df7e578c37e907a431daf47fd592fc49fa50d23ed4c41285a0a34a58a9d2e06` | MIT | same |
| U²-Netp | `309c846` (the file's SHA-256 prefix: the source has no revision) | `https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx` (a GitHub release asset of the `rembg` project that republishes the U-2-Net weights; only the file is used, not the package) | `u2netp.onnx` | 4,574,861 B | `309c8469258dda742793dce0ebea8e6dd393174f89934733ecc8b14c76f4ddd8` | Apache-2.0 per the U-2-Net repository; not checked against this copy | background removal (`worker/adapters/u2netp/`, BL-099) |
| BiRefNet 512 (`ZhengPeng7/BiRefNet_512x512`, ONNX export, fp32) | `b0b30af` (`b0b30aff33d009f6bcd7dacdc3cdcf2f8f42175b`) | `https://huggingface.co/onnx-community/BiRefNet_512x512-ONNX/resolve/<revision>/onnx/model.onnx` | `model.onnx` | 940,413,603 B | `617a11ca04cb13a2817bfad605969b4a9a040fceedbaaa46348a3957f0f6c254` (Hugging Face's own) | MIT | background removal, the default (`worker/adapters/birefnet/`, decision 0003) |
| MediaPipe pose landmarker (`lite`, float16, v1) | `lite-float16-1` (the version is in the URL; the source has no revision) | `https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task` | `pose_landmarker_lite.task` | 5,777,746 B | `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a` | Apache-2.0 expected; **not checked** (model card not read) | the body-photo flow of `avatar:generate` (BL-109) |

FashionCLIP and BiRefNet are **mounted, not baked** (rule 6): at 606 MB and 940 MB they would more than double the image.
`scripts/fetch_model_weights.py` downloads it (resumable, SHA-256 checked before the file is moved into place).
U²-Netp is **baked** (rule 3): `Dockerfile.worker` runs `python scripts/fetch_model_weights.py --only u2netp`, so a changed or
truncated file fails the build. If the weights folder is also mounted over `MODEL_WEIGHTS_DIR`, the mount hides the baked copy, so
the fetch script (without `--only`) puts U²-Netp in the mounted folder too.

### 3.3 BL-151 measurements: historical experiments and integrated worker

The core, U²-Netp and FashionCLIP results below are historical isolated experiments on separate images. They remain
useful as component and baseline measurements, but do not describe the integrated worker. The integrated candidate
results are recorded separately below. Image content size and Docker displayed size are distinct measurements.

**Core worker baseline (`INSTALL_AI=false`)**

| Measurement | Historical result |
|---|---:|
| Image | `serendeva-ai-worker:bl151-core` |
| Image content size | 77,703,824 bytes (77.7 MB) |
| Docker displayed size | 343 MB |
| Build duration | 35.42 seconds |
| Idle RAM | Six samples: 53.90, 54.15, 53.90, 53.90, 53.90 and 53.91 MiB; median 53.90 MiB |

This baseline predates the current combined dependency image; its content size and idle RAM are not measurements of
the current `INSTALL_AI=true` worker.

**U²-Netp isolated fallback experiment**

| Measurement | Historical result |
|---|---:|
| Image | `serendeva-ai-worker:bl151-u2netp-measurement` |
| Image content size | 131,130,278 bytes (131.1 MB) |
| Docker displayed size | 553 MB |
| Initial experiment image build | 41.00 seconds |
| Content-size increase over the core image | Approximately 53.4 MB |
| CPU inference | 20 synthetic-input iterations in 17.906837 seconds |
| Highest observed live Docker stats sample | 430.8 MiB; not a definitive peak |

This image measured the U²-Netp fallback path. Decision 0003 now selects BiRefNet as the default background remover;
these U²-Netp results do not measure the default path.

**FashionCLIP isolated experiment**

| Measurement | Historical result |
|---|---:|
| Image | `serendeva-ai-worker:bl151-fashionclip-measurement` |
| Image content size | 134,737,575 bytes (134.7 MB) |
| Docker displayed size | 569 MB |
| Model assets | 608,029,100 bytes, mounted separately and not baked into the image |
| Model load, hold-enabled run | 3.005410 seconds |
| Process high-water RSS after load | 924.6 MiB |
| Process high-water RSS after classification | 924.9 MiB |
| One live Docker stats sample | 888.9 MiB; not a peak |

The probe classified a synthetic transparent PNG, not a real garment through `garment:process`. It predates PR #82's
classifier label and confidence changes, so its classification output is not validation of the current classifier.

Do not combine these isolated readings into an end-to-end RAM figure. Decision 0003 reports about 3.5 GB needed for
BiRefNet: a 3.0 GB peak in the comparison and about 3.5 GB through the adapter itself, on top of the worker's other
models. That evidence is from an Apple M4 under Docker and is not a measurement of the integrated Docker worker.

**Integrated worker candidate**

| Measurement | Verified result |
|---|---:|
| Image | `serendeva-ai-worker:bl151-integrated-candidate` |
| Platform / Dockerfile / build argument | `linux/arm64` / `Dockerfile.worker` / `INSTALL_AI=true` |
| Image content size | 395,258,534 bytes (approximately 395.3 MB) |
| Docker displayed disk usage | 1.6 GB |
| Build context | 302.53 KB |
| Build duration | Not measured with a wall-clock timer |
| Runtime user | UID 10001 (`serendeva`) |
| Mounted weights | BiRefNet, FashionCLIP and Pose Landmarker; read-only; all five external model files readable by UID 10001 |
| Idle Docker-reported memory | Six `docker stats --no-stream` samples; every sample was 2.046 GiB |

U²-Netp is baked into this image. The other five model files were mounted read-only from the host. Image content size and
Docker displayed disk usage are not interchangeable. Build-step timing was not used to estimate total build duration.
The idle figure is Docker-reported container memory, not process RSS and not a universal peak.

One real garment job was submitted through the API. Upload returned HTTP 202 for garment
`cmy3yu0650009azrr8ntofc8r`; the worker logged `garment:process done (confidence=0.48)`. The API later returned status
`READY`, `primaryColor` `#CAC7CB`, and both processed-image and thumbnail URLs. Processed outputs were stored in the
dedicated RustFS assets bucket. This was one real job, not a synthetic probe.

| Job memory observation | Verified result |
|---|---:|
| Samples | 120 Docker stats samples, from 2026-12-26 10:45:46 to 10:50:21 Sri Lanka time |
| Highest observed live sample | 3.760 GiB at 10:45:54 Sri Lanka time |
| Worker handler completion | 10:46:01 Sri Lanka time |
| Final sample | 2.537 GiB at 10:50:21 Sri Lanka time |
| Sampling interval | Approximately 2–3 seconds, including command overhead |
| CSV | `~/bl151-measurements/garment-job-memory.csv` |

The 3.760 GiB value is the highest observed Docker-reported sample in this measurement window, not an absolute
instantaneous peak and not process RSS. It is approximately 4.037 decimal GB. No further or concurrent-workload test
was performed.

**Capacity assessment:** 2 GiB does not fit this observed idle state: 2.046 GiB was reported in each idle sample.
The one-job observation of 3.760 GiB is 0.240 GiB below 4 GiB, a narrow observed margin that does not establish safe
operation at a 4 GiB limit. Since 3.760 GiB is approximately 4.037 decimal GB, it exceeds a 4 GB decimal limit. The
worker is not proven safe for a 4 GB deployment.

---

## 4. Development & Tooling

| Tool | Pin | Purpose |
|---|---|---|
| pytest | `8.3.4` | Test runner |
| pytest-asyncio | `0.24.0` | `asyncio_mode = auto` in `pytest.ini` |
| datamodel-code-generator | `0.28.5` | JSON Schema → Pydantic models (dev only; output committed) |
| black / isort | `26.10.1` / `6.1.0` | Formatting of generated code |
| Docker + Compose | current | Local Redis, deploy parity, the only supported way to run the suite on 3.12 if your host differs |

The generator and formatters are **build-time** dependencies: `generated.py` is committed so production installs only `requirements.txt`.

### 4.1 Why the host Python version matters

The pinned `pydantic`/`pydantic-core` have no wheel for very new interpreters (for example 3.14), and `datamodel-code-generator` 0.28.5 fails there. We **do not loosen pins** to suit a laptop. Run tests and regeneration in `python:3.12-slim` (`TESTING_AND_VERIFICATION.md` §2).

---

## 5. Infrastructure

| Item | Choice | Notes |
|---|---|---|
| Host | **DigitalOcean Droplet B**, CPU-only, 4 vCPU / 8 GB | GPU only as a Stage-2, on-demand upgrade |
| Orchestration | **Docker Compose** | `docker-compose.yml` (dev), `docker-compose.prod.yml` (Droplet B) |
| CI/CD | planned (GitHub Actions) | Same stages as the platform: lint, types, tests on 3.12, contract `--check`, image build |
| Secrets | env vars at deploy time | See `SECURITY.md` §11 |
| Registry | not yet decided | Build on the droplet for MVP |

---

## 6. Alignment With the Platform Stack

| Concern | Platform | AI repo | Rule |
|---|---|---|---|
| Queue library | `bullmq ^5.80` (Node) | `bullmq 3.4.6` (Python) | Different languages, same Redis protocol; same `QUEUE_PREFIX` |
| Contract source | Zod → JSON Schema | Vendored schema → Pydantic | Schema is the only coupling |
| Object storage | R2 via AWS SDK (API credential) | R2 via boto3 (worker credential) | Separate tokens, same bucket and key scheme |
| IDs/time | UUID/CUID strings, ISO-8601 | same | UTC with `Z` on the wire |
| Commit style | Conventional Commits | same | `REPOSITORY_MANAGEMENT.md` |
| Docs method | `AGENTS/*` + `PROGRESS.md` | same | This folder |

---

## 7. Decisions Not Yet Made

| Question | Current stance |
|---|---|
| Run the FIM as a separate service? | No — in-process at MVP; `Dockerfile.fim` exists for when it is justified |
| Container registry / image publishing | Undecided |
| Metrics + error tracking stack | Undecided (see `OPERATIONS_AND_RELIABILITY.md` §6) |
| GPU provider for Stage 2 | Undecided; measure first |
| Linter/type-checker configuration | Planned: `ruff`, `mypy --strict` for `shared/` and `worker/jobs/` first |
