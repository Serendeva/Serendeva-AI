"""The job registry must stay in lockstep with the platform's vendored contract artifact."""
from shared.contracts import JOB_SPECS, QUEUE_CONCURRENCY, WORKER_ERROR_CODES, job_types_for_queue
from shared.contracts.base import ARTIFACT

SCHEMAS = ARTIFACT["schemas"]
# Platform-internal queue/job types never reach this repo (CONTRACTS_AND_EVENTS.md §2.1).
PLATFORM_ONLY_JOBS = {"user:purge", "assets:sweep-orphans", "jobs:prune", "email:send", "user:export"}


def test_every_ai_job_type_is_in_the_platform_registry() -> None:
    platform_jobs = set(SCHEMAS["jobTypes"]["enum"])
    assert set(JOB_SPECS) == platform_jobs - PLATFORM_ONLY_JOBS


def test_queues_exist_in_the_platform_registry() -> None:
    queues = set(SCHEMAS["queueNames"]["enum"])
    assert {spec.queue for spec in JOB_SPECS.values()} <= queues - {"platform"}


def test_job_type_prefix_matches_its_queue_except_the_shared_ones() -> None:
    for job_type, spec in JOB_SPECS.items():
        assert job_type.split(":")[0] == spec.queue


def test_every_spec_points_at_real_schemas() -> None:
    for spec in JOB_SPECS.values():
        assert spec.data_schema in SCHEMAS and spec.result_schema in SCHEMAS


def test_concurrency_follows_the_registry() -> None:
    assert QUEUE_CONCURRENCY == {"garment": 2, "body": 1, "avatar": 1, "outfit": 4, "catalog": 2}


def test_worker_error_codes_come_from_the_artifact() -> None:
    assert "CONTRACT_VERSION_MISMATCH" in WORKER_ERROR_CODES and "INPUT_ASSET_MISSING" in WORKER_ERROR_CODES


def test_avatar_queue_carries_both_avatar_jobs() -> None:
    assert job_types_for_queue("avatar") == ("avatar:generate", "avatar:render-try-on")
