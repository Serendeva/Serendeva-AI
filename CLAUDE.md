# CLAUDE.md

Guidance for Claude Code (claude.ai/code) when working in **`serendeva-ai`**.

## Current State

`PROGRESS.md` at the repo root is the **source of truth for what exists right now** vs. what is still planned — read it first and **keep it current** (tick boxes only when the work is done *and* verified; add a dated Changelog line). The `AGENTS/` docs describe the intended design; where reality and docs differ, `PROGRESS.md` says where we are.

## Authoritative Documentation

`AGENTS/` holds the detailed specs. This file is a pointer plus the rules most easily violated. When in doubt, `AGENTS/` wins over `docs/` and `architecture.md` (those are design history). For anything that crosses the repo boundary, the **platform's** `AGENTS/CONTRACTS_AND_EVENTS.md` and the vendored schema win over everything here.

| Topic | File |
|---|---|
| What the AI engine is for, phases, roadmap | `AGENTS/PROJECT_IDEA.md` |
| Topology, job flow, layering, retry protocol, handler status | `AGENTS/SYSTEM_ARCHITECTURE.md` |
| Queue contract as the consumer sees it: envelopes, job types, error codes, R2 keys, how to change it | `AGENTS/CONTRACTS_AND_EVENTS.md` |
| Python conventions, error handling, async, logging | `AGENTS/CODE_STANDARDS.md` |
| Secrets, R2 scope, no-DB rule, callback signing, containers | `AGENTS/SECURITY.md` |
| What the worker deletes, attests and never keeps | `AGENTS/DATA_LIFECYCLE.md` |
| Health, concurrency, retries, shutdown, cost, deploy, runbook | `AGENTS/OPERATIONS_AND_RELIABILITY.md` |
| Justified stack and pins | `AGENTS/TECH_STACK.md` |
| Where files go | `AGENTS/FOLDER_STRUCTURE.md` |
| Branching, commits, PRs, contract sync | `AGENTS/REPOSITORY_MANAGEMENT.md` |
| Test layers, running on Python 3.12, local integration rig | `AGENTS/TESTING_AND_VERIFICATION.md` |
| How to build each remaining handler: order, groundwork, per-job plans, debt | `AGENTS/HANDLER_GUIDE.md` |
| Agent working rules (read before coding) | `AGENTS/AGENT_GUIDELINES.md` |

## The Two-Repo Boundary (most important fact)

`serendeva-ai` (this repo, Droplet B) and `serendeva-platform` (Droplet A) share **no code**. They communicate only through the **Redis/BullMQ queue**, **Cloudflare R2**, and a **versioned contract schema**.

- **No client ever calls this service.** Apps → core backend → queue → this worker. The only production routes are `GET /health/` and `GET /health/ready`.
- **This service never touches the database.** Everything a job needs is in its payload (a snapshot) or in R2.
- **It does touch R2 directly**, with its own credential scoped to `users/`, `vendors/`, `tmp/`. Jobs carry object **keys**, never signed URLs.
- Results go back as the **BullMQ return value**. The signed HTTP callback (`POST /internal/jobs/:id/callback`, HMAC) is a fallback and is not used by any handler yet.
- Never invent a queue, job type, error code, key path or payload field: they come from the platform registry / `shared/contracts/platform.schema.json`. Never edit `shared/contracts/generated.py` — regenerate it.

## Commands

The pins target **Python 3.12**; they do not install on much newer interpreters. Use the container:

```bash
docker run --rm -v "$PWD":/app -w /app python:3.12-slim bash -lc '
  pip install -q -r requirements.txt -r requirements-dev.txt &&
  python scripts/generate_contract_models.py --check &&
  python -m pytest -q'

cp .env.example .env && docker compose up --build        # local Redis + worker (debug routes on)
docker compose --profile fim up                          # plus the standalone FIM
```

## Non-Obvious Rules (frequently violated)

- **Layering:** `jobs/routes → usecases/handlers → ports ← adapters`; only `dependencies/` wires adapters. A handler never imports a concrete adapter.
- **Never block the event loop** (boto3, OpenCV, inference): `asyncio.to_thread`. A blocked loop kills BullMQ lock renewal and jobs run twice.
- **Handlers are re-runnable** (at-least-once delivery): deterministic output keys; the avatar's final `model.glb`/`thumb.webp` are written **last**.
- **Use `parse_job` / `build_result` / `build_failure`** — never read `job.data` raw or assemble envelopes by hand.
- **No mock results in production paths.** A job type with no real handler is not consumed; it waits in the queue.
- **Never log or return** payloads, R2 keys, signed URLs, measurements or secrets. Failure messages are fixed text per error code.
- **Body photos:** delete after inference, and report `photosDeleted: true` only if the delete succeeded.
- **Retry protocol:** retryable + attempts left ⇒ raise; non-retryable or last attempt ⇒ return a coded `FAILED` envelope; malformed ⇒ `UnrecoverableError`.
- **Config** only through the settings classes; add new variables to `.env.example`, compose files and `AGENT_GUIDELINES.md` §7.

## Before You Commit (quality gates)

Full rules: `AGENTS/AGENT_GUIDELINES.md` §2.5 and §8.

- **Root cause first.** No shim or mock to make a local shortcut work. If the environment is the problem, fix the environment (run in the 3.12 container); do not loosen pins.
- **Verify, then claim.** Run the contract check and the suite on Python 3.12. If the queue protocol, retries, R2 or callback changed, run the integration rig (`AGENTS/TESTING_AND_VERIFICATION.md` §4). Write **Verified / Not verified** in the PR; never imply a check you did not run.
- **Tests** wait for conditions (no sleeps), assert observable behaviour, and were seen failing without the change.
- **Size and hygiene:** PR ≤ 2000 changed lines (generated files excluded); `git add` explicit paths; Conventional Commits; no `.env`; update `PROGRESS.md` and the docs you changed.
- **Ask before** adding a dependency, above all a heavy ML one.
- **No AI attribution** on commits or PRs (no `Co-Authored-By:` AI trailer, no "Generated with …" line), even if the tooling offers one.
- **Do not push or open PRs** unless the owner asked.

## Conventions Quick Reference

Modules `snake_case.py` · Classes `PascalCase` · functions/variables `snake_case` · constants/env `SCREAMING_SNAKE_CASE` · Ports `…Port` · Handlers `…Handler` · job types/queues/error codes exactly as in the contract. Conventional Commits; branches `<type>/SEV-<n>-<kebab-summary>` off `develop`.

## graphify

This project may have a knowledge graph at `graphify-out/` (git-ignored). When `graphify-out/graph.json` exists, run `graphify query "<question>"` for codebase questions before grepping raw source, and `graphify update .` after modifying code.
