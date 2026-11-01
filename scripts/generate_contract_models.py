"""Generate the first queue contract models from the backend's exported artifact.

Run from any directory with the AI repository's Python environment:
    python scripts/generate_contract_models.py
    python scripts/generate_contract_models.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_DIR = ROOT / "shared" / "contracts"
SCHEMA_PATH = CONTRACT_DIR / "platform.schema.json"
SOURCE_PATH = CONTRACT_DIR / "source.json"
OUTPUT_PATH = CONTRACT_DIR / "generated.py"
# Every wire shape the worker touches: the two envelopes, plus the input and result of each job type.
SELECTED_SCHEMAS = {
    "jobEnvelope": "JobEnvelope",
    "resultEnvelope": "ResultEnvelope",
    "garmentProcessData": "GarmentProcessData",
    "garmentProcessResult": "GarmentProcessResult",
    "garmentGenerate3dData": "GarmentGenerate3dData",
    "garmentGenerate3dResult": "GarmentGenerate3dResult",
    "bodyMeasureData": "BodyMeasureData",
    "bodyMeasureResult": "BodyMeasureResult",
    "avatarGenerateData": "AvatarGenerateData",
    "avatarGenerateResult": "AvatarGenerateResult",
    "avatarRenderTryOnData": "AvatarRenderTryOnData",
    "avatarRenderTryOnResult": "AvatarRenderTryOnResult",
    "outfitRecommendData": "OutfitRecommendData",
    "outfitRecommendResult": "OutfitRecommendResult",
    "catalogProcessData": "CatalogProcessData",
    "catalogProcessResult": "CatalogProcessResult",
}


def generate_models() -> str:
    """Wrap the exported schema map as draft-07 definitions for the generator."""
    raw = SCHEMA_PATH.read_bytes()
    artifact = json.loads(raw)
    source = json.loads(SOURCE_PATH.read_text())
    if artifact["contractVersion"] != source["contractVersion"]:
        raise ValueError("Pinned schema and source metadata have different versions")
    if hashlib.sha256(raw).hexdigest() != source["schemaSha256"]:
        raise ValueError("Pinned schema hash differs from source metadata")

    definitions = {
        model_name: artifact["schemas"][schema_name]
        for schema_name, model_name in SELECTED_SCHEMAS.items()
    }
    schema = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "ContractModels",
        "type": "object",
        "properties": {name: {"$ref": f"#/definitions/{name}"} for name in definitions},
        "definitions": definitions,
    }
    with TemporaryDirectory(prefix="serendeva-contracts-") as directory:
        input_path = Path(directory) / "contracts.json"
        output_path = Path(directory) / "models.py"
        input_path.write_text(json.dumps(schema))
        subprocess.run(
            [
                sys.executable,
                "-m",
                "datamodel_code_generator",
                "--input",
                str(input_path),
                "--input-file-type",
                "jsonschema",
                "--output",
                str(output_path),
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--target-python-version",
                "3.12",
                "--output-datetime-class",
                "AwareDatetime",
                "--snake-case-field",
                "--use-standard-collections",
                "--use-union-operator",
                "--enum-field-as-literal",
                "all",
                "--strip-default-none",
                "--strict-nullable",
                "--use-double-quotes",
                "--disable-timestamp",
            ],
            check=True,
        )
        return output_path.read_text()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Fail if committed models drift"
    )
    args = parser.parse_args()
    generated = generate_models()
    if args.check:
        if not OUTPUT_PATH.exists() or OUTPUT_PATH.read_text() != generated:
            print(
                "Contract models are stale; run scripts/generate_contract_models.py",
                file=sys.stderr,
            )
            return 1
        print("Contract models match the pinned schema")
    else:
        OUTPUT_PATH.write_text(generated)
        print(f"Generated {OUTPUT_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
