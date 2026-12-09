# Séréndeva AI — Testing & Verification

> What each kind of check proves, how to run it, and how to run the worker against the real platform locally. The rule behind all of it: **unit tests prove the code they exercise; only a run against the real queue proves the repos talk.**

---

## 1. Test Pyramid

| Layer | Where | Needs | Proves |
|---|---|---|---|
| Contract tests | `tests/contracts/` | nothing | Fixtures validate; parse/serialize round-trip; failure envelopes are consistent |
| Registry test | `tests/worker/test_registry_matches_platform.py` | nothing | `JOB_SPECS` (queues, job types, concurrency, error codes) equals the vendored artifact |
| Dispatcher tests | `tests/worker/test_dispatcher.py` | nothing | The retry/failure protocol table in `SYSTEM_ARCHITECTURE.md` §5, with an injected clock |
| Handler tests | `tests/worker/test_outfit_handler.py` (+ one file per handler) | fakes | Mapping, ordering, empty-wardrobe, never-invent-ids, score scaling |
| Adapter tests | `tests/worker/test_callback_and_store.py` | fakes (no network) | HMAC signing, R2 prefix guard, `..` rejection |
| Consumer wiring | `tests/worker/test_consumer_queues.py` | nothing | Only queues with a handler are consumed; concurrency taken from the registry |
| Generator drift | `python scripts/generate_contract_models.py --check` | schema + `source.json` | `generated.py` matches the pinned schema |
| **Integration rig** | §4 | Docker, Postgres, Redis, the real API | The protocol works across the boundary |

Current count: **299 passed, 11 skipped, 1 xfailed** on Python 3.12.16 (verified 2026-12-09).

Ruff checks the selected lint rules (`E`, `F`, `I`, `B`, `UP`) at a 120-character limit. Mypy runs in strict mode over `worker/` and `fim/`; the generated contract module is checked through the generator drift command instead.

---

## 2. Running the Checks (always on Python 3.12)

The deploy image is Python 3.12 and the pins do not install on much newer interpreters (pydantic-core has no wheel for 3.14; `datamodel-code-generator` 0.28.5 fails there). Do not loosen pins. Use the container:

```bash
# from the AI repo root
docker run --rm -v "$PWD":/app -w /app python:3.12-slim bash -lc '
  pip install -q -r requirements.txt -r requirements-dev.txt &&
  ruff check . &&
  mypy worker fim &&
  python scripts/generate_contract_models.py --check &&
  python -m pytest -q
'
```

A local 3.12 virtualenv is equivalent:

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
mypy worker fim
python scripts/generate_contract_models.py --check
python -m pytest -q
```

Run only a part: `python -m pytest tests/worker/test_dispatcher.py -q`.

### 2.1 What a green run does and does not mean

Green means the code behaves as specified **with fakes**. It does not mean: Redis delivers to this worker, `bullmq` 3.4.6 honours the platform's job options, R2 accepts our credential, or the platform accepts our results. Those are §4.

### 2.2 Checking the object store (G1/G2)

`scripts/verify_object_store.py` runs the worker's own adapter against whatever store the `R2_*` settings
name: upload and compare, rewrite, delete then missing, never-written object, refused prefixes. Everything
lives under a fresh `tmp/storage-check/<id>/` prefix and is deleted at the end, even after a failure. It
prints no credentials, hosts or keys. Exit code 0 = pass, 1 = a check failed, 2 = not configured.

```bash
# the local S3 stand-in from the root docker-compose.yml (needs Docker running)
R2_ENDPOINT_URL=http://localhost:9090 R2_ACCESS_KEY_ID=local-dev R2_SECRET_ACCESS_KEY=local-dev-secret \
  R2_BUCKET_NAME=serendeva-dev python scripts/verify_object_store.py

# real R2: the worker's own token in .env (git-ignored; never paste it anywhere else)
python scripts/verify_object_store.py
```

The pytest version for real R2 (`tests/worker/test_r2_real.py`, `R2_REAL_TEST=1`) also checks that the token
cannot reach another bucket.

**Two buckets (platform repo `docs/decisions/worker-bucket.md`).** The platform repo's local rig (`pnpm rig:up` there) runs a
local S3 server with real per-bucket policies, so the same test file proves the credential split without any Cloudflare
account: set `R2_ASSETS_BUCKET_NAME`, `R2_ASSETS_ACCESS_KEY_ID`, `R2_ASSETS_SECRET_ACCESS_KEY` as well, and the tests check
that the write credential cannot write the assets bucket, that the read-only one can read it but cannot write, delete or
touch the worker's bucket, and (with `R2_SEED_ACCESS_KEY_ID` / `R2_SEED_SECRET_ACCESS_KEY`, a credential that can write
the assets bucket) that a `users/` file is read through the read-only credential while a result is written to the
worker's own bucket and never to the assets bucket. Take the values from `docker/rig/rig.env` in the platform repo, and
set `R2_ENDPOINT_URL=http://127.0.0.1:9000`. Cross-bucket behaviour on real Cloudflare R2 is not verified.

---

## 3. Writing Tests

