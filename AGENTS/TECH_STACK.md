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
