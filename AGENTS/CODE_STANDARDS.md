# Séréndeva AI — Code Standards

> Python conventions for `serendeva-ai`. These mirror the spirit of the platform's `CODE_STANDARDS.md` (strict types, one responsibility per file, no hidden coupling) translated into Python idiom. Agents: this is what "follow the coding guidelines" means here.

---

## 1. Language & Tooling

| Item | Standard |
|---|---|
| Python | **3.12** (the deploy image). Do not use syntax or stdlib features newer than 3.12; do not rely on behaviour of the laptop's Python |
| Typing | Full annotations on every function; `from __future__ import annotations` at the top of modules |
| Models | Pydantic v2 for anything crossing a boundary; `@dataclass(frozen=True)` for internal values |
| Interfaces | `typing.Protocol` for ports (no ABC inheritance needed) |
| Async | `asyncio`; the whole worker is a single event loop |
| Format | Ruff checks the configured rules at a 120-col limit; double quotes |
| Imports | stdlib / third-party / first-party blocks, absolute imports only (`from shared.contracts import …`) |
| Lint/type | Ruff (`E,F,I,B,UP`) and strict mypy on `worker/` and `fim/`; both run in CI |

> Mypy ignores diagnostics only in the generated `shared.contracts.generated` module; contract drift is checked separately. The untyped BullMQ, scikit-learn and onnxruntime dependencies are each limited to a targeted missing-import override.

---

## 2. File & Module Rules

- **One responsibility per module.** A handler file holds one handler; an adapter file one adapter. If a file passes ~300 lines, split it by responsibility, not by arbitrary size.
- **No wildcard imports.** Public surface of a package is whatever `__init__.py` re-exports and nothing else.
- **No import-time side effects.** No network, no file reads, no model loads, no `get_settings()` calls at import. Construction happens in `dependencies/` or the FastAPI lifespan.
- **No circular imports.** The layering in `SYSTEM_ARCHITECTURE.md` §4 makes them structurally impossible; if you hit one, a dependency points the wrong way.
- **Generated code is read-only.** `shared/contracts/generated.py` carries a header and is overwritten by the generator.

---

## 3. Naming

See `AGENT_GUIDELINES.md` §4. Additionally:

- Handlers are named after the job type, not the model they use: `garment:process` → `GarmentProcessHandler` in `garment_process.py`.
- An adapter is named `<Provider><Thing>`: `R2ObjectStore`, `ClaudeClothingClassifier`, `InProcessFimRecommender`.
- Tests mirror the source tree: `worker/jobs/dispatcher.py` → `tests/worker/test_dispatcher.py`.
- Private helpers start with `_`; nothing outside the module imports an underscored name.

---

## 4. Types

```python
# GOOD — explicit, narrow
async def get_bytes(self, key: str) -> bytes: ...
def parse_job(job_type: str, payload: Mapping[str, object], *, expected_job_id: str | None = None) -> ParsedJob: ...

# BAD — hides the contract
def parse_job(job_type, payload):
    ...
```

- Prefer `X | None` over `Optional[X]` and built-in generics (`list[str]`) over `typing.List`.
- Use `Literal[...]` for closed string sets that are not already generated.
- `Any` is allowed only at a true boundary (`json.loads` output, third-party untyped return) and must be narrowed in the next statement.
- Keyword-only arguments (`*,`) for any function with more than two parameters, or with booleans.
- Never mutate an argument; return a new value.

---

## 5. Contract Types

- **Inbound:** `parse_job(...)` → `ParsedJob` (typed `data`). Do not read `job.data` directly in a handler.
- **Outbound:** build the generated result model and return it; the dispatcher wraps it with `build_result`. Do not assemble envelope dicts by hand.
- The wire form is camelCase; Python is snake_case. Use `model_dump(by_alias=True, mode="json")` only inside `shared/contracts` helpers — never sprinkle aliases through handlers.
- Do not subclass or monkey-patch generated models. Wrap or map instead.

---

## 6. Error Handling

### 6.1 Domain exceptions

Defined in `shared/exceptions.py`. Use the narrowest one; add a new subclass rather than raising a bare `Exception`/`ValueError` across a layer.

| Exception | Raised by | Becomes |
|---|---|---|
| `ImageDownloadError` | R2 adapter on missing/unreadable key | `INPUT_ASSET_MISSING` |
| `JobFailedError(code, message, retryable)` | handlers, when the failure maps to a contract code | A coded `FAILED` envelope (or a retry, per §6.3) |
| `ContractValidationError` | `shared/contracts` | Permanent failure (bad message) |
| `ContractVersionMismatchError` | `shared/contracts` | `CONTRACT_VERSION_MISMATCH` envelope |
| `RetryableJobError` / `PermanentJobError` | dispatcher | BullMQ retry / `UnrecoverableError` |
| other `Exception` | anywhere | Treated as transient: retried, then `WORKER_FAILED` |

### 6.2 Rules

