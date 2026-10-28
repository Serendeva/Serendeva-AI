# Serendeva-AI
# Séréndeva AI Service — Documentation Index

This folder documents `serendeva-ai` — the Python AI service consisting
of `worker/` (CV pipelines + BullMQ consumer) and `fim/` (Fashion
Intelligence Model, outfit recommendation).

Read in this order:

| # | Document | What it covers |
|---|---|---|
| 01 | `01-getting-started.md` | *(not yet written)* — clone, install, run both services locally |
| 02 | `02-project-structure.md` | *(not yet written)* — folder-by-folder tour of `worker/`, `fim/`, `shared/` |
| 03 | [`03-foundation-layer.md`](./03-foundation-layer.md) | Deep dive on `shared/logger.py`, `shared/config.py`, `shared/exceptions.py` |
| 04 | [`04-ai-pipelines.md`](./04-ai-pipelines.md) | All 6 endpoints end to end — request lifecycle, DI wiring, per-endpoint build recipes |
| 05 | `05-model-phases.md` | *(not yet written)* — Phase 1/2/3 roadmap, which adapter handles what |
| 06 | [`06-git-workflow.md`](./06-git-workflow.md) | Branching strategy — main / develop / feature |
| 07 | [`07-event-driven-decision.md`](./07-event-driven-decision.md) | Why every endpoint goes through NestJS's BullMQ queue |
| 08 | [`08-worker-fim-restructure.md`](./08-worker-fim-restructure.md) | Why and how the project moved from a flat `app/` layout to `worker/` + `fim/` + `shared/` |
| 09 | [BullMQ contract integration](./docs/09-bullmq-contracts.md) | Pinned backend schema, generated Python models, outfit job fixtures, validation and regeneration |

The root-level `ARCHITECTURE.md` (one directory up) is the single
source of truth for the current architecture — folder structure,
dependency rules, endpoint contracts, and phase plan. Read it first if
you're only going to read one document. Everything in this `docs/`
folder either explains the reasoning behind a decision already
reflected in `ARCHITECTURE.md`, or gives a deeper walkthrough of a
specific piece than that reference document has room for.

## Status note

Documents marked *(not yet written)* are placeholders in the reading
order. They'll be filled in as the corresponding part of the codebase
is actually built — `04-ai-pipelines.md` in particular is more useful
once `worker/usecases/` and `fim/usecases/` exist and can be linked to
directly, rather than describing hypothetical file paths.