- Test names state behaviour. One reason to fail per test.
- Prove the test can fail: revert the change (or break the assertion) and watch it go red, then restore.
- **No sleeps.** Inject time: `JobDispatcher(..., clock=lambda: fixed)`. Wait on conditions if you must wait.
- Fakes implement the port (`class FakeStore: async def get_bytes(...)`); do not patch internals.
- For every handler, cover: success; every coded failure; retryable failure *before* the last attempt (raises); retryable failure *on* the last attempt (returns coded `FAILED`); malformed message; contract major mismatch.
- Fixtures: every job type has a job, a success and a coded failure; `tests/contracts/fixtures/README.md` says which are producer-shaped and which are contract-only. They are synthetic and shaped like the platform's real snapshot builder. If the platform's builder changes, update the fixture from the platform's actual output, not from imagination.
- Never include real user data, credentials or photos in a fixture.

---

## 4. Integration Rig (real API + Postgres + Redis + worker)

This is how the queue protocol was verified on 2026-11-01. It needs the platform checked out **read-only**; do not modify the platform repo to run it.

### 4.1 Components

| Component | How | Port |
|---|---|---|
| Postgres | `docker run --name e2e-pg -e POSTGRES_PASSWORD=… -p 55432:5432 postgres:16` (use the platform's migration/seed for schema) | 55432 |
| Redis | `docker run --name e2e-redis -p 56379:6379 redis:7` | 56379 |
| Platform API | built `dist/main.js` started with an env file pointing at the two above | 3001 |
| AI worker | the real image (`Dockerfile.worker`) with `REDIS_URL` → the Redis above | 8000 |

High ports avoid clashing with other local services.

### 4.2 The settings that must match (when a job "never arrives", check these first)

| Setting | API | Worker |
|---|---|---|
| Redis host + DB index | `REDIS_URL` | `REDIS_URL` — same instance **and** database |
| BullMQ prefix | `QUEUE_PREFIX` (default `bull`) | `QUEUE_PREFIX` — same, or both empty |
| Internal secret | `INTERNAL_SERVICE_SECRET` | `INTERNAL_SERVICE_SECRET` — identical |
| Contract major | its `CONTRACT_VERSION` | vendored schema |

Inside Docker the worker reaches the host's Redis through the mapped port (`host.docker.internal`, or the compose network if you add the API there).

### 4.3 API environment gotchas (these cost time once)

- **JWT lifetimes are numbers of seconds** (for example `JWT_ACCESS_TTL=900`, `JWT_REFRESH_TTL=604800`). A value such as `15m` is accepted silently and yields a token that expires immediately, which looks like a mobile "random sign-out" bug (401 on the first protected call, then 401 on refresh). If the app signs itself out after login, check this before touching app code.
- A dummy R2 configuration is enough for the outfit flow (the worker never touches R2 for `outfit:recommend`), but any flow that signs upload URLs needs real values.
- The API must be rebuilt (`dist/`) after pulling platform changes.

### 4.4 The flow to run

1. Start Postgres, Redis, the API, then the worker (`/health/ready` must return 200).
2. Register/seed a user and ≥ 3 garments in `READY` status (the API checks ownership and READY on save).
3. Log in, open a Socket.io connection with the access token.
4. `GET /api/v1/outfits/suggestions/daily?refresh=true` ⇒ **202** with a `jobId`.
5. Expected: worker logs the job; API emits `job:completed` and `outfit:suggested` on the socket; a second `GET` returns outfits with `reasoning`, `matchScore` 0–100 and `modelVersion`.
6. Resilience: stop the worker, request again, confirm the job stays `QUEUED`, start the worker, confirm completion.

### 4.5 Failure-path checks still worth running

Not yet exercised on real Redis (listed under **Not verified** in `PROGRESS.md`):

- A handler that raises: confirm 3 attempts with backoff, then the platform shows `WORKER_FAILED`.
- A handler that returns a coded `FAILED` on the last attempt: confirm the platform stores that code.
- A message with a different contract major: confirm `CONTRACT_VERSION_MISMATCH`.
- The signed callback against the running API (valid signature, wrong secret, stale timestamp).
- R2: `ObjectStorePort` against a real bucket with a scoped token (including the prefix guard and delete).

---

## 5. Definition of Done

- [x] Ruff and mypy pass on Python 3.12
- [x] Contract check and full suite pass on Python 3.12
- [ ] New tests were seen failing without the change
- [ ] If the queue protocol, retries, R2 or callback changed: the integration rig was run, or the PR says plainly that it was not
- [ ] **Verified / Not verified** written in the PR, specific enough to repeat
- [ ] `PROGRESS.md` ticked only for what was verified

---

## 6. Known Limits of Current Coverage

| Area | State |
|---|---|
| `outfit:recommend` | Unit-tested and verified end-to-end locally (scorer is the mock) |
| Other job types | Parse/build covered by registry + contract tests; **no handlers, therefore no behavioural tests** |
| R2 adapter | Prefix guard and error mapping unit-tested; run against a real staging bucket once (2026-11-14) with `tests/worker/test_r2_real.py` (`R2_REAL_TEST=1`) |
| Callback client | Signing unit-tested; **not run against a running API** |
| Retry behaviour | Dispatcher logic unit-tested; **not run on real Redis with a failing handler** |
| Python 3.12 only | Tests are not run on other interpreters |
| Load / soak | None |
| FIM quality | None — the scorer is a constant |
