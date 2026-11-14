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
| Clothing classification | **Claude Vision** (`anthropic` `0.40.0`) | 1 | adapter planned |
| Body landmarks | **MediaPipe** `0.10.18` | 1 | adapter planned |
| Image ops | **OpenCV (headless)** `4.10.0.84`, **Pillow** `11.0.0` | 1 | planned |
| Mesh / `.glb` | **Open3D** `0.18.0` | 1 | planned |
| Colour extraction | **scikit-learn** `1.6.0` (K-Means), **webcolors** | 1 | planned |
| Clothing embeddings | **FashionCLIP** (Marqo) | 2 | planned |
| Background removal | **SAM** or hosted segmentation | 2 | planned |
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
6. Never download model weights at request time. Fetch at build/startup into the image or a mounted cache (`weights/` is git-ignored).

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
