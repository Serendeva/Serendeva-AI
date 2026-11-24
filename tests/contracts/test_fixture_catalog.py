"""Every job type has a valid job, success and coded failure fixture, with keys where the platform expects them."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from shared.contracts import JOB_SPECS, WORKER_ERROR_CODES, parse_job, parse_result

FIXTURES = Path(__file__).with_name("fixtures")
PREFIX = {
    "garment:process": "garment_process",
    "garment:generate-3d": "garment_generate_3d",
    "body:measure": "body_measure",
    "avatar:generate": "avatar_generate",
    "avatar:render-try-on": "avatar_render_try_on",
    "outfit:recommend": "outfit",
    "catalog:process": "catalog_process",
}
CONTRACT_ONLY = {"garment:generate-3d", "catalog:process"}


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def test_every_job_type_in_the_registry_has_a_fixture_prefix() -> None:
    assert set(PREFIX) == set(JOB_SPECS)


@pytest.mark.parametrize("job_type", sorted(PREFIX))
def test_job_success_and_failure_fixtures_parse_and_agree(job_type: str) -> None:
    prefix = PREFIX[job_type]
    job = load(f"{prefix}_job")
    parsed = parse_job(job_type, job, expected_job_id=job["jobId"])

    completed = parse_result(load(f"{prefix}_completed"), expected_job_id=job["jobId"])
    assert completed.type == job_type and completed.status == "COMPLETED" and completed.error is None
    assert completed.entity_id == parsed.entity_id  # what build_result would report for this job

    failure = parse_result(load(f"{prefix}_failed"), expected_job_id=job["jobId"])
    assert failure.type == job_type and failure.status == "FAILED" and failure.result is None
    assert failure.error is not None and failure.error.code in WORKER_ERROR_CODES
    assert failure.entity_id == parsed.entity_id


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*_job.json")), ids=lambda p: p.stem)
def test_every_job_variant_parses(path: Path) -> None:
    payload = json.loads(path.read_text())
    job_type = next(t for t, p in PREFIX.items() if path.stem.startswith(p))
    parse_job(job_type, payload, expected_job_id=payload["jobId"])


def test_avatar_keys_sit_in_the_avatar_folder_and_photos_in_the_jobs_transient_folder() -> None:
    job, result = load("avatar_generate_job"), load("avatar_generate_completed")["result"]
    folder = f"users/{job['userId']}/avatar/{job['data']['avatarId']}/"
    assert result["meshKey"] == folder + "model.glb" and result["thumbnailKey"] == folder + "thumb.webp"
    photos = f"tmp/body-photos/{job['userId']}/{job['jobId']}/"
    assert [k.rsplit("/", 1)[0] + "/" for k in job["data"]["bodyPhotoKeys"]] == [photos, photos]


def test_the_measurements_flow_sends_no_photos_and_only_contract_measurement_names() -> None:
    data = load("avatar_generate_measurements_job")["data"]
    assert data["bodyPhotoKeys"] is None
    names = {"heightCm", "chestCm", "waistCm", "hipsCm", "shoulderWidthCm", "armLengthCm", "inseamCm", "neckCircCm"}
    assert set(data["measurements"]) <= names


def test_try_on_keys_sit_inside_the_jobs_try_on_folder() -> None:
    """The platform silently skips caching any key outside this folder (try-on-keys.ts)."""
    job, result = load("avatar_render_try_on_job"), load("avatar_render_try_on_completed")["result"]
    folder = f"users/{job['userId']}/outfits/{job['data']['outfitId']}/try-on/{job['jobId']}/"
    for key in (result["previewKey"], result["sceneKey"], result["thumbnailKey"]):
        assert key is None or key.startswith(folder)
    assert (result["avatarId"], result["outfitId"]) == (job["data"]["avatarId"], job["data"]["outfitId"])


def test_body_photos_sit_in_the_jobs_transient_folder_and_are_attested_deleted() -> None:
    job, result = load("body_measure_job"), load("body_measure_completed")["result"]
    folder = f"tmp/body-photos/{job['userId']}/{job['jobId']}/"
    assert job["data"]["frontPhotoKey"].startswith(folder) and job["data"]["sidePhotoKey"].startswith(folder)
    assert job["data"]["referenceObject"] != "NONE"  # the platform never sends NONE
    assert result["photosDeleted"] is True


def test_3d_and_catalog_keys_stay_in_their_entity_folders() -> None:
    garment = load("garment_generate_3d_job")
    folder = garment["data"]["processedImageKey"].rsplit("/", 1)[0] + "/"
    result = load("garment_generate_3d_completed")["result"]
    assert all(result[k].startswith(folder) for k in ("meshKey", "textureKey", "thumbnailKey"))

    catalog = load("catalog_process_job")["data"]
    folder = f"vendors/{catalog['vendorId']}/catalog/{catalog['catalogItemId']}/"
    result = load("catalog_process_completed")["result"]
    assert catalog["originalImageKey"].startswith(folder)
    assert result["processedImageKey"].startswith(folder) and result["thumbnailKey"].startswith(folder)


@pytest.mark.xfail(strict=True, reason=(
    "Known gap: the schema makes every vendorHints field optional (default {}), but the generated model "
    "makes them required. Fix it in scripts/generate_contract_models.py, never by editing generated.py. "
    "No catalog:process job is produced yet."))
def test_a_catalog_job_with_partial_vendor_hints_parses() -> None:
    payload = load("catalog_process_job")
    payload["data"]["vendorHints"] = {}
    parse_job("catalog:process", payload)


def test_the_readme_lists_every_fixture_and_marks_the_contract_only_ones() -> None:
    readme = (FIXTURES / "README.md").read_text()
    for path in FIXTURES.glob("*.json"):
        assert path.name in readme, f"{path.name} is not documented"
    for job_type in CONTRACT_ONLY:
        row = next(line for line in readme.splitlines() if line.startswith(f"| `{job_type}`"))
        assert "contract-only" in row
