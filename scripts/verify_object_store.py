"""Verify the configured object store end to end with the worker's own adapter.

Reads the same R2_* settings the worker uses (environment or .env) and runs upload, download and
compare, rewrite, delete, missing-object and refused-prefix checks under a throwaway tmp/ prefix that it
cleans up. Prints no credentials, endpoint hosts or keys.

    # local S3 stand-in (root docker-compose.yml), from the AI repo root:
    R2_ENDPOINT_URL=http://localhost:9090 R2_ACCESS_KEY_ID=local-dev R2_SECRET_ACCESS_KEY=local-dev-secret \
      R2_BUCKET_NAME=serendeva-dev python scripts/verify_object_store.py

    # real R2: put the worker's own token in .env (never paste it anywhere else), then
    python scripts/verify_object_store.py

Exit code: 0 all checks passed, 1 a check failed, 2 the store is not configured.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))  # so `python scripts/verify_object_store.py` works from the repo root

from shared.exceptions import ConfigurationError  # noqa: E402
from worker.config import Settings  # noqa: E402
from worker.dependencies.object_store import build_object_store  # noqa: E402
from worker.utils.storage_check import CheckResult, run_storage_check  # noqa: E402


def report(results: list[CheckResult]) -> int:
    for result in results:
        line = f"{'PASS' if result.passed else 'FAIL'}  {result.name}"
        print(f"{line}: {result.detail}" if result.detail else line)
    failed = sum(not r.passed for r in results)
    print(f"\n{len(results) - failed}/{len(results)} checks passed")
    return 0 if failed == 0 else 1


def main() -> int:
    settings = Settings()
    try:
        store = build_object_store(settings)
    except ConfigurationError as error:
        print(f"Object store not configured: {error}")  # names the empty setting, never a value
        return 2
    print(f"Checking bucket '{settings.R2_BUCKET_NAME}' with the worker's credential\n")
    return report(asyncio.run(run_storage_check(store)))


if __name__ == "__main__":
    sys.exit(main())
