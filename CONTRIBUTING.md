# Contributing

This repository is published so that people can read the code. It is licensed **"all rights reserved"** (see `LICENSE`): outsiders cannot reuse it, and pull requests are written by the project team. If you are on the team, this is how we work.

## Before you change code

- Read `PROGRESS.md` (what exists today), `AGENTS/AGENT_GUIDELINES.md` and the part of `AGENTS/` that covers your change.
- This repository and `Serendeva-Platform` share no code; they meet at the queue contract. The platform owns it: **never edit `shared/contracts/generated.py` or invent a queue, job type or payload field.** To follow a contract change, replace `shared/contracts/platform.schema.json` with the platform's file, update `shared/contracts/source.json` and run `python scripts/generate_contract_models.py` (`AGENTS/CONTRACTS_AND_EVENTS.md`).

## Run the checks

The dependency pins target **Python 3.12**; use the container:

```bash
docker run --rm -v "$PWD":/app -w /app python:3.12-slim bash -lc '
  pip install -q -r requirements.txt -r requirements-dev.txt &&
  python scripts/generate_contract_models.py --check &&
  python -m pytest -q'
```

If you change the queue protocol, retries, storage or the callback, also run the integration rig (`AGENTS/TESTING_AND_VERIFICATION.md`).

## Workflow

1. Branch from `develop`: `<type>/SEV-<issue>-<short-summary>`.
2. Write the test first and watch it fail; a pull request is at most 2,000 changed lines (generated files excluded).
3. Commit with Conventional Commits; stage explicit paths; never commit `.env` or secrets.
4. Update `PROGRESS.md` and the docs you changed; tick a box only when the work is done **and** verified.
5. Open a draft pull request into `develop`, say what was and was not verified, and mark it ready when your checks pass. `develop` and `main` are protected: a change needs one approval from the code owner.
6. Ask before adding a dependency, above all a heavy ML one.

## Security

Report vulnerabilities privately; see `SECURITY.md`.
