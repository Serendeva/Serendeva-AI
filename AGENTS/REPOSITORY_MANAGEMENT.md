# Séréndeva AI — Repository Management & Maintenance

> How `serendeva-ai` is branched, committed, reviewed, released and kept in sync with `serendeva-platform`. It follows the platform's `AGENTS/REPOSITORY_MANAGEMENT.md` so contributors never context-switch between the two repos. Where this file is silent, the platform's applies.

---

## 1. Repository Topology

| Repo | Contains | Deploys to |
|---|---|---|
| `serendeva-platform` | API, web, mobile, shared packages, **the contract source** | Droplet A (+ Vercel/EAS for clients) |
| **`serendeva-ai`** | `worker/`, `fim/`, `shared/` (incl. vendored contract) | Droplet B |

They are coupled by exactly three things: the **queue** (Redis/BullMQ), the **bucket** (R2) and the **versioned contract schema**. There is no shared code and no submodule. Anything else that seems to couple them is a bug in the design — raise it.

---

## 2. Branching Strategy

Same model as the platform (GitFlow-lite).

```text
main            ← always deployable; protected; tagged for releases
  └── develop   ← integration branch; tests must be green
        ├── feature/SEV-123-short-description
        ├── fix/SEV-456-short-description
        ├── chore/SEV-789-short-description
        └── docs/SEV-012-short-description
hotfix/vX.Y.Z   ← from main for urgent production fixes
```

| Rule | Standard |
|---|---|
| Prefixes | `feature/ fix/ chore/ perf/ refactor/ docs/ hotfix/ release/` |
| Name | `<type>/<issue-key>-<kebab-summary>`; use `SEV-0` only for work with no ticket yet and replace it as soon as one exists |
| Base | Branch from `develop`; hotfixes from `main` |
| Lifespan | Short — a few days. Split long work |
| Never | Commit directly to `main`/`develop`; force-push a shared branch |
| Sync | Rebase on `develop` before opening/refreshing a PR |

The older `docs/06-git_workflow` describes the same three-tier flow in prose; this section is the authoritative version and adds the ticket key and the contract rules.

---

## 3. Branch Protection (to configure on GitHub)

`main` and `develop`: pull request required, ≥1 approving review, status checks required (tests on Python 3.12 and the contract `--check`), linear history, no force-push, no deletion. Status of these settings must be confirmed in the repository settings — they are policy here, not something the code enforces.

---

## 4. Commits

**Conventional Commits**: `type(scope): imperative summary`

| Type | Use |
|---|---|
| `feat` | New behaviour (a handler, an adapter, an endpoint) |
| `fix` | Bug fix |
| `refactor` | Behaviour-preserving restructuring |
| `test` | Tests only |
| `docs` | Documentation only |
| `chore` | Tooling, deps, config, Docker, `.gitignore` |
| `perf` | Performance |
| `ci` | CI configuration |

Scopes seen in this repo: `worker`, `contracts`, `fim`, `docker`, `docs`. Breaking changes: `!` and a `BREAKING CHANGE:` footer.

Rules for agents and humans:

