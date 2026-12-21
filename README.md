# Séréndeva AI

The Python AI engine of Séréndeva: a **BullMQ worker** (CV/3D pipelines, outfit recommendation entry point) and the **FIM** (Fashion Intelligence Model).

It is **not** called by apps. Apps talk to the core backend (`serendeva-platform`); the backend enqueues jobs; this service consumes them and returns results through the queue. It has no database access and talks to Cloudflare R2 directly with its own scoped credential.

```
apps ──▶ core backend ──▶ Redis (BullMQ) ──▶ worker (+ FIM) ──▶ result via queue
                 │                                 │
                 └──────────── R2 ◀────────────────┘
```

## Start here

| If you want to… | Read |
|---|---|
| See what exists and what is planned | [`PROGRESS.md`](./PROGRESS.md) |
| Work on the code as a human or an agent | [`AGENTS/AGENT_GUIDELINES.md`](./AGENTS/AGENT_GUIDELINES.md) (and `CLAUDE.md` / `AGENTS.md`) |
| Understand the design | [`AGENTS/SYSTEM_ARCHITECTURE.md`](./AGENTS/SYSTEM_ARCHITECTURE.md) |
| Build the next job handler | [`AGENTS/HANDLER_GUIDE.md`](./AGENTS/HANDLER_GUIDE.md) |
| Understand the queue contract with the platform | [`AGENTS/CONTRACTS_AND_EVENTS.md`](./AGENTS/CONTRACTS_AND_EVENTS.md) |
| Run it and test it | [`AGENTS/TESTING_AND_VERIFICATION.md`](./AGENTS/TESTING_AND_VERIFICATION.md) |

## Documentation map

**`AGENTS/` — current, authoritative** (the same method as the platform repo's `AGENTS/`):

| Document | Covers |
|---|---|
| `PROJECT_IDEA.md` | Purpose, phases, roadmap, success measures |
| `SYSTEM_ARCHITECTURE.md` | Topology, job flow, hexagonal layering, retry protocol, handler status |
| `CONTRACTS_AND_EVENTS.md` | Envelopes, job types, error codes, R2 keys, changing the contract |
| `CODE_STANDARDS.md` | Python conventions, errors, async, logging |
| `SECURITY.md` | Threat model, secrets, R2 scope, callback signing, containers |
| `DATA_LIFECYCLE.md` | What the worker deletes, attests and never keeps |
| `OPERATIONS_AND_RELIABILITY.md` | Health, concurrency, retries, shutdown, cost, deploy, runbook |
| `TECH_STACK.md` | Stack and pins, with reasons |
| `FOLDER_STRUCTURE.md` | Where each kind of file goes |
| `REPOSITORY_MANAGEMENT.md` | Branching, commits, PRs, contract sync |
| `TESTING_AND_VERIFICATION.md` | Test layers, Python 3.12, local integration rig |
| `HANDLER_GUIDE.md` | How to build each remaining handler: order, groundwork, per-job plans, known debt |
| `AGENT_GUIDELINES.md` | Working rules for agents and contributors |

**`docs/` and `architecture.md` — design history** (index: [`docs/README.md`](./docs/README.md)) (why the repo is shaped this way). Where they disagree with `AGENTS/`, `AGENTS/` wins.

| Document | Covers |
|---|---|
| [`architecture.md`](./architecture.md) | Original architecture decision record |
| [`docs/03-foundation_layer.md`](./docs/03-foundation_layer.md) | `shared/logger.py`, `shared/config.py`, `shared/exceptions.py` |
| [`docs/04-ai-pipelines.md`](./docs/04-ai-pipelines.md) | The original per-endpoint pipeline walkthrough (now debug routes) |
| [`docs/06-git_workflow`](./docs/06-git_workflow) | Original branching notes (superseded by `AGENTS/REPOSITORY_MANAGEMENT.md`) |
| [`docs/09-bullmq-contracts.md`](./docs/09-bullmq-contracts.md) | Queue integration details and local verification record |

## Quick start

The dependency pins target **Python 3.12**. Run checks in the container:

```bash
docker run --rm -v "$PWD":/app -w /app python:3.12-slim bash -lc '
  pip install -q -r requirements.txt -r requirements-dev.txt &&
  python scripts/generate_contract_models.py --check &&
  python -m pytest -q'
```

Run locally with Docker (Redis + worker, debug routes on):

```bash
cp .env.example .env      # fill in; .env is git-ignored
docker compose up --build
```

### Local models (no paid API, nothing to sign up for)

The garment classifier (FashionCLIP) runs inside the worker on the CPU; no photo leaves the machine. Its 606 MB of
weights are in neither git nor the image, so fetch them once:

```bash
docker compose run --rm --build weights      # downloads into a Docker volume, checks the pinned SHA-256; repeating it only re-checks
```

- **Do it before the first `docker compose up`**: the worker takes `garment:process` jobs, so without the files it
  stops at start-up with an error that names the model. The download is about 1.6 GB (FashionCLIP and BiRefNet, the
  background remover of decision 0003). (It fetches U²-Netp too: the mount hides the copy baked into the image.)
- The worker mounts the volume **read-only** at `/opt/serendeva/weights`; the one-shot `weights` container is the only
  thing that writes to it. Wipe it with `docker volume rm serendeva-ai-model-weights`.
- **Share a folder with native Python** (a Mac, or a fetch you already did): `python scripts/fetch_model_weights.py`
  fills the git-ignored `weights/` folder when `MODEL_WEIGHTS_DIR=weights` is in `.env`; then set
  `MODEL_WEIGHTS_SOURCE=./weights` in `.env` so Compose mounts that folder instead of the volume. Fetch natively in that
  case: the container fetch runs as root and would leave root-owned files in your folder.
- **Check the real model** against the mounted files (the test skips itself when they are absent):

  ```bash
  docker run --rm -v "$PWD":/app -v serendeva-ai-model-weights:/opt/serendeva/weights:ro -w /app \
    -e MODEL_WEIGHTS_DIR=/opt/serendeva/weights python:3.12-slim bash -lc '
    pip install -q -r requirements.txt -r requirements-dev.txt &&
    python -m pytest -q tests/worker/test_fashion_clip_real.py'
  ```

To run against the platform API, use the same Redis, database index and `QUEUE_PREFIX`, and the same `INTERNAL_SERVICE_SECRET` on both sides (`AGENTS/TESTING_AND_VERIFICATION.md` §4).

## Licence, security and credits

- **Licence:** proprietary, all rights reserved (`LICENSE`). You may read the code; you may not reuse it without permission.
- **Security:** report a vulnerability privately; see [`SECURITY.md`](./SECURITY.md).
- **Contributing:** [`CONTRIBUTING.md`](./CONTRIBUTING.md).
- **Third-party models and software:** [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md).
- **Run it with the platform on one machine:** the platform repository's README has the "local rig" quick start (clone this repository next to `Serendeva-Platform`, then `pnpm rig:up`).

