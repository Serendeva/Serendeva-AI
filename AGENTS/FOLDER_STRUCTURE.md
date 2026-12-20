# Séréndeva AI — Folder Structure

> Where each kind of file belongs. Do not create a new top-level directory without explicit instruction.

---

## 1. Top Level

```
serendeva-ai/
├── .github/workflows/       CI: tests on 3.12, contract check, image build
├── AGENTS/                  Agent & contributor documentation (this folder)
├── CLAUDE.md, AGENTS.md     Entry points for coding agents (point to AGENTS/)
├── PROGRESS.md              Living tracker — read first, update always
├── architecture.md          Original architecture ADR (design history)
├── README.md                Short project intro
├── docs/                    Numbered design docs (history + the contract integration notes); README.md is the index
├── shared/                  Foundation used by worker/ and fim/
├── worker/                  Worker service: queue consumer + pipelines + health (port 8000)
├── fim/                     Fashion Intelligence Model service (port 8001, optional)
├── scripts/                 Developer scripts (contract generator, object-store check, model download, classifier evaluation)
├── tests/                   Mirrors the source tree
├── Dockerfile.worker  Dockerfile.fim
├── docker-compose.yml       Dev: Redis + worker (+ fim profile)
├── docker-compose.prod.yml  Droplet B: worker only
├── requirements.txt         Core runtime deps (pinned)
├── requirements-ai.txt      Heavy AI deps, installed per phase
├── requirements-dev.txt     Generator + formatters (build-time)
├── pytest.ini
├── .env.example             Placeholders only. Real .env is git-ignored
├── .gitignore  .dockerignore
```

---

## 2. `shared/` — foundation

```
shared/
├── config.py            Base settings (environment, logging level)
├── logger.py            setup_logger(name) — the only logging entry point
├── exceptions.py        Domain exceptions (ImageDownloadError, JobFailedError, …)
└── contracts/
    ├── platform.schema.json   Vendored platform schema   (generated upstream — do not hand-edit)
    ├── source.json            Provenance: platform commit, version, SHA-256
    ├── generated.py           Pydantic models from the schema (generated — do not hand-edit)
    ├── base.py                validate(), version checks, conversion, ContractValidationError
    ├── jobs.py                JOB_SPECS registry, parse_job, build_result, build_failure
    ├── outfit.py              Back-compat outfit helpers over base
    └── __init__.py            Public exports
```

`shared/` imports nothing from `worker/` or `fim/`.

---

## 3. `worker/` — the worker service

```
worker/
├── main.py              FastAPI app + lifespan that starts/stops the queue consumer
├── config.py            Worker settings (Redis, prefix, R2, callback, flags)
│
├── jobs/                INBOUND ADAPTER (queue)
│   ├── consumer.py        QueueConsumer — one bullmq Worker per queue that has a handler
│   ├── dispatcher.py      JobDispatcher — parse → handle → build; retry/failure classification
│   ├── errors.py          RetryableJobError, PermanentJobError
│   ├── handler.py         JobHandler Protocol
│   └── handlers/          One file per job type: outfit_recommend.py, (garment_process.py, …)
│
├── routes/              INBOUND ADAPTER (HTTP)
│   ├── health.py          /health/, /health/ready   (always on)
│   └── body_scan.py clothing.py garment_mesh.py size_estimate.py   (DEBUG_ROUTES_ENABLED only)
│
├── usecases/            APPLICATION — business logic behind the debug routes
├── ports/
│   ├── inbound/           What the application offers (used by routes)
│   └── outbound/          What the application needs: ObjectStorePort, OutfitRecommenderPort,
│                          clothing_classifier, body_landmark_detector, body_fitter,
│                          garment_mesh_generator, size_estimator
├── adapters/            OUTBOUND ADAPTERS — one folder per provider
│   ├── r2/                R2ObjectStore (prefix-guarded)
│   ├── platform_callback/ HMAC-signed callback client
│   ├── fim_client/        InProcessFimRecommender (calls fim/)
│   ├── mock/              Deterministic fakes — never wired in production
│   └── claude/ fashionclip/ mediapipe/ smplx/   Real adapters (empty placeholders until built)
│
├── dependencies/        COMPOSITION ROOT — the only place that wires adapters to use cases/handlers
│   └── queue.py           get_job_handlers(), build_consumer()
├── schemas/             HTTP request/response models for the debug routes
└── utils/               Small pure helpers
```

Rule of thumb: **queue-driven features live in `jobs/handlers/`**; the older `routes + usecases` slices are the pre-contract debug surface and are kept until their logic is moved behind handlers.

---

## 4. `fim/` — the Fashion Intelligence Model

```
fim/
├── main.py  config.py
├── routes/       health.py, outfit.py            (HTTP surface when run standalone)
├── usecases/     suggest_outfit.py               (ranking logic)
├── ports/
│   ├── inbound/    suggest_outfit_port.py
│   └── outbound/   outfit_scorer.py              (the swap point: mock → rule → GNN → custom)
├── adapters/     mock/ rule_based/ polyvore_gnn/
├── dependencies/ outfit.py
├── schemas/      outfit.py
└── utils/
```

The worker reaches the FIM only through `worker/adapters/fim_client/`.

---

## 5. `tests/`

```
tests/
├── contracts/            Schema/fixture round-trip tests; fixtures/ holds synthetic platform payloads
├── worker/               Dispatcher, handler, consumer queue selection, callback signing, R2 store, registry-vs-artifact
└── fim/                  FIM unit tests
```

Mirror the source tree; name files `test_<subject>.py`.

---

## 6. Where Does This New File Go?

| New thing | Location |
|---|---|
| A handler for a job type | `worker/jobs/handlers/<job_type_snake>.py` |
| A capability handlers need (classifier, mesh, store) | Port in `worker/ports/outbound/`, adapter in `worker/adapters/<provider>/` |
| A fake for tests | `worker/adapters/mock/` (or a test-local class) |
| Wiring | `worker/dependencies/` |
| Env/config setting | `worker/config.py` or `shared/config.py` + `.env.example` + docs |
| A domain exception | `shared/exceptions.py` |
| A contract helper | `shared/contracts/` (never hand-edit `generated.py`) |
| A script | `scripts/` |
| A design note / ADR | `docs/NN-name.md` (numbered) — and link it from `docs/README.md` |
| An agent-facing rule | `AGENTS/` |

---

## 7. Do Not

- Create `worker/models/`, `worker/helpers/`, `common/`, `lib/` — use the layers above.
- Put business logic in `routes/`, `jobs/consumer.py`, or `main.py`.
- Import an adapter from a use case or handler.
- Commit `.env`, model weights, `tmp/`, caches, `graphify-out/` or `.claude/`.
