# AGENTS.md

Instructions for coding agents (Codex, Copilot, Cursor, Claude, and others) working in **`serendeva-ai`**.

1. Read `PROGRESS.md` first, then `AGENTS/AGENT_GUIDELINES.md`; for a new handler, `AGENTS/HANDLER_GUIDE.md`. The detailed specs are in `AGENTS/`; `CLAUDE.md` has the same summary in a different shape.
2. This repo is the **AI worker + FIM**. It is reached only through the BullMQ queue, never by a client, and it never connects to the database. Names and payload shapes that cross the boundary come from the platform's contract (`shared/contracts/platform.schema.json`); do not invent or hand-edit them, and do not edit `shared/contracts/generated.py`.
3. Run checks on **Python 3.12** (the deploy version), using the container command in `AGENTS/TESTING_AND_VERIFICATION.md` §2. Do not loosen dependency pins to suit your interpreter.
4. Do not claim something works unless you ran it. State what you did not verify.
5. Do not push, open PRs, or touch the platform repo unless the owner explicitly asks.
6. Stage explicit paths, use Conventional Commits, keep PRs ≤ 2000 changed lines (generated files excluded), and update `PROGRESS.md` and any doc you made stale.
