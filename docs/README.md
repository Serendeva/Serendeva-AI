# docs/ — design history and numbered notes

Current, authoritative documentation lives in [`../AGENTS/`](../AGENTS/) and [`../PROGRESS.md`](../PROGRESS.md). The files here explain **why** the repo is shaped the way it is. Where one disagrees with `AGENTS/`, `AGENTS/` wins.

| File | Covers | Status |
|---|---|---|
| [`../architecture.md`](../architecture.md) | Original architecture decision record, including the three phases of intelligence | History; the queue-based topology superseded its HTTP-first flow |
| [`03-foundation_layer.md`](./03-foundation_layer.md) | `shared/logger.py`, `shared/config.py`, `shared/exceptions.py` | Still accurate for those modules |
| [`04-ai-pipelines.md`](./04-ai-pipelines.md) | The original per-endpoint pipeline walkthrough | Describes what are now the debug routes, which are stubs (see `PROGRESS.md` §8) |
| [`06-git_workflow`](./06-git_workflow) | Original branching notes | Superseded by `AGENTS/REPOSITORY_MANAGEMENT.md` |
| [`09-bullmq-contracts.md`](./09-bullmq-contracts.md) | Queue integration details and the local verification record | Verification record is current; field-level contract text is superseded by `AGENTS/CONTRACTS_AND_EVENTS.md` |

## Adding a note

Number it in sequence (`NN-short-name.md`), say in its first lines what decision it records and its date, and add a row above. Decisions that are still open (see `AGENTS/HANDLER_GUIDE.md` §5, for example the Phase 1 mesh approach) belong here once made.