- **Stage explicit paths** (`git add worker/jobs/dispatcher.py`), never `git add .` / `-A` — it is how `.env`, caches and scratch files get committed.
- One logical change per commit; commit bodies explain *why*.
- Never commit secrets, `.env`, model weights, `tmp/`, or tooling state.
- **No AI attribution** on commits or pull requests: no `Co-Authored-By:` trailer naming an AI and no "Generated with …" line, even when the agent tooling offers one (owner's instruction). Write the message as the project's own Conventional Commit.
- **Do not push or open PRs unless the owner asked.** Local commits are always fine.

---

## 5. Pull Requests

- **≤ 2000 changed lines**, generated files (`shared/contracts/generated.py`, `shared/contracts/platform.schema.json`) excluded. Split by layer (contract → port/adapter → handler → wiring → docs).
- Title is a Conventional Commit summary.
- Description sections:
  1. **What and why**
  2. **Contract impact** — none, additive (minor), or breaking (major)
  3. **Verified** — exactly what was run and its result (tests, regeneration check, integration rig)
  4. **Not verified** — what was not exercised (real R2, real provider, real Redis retries, the platform end-to-end…)
  5. **Docs/PROGRESS updated**
- Review checklist: `CODE_STANDARDS.md` §13 and `AGENT_GUIDELINES.md` §8.
- Squash-merge into `develop`; the squashed title is the Conventional Commit.

---

## 6. Cross-Repo Contract Management

### 6.1 Single source of truth

The platform authors every shape once, in Zod (`serendeva-platform/packages/types/contracts.ts`), exports JSON Schema, and bumps `CONTRACT_VERSION`. This repo **vendors** that schema and generates Pydantic from it. Nobody retypes a payload here.

### 6.2 Files and provenance

| File | Role |
|---|---|
| `shared/contracts/platform.schema.json` | Byte-for-byte copy of the platform's `contracts.schema.json` |
| `shared/contracts/source.json` | `{ platform commit, contract version, sha256 }` of that copy |
| `shared/contracts/generated.py` | Output of `scripts/generate_contract_models.py` |
| `tests/worker/test_registry_matches_platform.py` | Fails if `JOB_SPECS` (queues, job types, concurrency, error codes) disagrees with the artifact |

The generator **refuses to run** if the schema's hash or version does not match `source.json`, so a half-updated copy cannot produce models.

### 6.3 SemVer rules (same as the platform)

| Change | Bump | Worker action |
|---|---|---|
| Optional field added / new job type | minor | Re-vendor, regenerate; handler optional until needed |
| Rename/remove/tighten a field, type change | **major** | Coordinated rollout (§6.5) |
| Docs only | patch | Re-vendor if you want the text |

### 6.4 How to adopt a new contract version (step by step)

1. In the platform repo: confirm `CONTRACT_VERSION` and that `packages/types/schema/contracts.schema.json` is regenerated and committed.
2. Copy the file **unchanged** to `shared/contracts/platform.schema.json`.
3. Update `shared/contracts/source.json` (platform commit SHA, version, `sha256sum` of the file).
4. Regenerate — in the deploy-matching Python:
   ```bash
   docker run --rm -v "$PWD":/app -w /app python:3.12-slim bash -lc \
     "pip install -q -r requirements.txt -r requirements-dev.txt && python scripts/generate_contract_models.py"
   ```
5. Run `python scripts/generate_contract_models.py --check` and the full test suite (§TESTING 2).
6. If a job type or error code was added: extend `JOB_SPECS` / `SELECTED_SCHEMAS`, add the handler (or leave it unhandled on purpose and say so in `PROGRESS.md`).
7. Update `CONTRACTS_AND_EVENTS.md` §3/§5 and `PROGRESS.md`; commit as `chore(contracts): adopt contract vX.Y.Z`.

### 6.5 Rollout order for a breaking (major) change

1. Platform releases the new contract keeping the old fields (deprecate, do not delete).
2. **Consumer first**: the worker is updated to read old and new.
3. Producer (API) switches to the new shape.
4. Drain in-flight jobs on the old shape; confirm no old-version traffic.
5. Platform removes deprecated fields in a follow-up release; worker drops the compatibility code.

Until then a worker on the old major answers `CONTRACT_VERSION_MISMATCH`, which is the intended loud failure.

### 6.6 Anti-drift

- A CI job should fail when the vendored version is behind the platform's latest **major** (planned; same job exists on the platform side).
- Names that must match by hand, because they are configuration rather than schema: `REDIS_URL` (and database index), `QUEUE_PREFIX`, `INTERNAL_SERVICE_SECRET`, `R2_BUCKET_NAME`. Verify them when a job "never arrives".

---

## 7. Versioning & Releases

- The worker reports `workerVersion` (`serendeva-ai@<semver>`) on every result. Bump the version string when behaviour that affects results changes.
- Tags on `main`: `vX.Y.Z`. Release notes list: contract version supported, handlers enabled, model/scorer versions, config changes.
- Docker images are tagged with the git tag and short SHA; the deploy references a tag, never `latest`.
- Model/scorer versions are separate from the service version and are returned as `modelVersion` in results that have one. Changing a scorer or model requires a new `modelVersion`.

---

## 8. CI/CD

`.github/workflows/ci.yml` (added 2026-11-18; first run happens on the first PR after it merges):

| Stage | Command | Status |
|---|---|---|
| Install | `python:3.12` + `requirements.txt` + `requirements-dev.txt` | in CI |
| Contract drift | `python scripts/generate_contract_models.py --check` | in CI |
| Lint/type | `ruff check .`; `mypy worker fim` | configured and locally verified 2026-12-09; GitHub run pending |
| Tests | `python -m pytest -q` (the opt-in real-R2 test stays skipped: CI has no secrets) | in CI |
| Image build | `docker build -f Dockerfile.worker .`, then start it with `QUEUE_CONSUMER_ENABLED=false` and wait for `GET /health/` | in CI |
| Deploy (manual approval) | Droplet B compose pull/up, then smoke job | not built |

To save free-plan minutes (shared with the platform), draft PRs run nothing and a push to `develop` runs
nothing; `main` pushes and manual runs (`workflow_dispatch`) do. CI never needs credentials or model
providers. Until a PR shows CI green, the author still runs the checks locally and lists them under
**Verified**.

---

## 9. Environments & Secrets

| Env | Redis | `QUEUE_PREFIX` | R2 | Debug routes |
|---|---|---|---|---|
| local | Docker Redis | any (match the local API) | dev bucket or none | on |
| staging | own Upstash DB or prefix | `staging` | staging bucket | off |
| production | Upstash | `prod` (or empty if the platform also uses default) | production bucket, worker-scoped token | **off** |

Secrets live in the team secret store and are injected at deploy time; see `SECURITY.md` §11. `.env.example` contains placeholders only.

---

## 10. Issues & Project Management

Use the same issue tracker and `SEV-<n>` keys as the platform. Label issues `area:worker`, `area:fim`, `area:contracts`, `area:infra`. Cross-repo changes get one issue in each repo, linked, with the contract change called out.

---

## 11. Dependency Maintenance

- Pin exact versions; upgrade deliberately, one concern per PR.
- Before pinning, confirm the version exists on PyPI and installs on Python 3.12.
- Review `bullmq`, `boto3`, `pydantic` upgrades against the integration rig, not just unit tests.
- Heavy AI dependencies are reviewed for image size and licence.

---

## 12. Documentation Sync

| Change | Update |
|---|---|
| New/changed handler | `PROGRESS.md`, `SYSTEM_ARCHITECTURE.md` §6, `docs/09-bullmq-contracts.md` |
| New env var | `.env.example`, `AGENT_GUIDELINES.md` §7, compose files, `OPERATIONS_AND_RELIABILITY.md` §8 |
| Contract bump | `source.json`, `CONTRACTS_AND_EVENTS.md`, `PROGRESS.md` |
| New port/adapter | `FOLDER_STRUCTURE.md` if the shape changes |
| Security-relevant change | `SECURITY.md` |
| Cross-repo behaviour change | The platform's `AGENTS/` doc too — in a PR on that repo |

Docs and code change in the same PR. A PR that changes behaviour without touching the relevant doc is incomplete.

---

## 13. Repository Hygiene

- `.gitignore` and `.dockerignore` are policy files; extend them rather than working around them.
- No committed `.env`, weights, `tmp/`, caches, `graphify-out/`, `.claude/`.
- Delete merged branches. Keep `main` and `develop` linear.
- Quarterly: dependency review, secret rotation, prune unused adapters/mocks, re-read these docs against the code.

---

## 14. "Healthy Repo" Checklist

- [ ] `python scripts/generate_contract_models.py --check` passes
- [ ] `python -m pytest -q` passes on Python 3.12
- [ ] `PROGRESS.md` matches reality (checked boxes are verified, not hoped)
- [ ] `.env.example` lists every variable the code reads
- [ ] Vendored contract version equals (or is within the same major as) the platform's
- [ ] No handler returns mock data in production wiring
- [ ] `DEBUG_ROUTES_ENABLED` is false in every deployed compose file
- [ ] `docs/` and `AGENTS/` do not contradict each other