- Raise at the point you know the cause; translate **once**, at the edge (dispatcher for jobs, route layer for HTTP).
- Preserve the cause: `raise JobFailedError(...) from exc`.
- Messages are fixed text. If you need detail for debugging, log it at the raise site with `jobId` and the exception *type*, never with keys or user data.
- Catching `Exception` is allowed only in the dispatcher (to classify) and in a top-level `main`/lifespan (to guarantee shutdown). Everywhere else catch specific types.

### 6.3 Choosing retryable

| Cause | `retryable` |
|---|---|
| Input absent / user must act (`INPUT_ASSET_MISSING`, low confidence, no landmarks) | `False` |
| Provider timeout, 5xx, rate limit, connection reset | `True` |
| Provider 4xx for a bad request we built | `False` (it is a bug; fix the code) |
| Out-of-memory, model failed to load | `True` once, then page someone — it will not fix itself |

---

## 7. Async & Concurrency

- Anything that can block longer than ~50 ms (boto3, OpenCV, PIL on large images, model inference, mesh ops) runs in `asyncio.to_thread` or a process pool. This is a correctness rule, not an optimisation: a blocked loop stops BullMQ lock renewal and every in-flight job stalls and is re-queued.
- Never `time.sleep`; use `await asyncio.sleep` (and inject a clock where tests need determinism).
- Every awaited network operation has a **timeout** (`asyncio.timeout(...)` or the client's own).
- Create heavy objects (model, HTTP client, S3 client) once and reuse; never per job.
- Do not share mutable state between jobs. Handlers are constructed once but must hold no per-job state on `self`.
- Cancellation: do not swallow `asyncio.CancelledError`; shutdown relies on it.

---

## 8. Logging

```python
from shared.logger import setup_logger
logger = setup_logger(__name__)

logger.info("job %s (%s) started on queue %s", job_id, job_type, queue)
```

Allowed in logs: `jobId`, `traceId`, job type, queue, attempt number, durations, counts, error **codes**, exception **type names**, adapter/model version.

Forbidden in logs: the payload, R2 keys, signed URLs, user ids together with keys, measurements, image bytes/dimensions that identify a person, secrets, provider responses, prompts that include user data.

Levels: `debug` development only; `info` lifecycle events (start, finish, retry scheduled); `warning` recoverable anomalies; `error` job failed permanently or an invariant broke. One log line per event — no log-and-raise duplication (log where it is handled, not where it is raised). The logger currently emits plain-text lines (`%s` style arguments); structured JSON logging is planned.

---

## 9. Configuration

- All configuration is read through the settings classes in `shared/config.py` and `worker/config.py` (`pydantic-settings`). No `os.environ` outside them.
- Required in production = no default (`docker-compose.prod.yml` also uses `${VAR:?}`) so a missing value fails at boot, not mid-job.
- Never default a secret to a usable value. An empty `INTERNAL_SERVICE_SECRET` makes the callback client refuse to sign.
- Adding a setting means: settings class, `.env.example`, `docker-compose*.yml` where relevant, `AGENT_GUIDELINES.md` §7, and a test.

---

## 10. Tests (code-level standards)

- `pytest` with `asyncio_mode = auto`. Async tests are plain `async def test_…`.
- Test names describe behaviour: `test_last_attempt_returns_coded_failure_instead_of_raising`.
- Arrange with **fakes** implementing the port; do not patch module internals when a port exists.
- No network, no real Redis, no real R2, no sleeps in unit tests. The integration rig is separate (`TESTING_AND_VERIFICATION.md` §4).
- Fixtures that mimic platform payloads live in `tests/contracts/fixtures/` and are shaped like the platform's real snapshot builder. They contain no real user data, credentials or photos.
- A bug fix starts with a failing test.

---

## 11. Comments & Docstrings

- Public functions, ports and handlers: a short docstring stating purpose, inputs/outputs that are not obvious from the types, and the errors raised.
- Comments explain **why**, not what. Link the contract section or platform doc when a rule comes from there ("platform `DATA_LIFECYCLE.md` §2").
- No commented-out code. No TODO without an owner or a `PROGRESS.md` entry.
- Do not leave debugging prints, personal notes, or tooling traces in committed files.

---

## 12. Dependencies

- Runtime, consumer and contract dependencies: `requirements.txt` (pinned `==`).
- Heavy AI dependencies: `requirements-ai.txt`, installed with `--build-arg INSTALL_AI=true`.
- Dev/test/generator: `requirements-dev.txt`.
- Before pinning: confirm the version exists on PyPI **and installs on Python 3.12** (`docker run --rm python:3.12-slim pip install --dry-run …`). A pin that does not exist cost us a real debugging session (`bullmq==2.8.2` never existed; the correct line is 3.x).
- Adding a heavy library needs approval and a note on image size and memory.

---

## 13. Review Checklist (for reviewers and for the author before asking)

- Layering respected? (no adapter import in a handler)
- Every function typed? No `Any` without a reason?
- Blocking work off the loop? Timeouts on network calls?
- No sensitive data in logs or error messages?
- Handler re-runnable? Deterministic output keys?
- Contract names/shapes from `shared/contracts`, nothing hand-typed?
- Tests fail without the change? No sleeps?
- Docs and `PROGRESS.md` updated?
