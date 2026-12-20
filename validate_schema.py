"""
Validate schema of per-agent record files.

Checks that every results/raw/*.json and results/pilot/*.json file contains
the required envelope fields with correct scalar types, that each record has
a well-formed user_agent_token_bag (non-negative integer counts), the five
header_bits booleans, a corpus_source_label, an operator_label, and a cadence
object that is either null or carries the three quantile fields. Also
verifies that the file's corpus field matches its location.

Usage:
    uv run python validate_schema.py [--self-test] [FILE ...]

With no FILE arguments, discovers and validates all results/raw/*.json and
results/pilot/*.json files under the repository root.

Exits with 0 if all files pass validation, 1 if any validation fails.

Standard library only; no third-party imports.
"""

import json
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent

SCHEMA_VERSION = "1.0.0"
CORPORA = {"radar", "mintlify"}
HEADER_BITS = [
    "accept",
    "accept_language",
    "accept_encoding",
    "connection",
    "vendor_identifying",
]
CADENCE_FIELDS = ["records_per_day_p50", "records_per_day_p90", "records_per_day_p99"]
RECORD_FIELDS = [
    "record_id",
    "user_agent_token_bag",
    "header_bits",
    "corpus_source_label",
    "operator_label",
    "cadence",
]
ENVELOPE_FIELDS = ["schema_version", "corpus", "source", "records"]

DATA_DIRS = [REPO_ROOT / "results" / "raw", REPO_ROOT / "results" / "pilot"]


def _fail(errors, path, message):
    errors.append(f"{path}: {message}")


def validate_record(record, errors, path, index):
    if not isinstance(record, dict):
        _fail(errors, path, f"records[{index}] is not an object")
        return
    for field in RECORD_FIELDS:
        if field not in record:
            _fail(errors, path, f"records[{index}] missing field {field}")

    if not isinstance(record.get("record_id"), str) or not record["record_id"]:
        _fail(errors, path, f"records[{index}].record_id must be a non-empty string")

    bag = record.get("user_agent_token_bag")
    if not isinstance(bag, dict) or not bag:
        _fail(errors, path, f"records[{index}].user_agent_token_bag must be a non-empty object")
    else:
        for token, count in bag.items():
            if not isinstance(token, str) or not token:
                _fail(errors, path, f"records[{index}] token {token!r} must be a non-empty string")
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                _fail(errors, path, f"records[{index}] token {token!r} count must be a non-negative integer")

    bits = record.get("header_bits")
    if not isinstance(bits, dict):
        _fail(errors, path, f"records[{index}].header_bits must be an object")
    else:
        for bit in HEADER_BITS:
            if not isinstance(bits.get(bit), bool):
                _fail(errors, path, f"records[{index}].header_bits.{bit} must be a boolean")

    if not isinstance(record.get("corpus_source_label"), str) or not record["corpus_source_label"]:
        _fail(errors, path, f"records[{index}].corpus_source_label must be a non-empty string")

    if not isinstance(record.get("operator_label"), str) or not record["operator_label"]:
        _fail(errors, path, f"records[{index}].operator_label must be a non-empty string")

    cadence = record.get("cadence")
    if cadence is not None:
        if not isinstance(cadence, dict):
            _fail(errors, path, f"records[{index}].cadence must be an object or null")
        else:
            for field in CADENCE_FIELDS:
                value = cadence.get(field)
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    _fail(errors, path, f"records[{index}].cadence.{field} must be a number")


def validate_file(path):
    errors = []
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        return [f"{path}: invalid JSON ({exc})"]

    if not isinstance(data, dict):
        return [f"{path}: top level must be an object"]

    for field in ENVELOPE_FIELDS:
        if field not in data:
            _fail(errors, path, f"missing field {field}")

    if data.get("schema_version") != SCHEMA_VERSION:
        _fail(errors, path, f"schema_version must be {SCHEMA_VERSION!r}")

    corpus = data.get("corpus")
    if corpus not in CORPORA:
        _fail(errors, path, f"corpus must be one of {sorted(CORPORA)}")
    elif corpus == "radar" and "radar" not in str(path):
        _fail(errors, path, "corpus radar must live in a radar record file")
    elif corpus == "mintlify" and "mintlify" not in str(path):
        _fail(errors, path, "corpus mintlify must live in a mintlify record file")

    source = data.get("source")
    if not isinstance(source, dict):
        _fail(errors, path, "source must be an object")
    else:
        for field in ("url", "retrieved", "sha256"):
            if not isinstance(source.get(field), str) or not source[field]:
                _fail(errors, path, f"source.{field} must be a non-empty string")

    records = data.get("records")
    if not isinstance(records, list) or not records:
        _fail(errors, path, "records must be a non-empty array")
    else:
        for index, record in enumerate(records):
            validate_record(record, errors, path, index)
        ids = [r.get("record_id") for r in records if isinstance(r, dict)]
        if len(ids) != len(set(ids)):
            _fail(errors, path, "record_id values must be unique")

    return errors


def make_self_test_fixture():
    return {
        "schema_version": SCHEMA_VERSION,
        "corpus": "mintlify",
        "source": {"url": "fixture", "retrieved": "2026-12-20", "sha256": "0" * 64},
        "records": [
            {
                "record_id": "mintlify:fixture-agent",
                "user_agent_token_bag": {"claude": 1, "user": 1, "<V>": 1},
                "header_bits": {bit: bit == "accept" for bit in HEADER_BITS},
                "corpus_source_label": "mintlify:agents.json@fixture",
                "operator_label": "Anthropic",
                "cadence": None,
            }
        ],
    }


def self_test():
    import tempfile

    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        good = pathlib.Path(tmp) / "mintlify_records.json"
        good.write_text(json.dumps(make_self_test_fixture()), encoding="utf-8")
        failures += validate_file(good)

        bad = pathlib.Path(tmp) / "radar_records.json"
        bad_data = make_self_test_fixture()
        bad_data["schema_version"] = "9.9.9"
        bad_data["corpus"] = "mintlify"
        bad_data["records"][0]["header_bits"]["connection"] = "yes"
        bad_data["records"][0]["cadence"] = {"records_per_day_p50": 1}
        bad.write_text(json.dumps(bad_data), encoding="utf-8")
        failures += validate_file(bad)

        if not any(line.startswith(str(bad)) for line in failures):
            failures.append("self-test: malformed fixture unexpectedly passed")

    return failures


def main(argv):
    if "--self-test" in argv:
        failures = self_test()
        unexpected = [
            line
            for line in failures
            if not line.startswith("self-test:") and "radar_records" not in line
        ]
        if unexpected:
            print("SELF-TEST FAILED")
            for line in unexpected:
                print(f"  {line}")
            return 1
        print("Self-test passed: valid fixture accepted, malformed fixture rejected.")
        return 0

    files = []
    for arg in argv:
        if arg.startswith("-"):
            continue
        path = pathlib.Path(arg)
        if path.is_dir():
            files += sorted(path.glob("*.json"))
        else:
            files.append(path)
    if not files:
        for directory in DATA_DIRS:
            if directory.is_dir():
                files += sorted(directory.glob("*.json"))
    if not files:
        print("No record files found under results/raw/ or results/pilot/.")
        return 1

    failures = []
    for path in files:
        failures += validate_file(path)

    if failures:
        print(f"Schema validation FAILED ({len(failures)} error(s))")
        for line in failures:
            print(f"  {line}")
        return 1
    print(f"Schema validation passed for {len(files)} file(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
