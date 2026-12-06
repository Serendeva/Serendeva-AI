"""Contract behaviour is verified offline; no Redis or model providers needed."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft7Validator, FormatChecker

from shared.contracts import (
    CONTRACT_VERSION,
    ContractValidationError,
    ContractVersionMismatchError,
    parse_outfit_job,
    parse_outfit_result,
    serialize_outfit_result,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).with_name("fixtures")
ARTIFACT = json.loads((ROOT / "shared/contracts/platform.schema.json").read_text())


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"outfit_{name}.json").read_text())


def change(payload: dict, path: tuple, value: object) -> dict:
    target = payload
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return payload


def test_backend_shaped_job_preserves_snapshot_and_exposes_python_names() -> None:
    payload = fixture("job")
    job = parse_outfit_job(payload, expected_job_id=payload["jobId"])
    assert job.contract_version == CONTRACT_VERSION == "1.2.0"
    assert job.data.constraints.max_results == 5
    assert job.data.user == payload["data"]["user"]
    assert job.data.garments == payload["data"]["garments"]
    assert job.model_dump(mode="json", by_alias=True) == payload


@pytest.mark.parametrize("name", ["completed", "failed"])
def test_result_round_trip_is_json_safe_camel_case_and_schema_valid(name: str) -> None:
    payload = fixture(name)
    result = parse_outfit_result(payload, expected_job_id=payload["jobId"])
    wire = serialize_outfit_result(result)
    assert json.loads(json.dumps(wire, allow_nan=False)) == payload
    Draft7Validator(
        ARTIFACT["schemas"]["resultEnvelope"], format_checker=FormatChecker()
    ).validate(wire)
    if result.status == "COMPLETED":
        Draft7Validator(ARTIFACT["schemas"]["outfitRecommendResult"]).validate(
            wire["result"]
        )
        assert wire["result"]["outfits"][0]["matchScore"] == 75


def test_fixtures_reference_same_job_and_input_garments() -> None:
    job = parse_outfit_job(fixture("job"))
    result = parse_outfit_result(fixture("completed"), expected_job_id=job.job_id)
    expected = {garment["id"] for garment in job.data.garments}
    assert result.result is not None
    assert {
        item.garment_id for outfit in result.result.outfits for item in outfit.items
    } == expected


@pytest.mark.parametrize(
    "path",
    [
        ("jobId",),
        ("userId",),
        ("contractVersion",),
        ("enqueuedAt",),
        ("data",),
        ("data", "occasion"),
        ("data", "weather"),
        ("data", "calendarEventId"),
        ("data", "constraints", "budget"),
        ("data", "garments"),
    ],
)
def test_required_fields_cannot_be_omitted_even_when_nullable(path: tuple) -> None:
    payload = fixture("job")
    target = payload
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    with pytest.raises(ContractValidationError):
        parse_outfit_job(payload)


@pytest.mark.parametrize(
    "path,value",
    [
        (("data", "requestType"), "daily"),
        (("data", "occasion"), "BEACH_DAY"),
        (("data", "constraints", "includeVendorItems"), "false"),
        (("data", "constraints", "maxResults"), "5"),
        (("data", "constraints", "maxResults"), True),
        (("data", "constraints", "maxResults"), 0),
        (("data", "constraints", "maxResults"), -1),
        (("data", "constraints", "maxResults"), 1.5),
        (("data", "garments"), ["garment_demo_top"]),
        (("enqueuedAt",), "not-a-timestamp"),
        (("enqueuedAt",), "2026-10-27T09:00:00"),
        (("enqueuedAt",), "2026-02-30T09:00:00Z"),
    ],
)
def test_invalid_inputs_are_rejected_without_pydantic_type_coercion(
    path: tuple, value: object
) -> None:
    with pytest.raises(ContractValidationError):
        parse_outfit_job(change(fixture("job"), path, value))


@pytest.mark.parametrize("payload", [None, [], "not an object", {}])
def test_malformed_envelopes_are_rejected(payload: object) -> None:
    with pytest.raises(ContractValidationError):
        parse_outfit_job(payload)


def test_defaulted_catalog_candidates_are_optional_and_not_shared() -> None:
    payload = fixture("job")
    del payload["data"]["catalogCandidates"]
    first = parse_outfit_job(payload)
    first.data.catalog_candidates.append({"id": "example"})
    assert parse_outfit_job(payload).data.catalog_candidates == []


def test_additive_fields_are_ignored_but_open_snapshot_records_are_preserved() -> None:
    payload = fixture("job")
    payload["futureEnvelopeField"] = "ignored"
    payload["data"]["futureOption"] = True
    payload["data"]["user"]["futurePreference"] = "preserved"
    payload["data"]["garments"][0]["futureAttribute"] = [1, 2]
    job = parse_outfit_job(payload)
    wire = job.model_dump(mode="json", by_alias=True)
    assert "futureEnvelopeField" not in wire
    assert "futureOption" not in wire["data"]
    assert wire["data"]["user"]["futurePreference"] == "preserved"
    assert wire["data"]["garments"][0]["futureAttribute"] == [1, 2]


@pytest.mark.parametrize("version", ["1.0.0", "1.2.0", "1.3.0", "1.2.1+build.1"])
def test_same_major_additive_versions_are_accepted(version: str) -> None:
    assert (
        parse_outfit_job(
            change(fixture("job"), ("contractVersion",), version)
        ).contract_version
        == version
    )


@pytest.mark.parametrize(
    "version", ["2.0.0", "0.9.0", "latest", "1", "01.2.0", "1.2.0-01"]
)
@pytest.mark.parametrize(
    "parse,name", [(parse_outfit_job, "job"), (parse_outfit_result, "completed")]
)
def test_invalid_or_incompatible_versions_are_rejected(
    parse, name: str, version: str
) -> None:
    with pytest.raises(ContractVersionMismatchError, match="CONTRACT_VERSION_MISMATCH"):
        parse(change(fixture(name), ("contractVersion",), version))


@pytest.mark.parametrize(
    "parse,name", [(parse_outfit_job, "job"), (parse_outfit_result, "completed")]
)
def test_envelope_id_must_match_queue_entry_id(parse, name: str) -> None:
    with pytest.raises(ContractValidationError, match="jobId"):
        parse(fixture(name), expected_job_id="different-job")


@pytest.mark.parametrize(
    "path,value",
    [
        (("type",), "garment:process"),
        (("status",), "PROCESSING"),
        (("result",), None),
        (("result", "outfits", 0, "source"), "wardrobe"),
        (("result", "outfits", 0, "items", 0, "category"), "shirt"),
        (("result", "outfits", 0, "matchScore"), "75"),
        (("result", "outfits", 0, "occasion"), "PICNIC"),
        (("error",), {"code": "TEST", "message": "error", "retryable": False}),
        (("finishedAt",), "2026-10-27T08:00:00Z"),
    ],
)
def test_invalid_success_results_are_rejected(path: tuple, value: object) -> None:
    with pytest.raises(ContractValidationError):
        parse_outfit_result(change(fixture("completed"), path, value))


@pytest.mark.parametrize(
    "path",
    [
        ("result",),
        ("error",),
        ("result", "outfits", 0, "reasoning"),
        ("result", "outfits", 0, "occasion"),
        ("result", "outfits", 0, "items", 0, "catalogItemId"),
    ],
)
def test_required_result_fields_including_nulls_cannot_be_omitted(path: tuple) -> None:
    payload = fixture("completed")
    target = payload
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    with pytest.raises(ContractValidationError):
        parse_outfit_result(payload)


@pytest.mark.parametrize(
    "path,value",
    [
        (("error",), None),
        (("error", "retryable"), "false"),
        (("result",), fixture("completed")["result"]),
    ],
)
def test_failed_results_require_an_error_and_no_success_payload(
    path: tuple, value: object
) -> None:
    with pytest.raises(ContractValidationError):
        parse_outfit_result(change(fixture("failed"), path, value))


def test_empty_suggestions_are_a_valid_completed_result() -> None:
    payload = change(fixture("completed"), ("result", "outfits"), [])
    assert (
        serialize_outfit_result(parse_outfit_result(payload))["result"]["outfits"] == []
    )


def test_serialization_revalidates_mutated_models() -> None:
    result = parse_outfit_result(fixture("completed"))
    result.type = "wrong-job"
    with pytest.raises(ContractValidationError):
        serialize_outfit_result(result)


def test_serialization_normalizes_offset_timestamps_for_backend_zod() -> None:
    payload = fixture("completed")
    payload["startedAt"] = "2026-10-27T14:30:01+05:30"
    payload["finishedAt"] = "2026-10-27T14:30:02+05:30"
    wire = serialize_outfit_result(parse_outfit_result(payload))
    assert wire["startedAt"] == "2026-10-27T09:00:01Z"
    assert wire["finishedAt"] == "2026-10-27T09:00:02Z"


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_model_scores_cannot_be_sent_as_json(value: float) -> None:
    payload = change(
        fixture("completed"), ("result", "outfits", 0, "matchScore"), value
    )
    with pytest.raises(ContractValidationError, match="finite JSON"):
        parse_outfit_result(payload)


def test_python_objects_cannot_be_hidden_in_open_snapshot_records() -> None:
    payload = fixture("job")
    payload["data"]["user"]["invalidValue"] = object()
    with pytest.raises(ContractValidationError, match="finite JSON"):
        parse_outfit_job(payload)


def test_validation_error_does_not_include_private_snapshot_values() -> None:
    secret = "private-user-context-example"
    payload = change(fixture("job"), ("data", "constraints", "maxResults"), secret)
    with pytest.raises(ContractValidationError) as caught:
        parse_outfit_job(payload)
    assert secret not in str(caught.value)


def test_pinned_artifact_matches_provenance_and_contains_valid_schemas() -> None:
    raw = (ROOT / "shared/contracts/platform.schema.json").read_bytes()
    source = json.loads((ROOT / "shared/contracts/source.json").read_text())
    assert hashlib.sha256(raw).hexdigest() == source["schemaSha256"]
    assert ARTIFACT["contractVersion"] == source["contractVersion"] == CONTRACT_VERSION
    for schema in ARTIFACT["schemas"].values():
        Draft7Validator.check_schema(schema)


def test_generated_models_match_pinned_artifact() -> None:
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts/generate_contract_models.py"), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
