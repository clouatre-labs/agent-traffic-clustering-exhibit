"""v3 fetch tests on fixtures only; no network access."""

import json

import pytest

from scripts.v3 import fetch


@pytest.fixture
def stored(monkeypatch, tmp_path):
    """A minimal stored retrieval matching the frozen spec."""
    document = {
        "request": {
            "api": fetch.API_BASE,
            "endpoint": fetch.RADAR_ENDPOINT,
            "params": fetch.RADAR_PARAMS,
            "fetched_at": "2026-12-21T01:30:15Z",
            "fetch_commit": "0" * 40,
        },
        "response": {"success": True, "result": {"meta": {}, "serie_0": {}}, "errors": []},
    }
    monkeypatch.setattr(fetch, "RADAR_PATH", tmp_path / "radar.json")
    monkeypatch.setattr(fetch, "PINS_PATH", tmp_path / "pins.json")
    fetch.RADAR_PATH.write_text(json.dumps(document), encoding="ascii")
    return document


def test_verify_rejects_missing_files(monkeypatch, tmp_path):
    monkeypatch.setattr(fetch, "RADAR_PATH", tmp_path / "absent.json")
    monkeypatch.setattr(fetch, "PINS_PATH", tmp_path / "absent-pins.json")
    with pytest.raises(fetch.FetchError, match="missing"):
        fetch.verify()


def test_verify_rejects_spec_drift(stored):
    stored["request"]["params"] = dict(fetch.RADAR_PARAMS, aggInterval="1d")
    fetch.RADAR_PATH.write_text(json.dumps(stored), encoding="ascii")
    fetch.PINS_PATH.write_text(json.dumps({"radar": _pins(stored)}), encoding="ascii")
    with pytest.raises(fetch.FetchError, match="frozen spec"):
        fetch.verify()


def test_verify_rejects_sha256_mismatch(stored):
    fetch.PINS_PATH.write_text(
        json.dumps({"radar": dict(_pins(stored), sha256="0" * 64)}), encoding="ascii"
    )
    with pytest.raises(fetch.FetchError, match="sha256"):
        fetch.verify()


def _pins(document):
    import hashlib

    return {
        "sha256": hashlib.sha256(fetch.RADAR_PATH.read_bytes()).hexdigest(),
        "meta": {},
        "params": fetch.RADAR_PARAMS,
        "series_count": 0,
    }
