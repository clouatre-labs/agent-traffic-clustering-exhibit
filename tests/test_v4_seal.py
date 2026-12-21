"""v4 seal tests on synthetic fixtures only; no real pins are touched."""

import copy

import pytest

from scripts.v4 import seal


@pytest.fixture
def pinned_root(tmp_path):
    """A root holding one small pinned file plus the seal's own expectations."""
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "v4").mkdir()
    (tmp_path / "data" / "v4" / "pins.json").write_text("{}", encoding="ascii")
    return tmp_path


@pytest.fixture
def single_pin(monkeypatch):
    """Pin only the synthetic file; the real PINNED_FILES need the whole tree."""
    monkeypatch.setattr(seal, "PINNED_FILES", ("data/v4/pins.json",))


@pytest.fixture
def seal_doc(pinned_root, single_pin):
    """A seal document whose single pin matches the file on disk."""
    import hashlib

    path = pinned_root / "data" / "v4" / "pins.json"
    return {
        "files": {"data/v4/pins.json": hashlib.sha256(path.read_bytes()).hexdigest()},
        "params": copy.deepcopy(seal.FROZEN_PARAMS),
        "platform": copy.deepcopy(seal.PLATFORM),
    }


def test_verify_passes_on_intact_pins(seal_doc, pinned_root):
    # Act
    mismatches = seal.verify(seal_doc, root=pinned_root)

    # Assert
    assert mismatches == []


def test_verify_fails_on_any_single_bit_change(seal_doc, pinned_root):
    # Arrange: flip one byte of the pinned file after sealing.
    path = pinned_root / "data" / "v4" / "pins.json"
    path.write_text("{ ", encoding="ascii")

    # Act
    mismatches = seal.verify(seal_doc, root=pinned_root)

    # Assert
    assert mismatches == ["data/v4/pins.json"]


def test_verify_fails_on_params_or_platform_drift(seal_doc, pinned_root):
    # Arrange
    tampered_params = copy.deepcopy(seal_doc)
    tampered_params["params"]["drift_threshold_pp"] = 4.0
    tampered_platform = copy.deepcopy(seal_doc)
    tampered_platform["platform"]["machine"] = "x86_64"

    # Act / Assert
    assert seal.verify(tampered_params, root=pinned_root) == ["params"]
    assert seal.verify(tampered_platform, root=pinned_root) == ["platform"]


def test_frozen_params_match_the_protocol():
    # Act / Assert: the frozen block mirrors PROTOCOL_v4.md Section 8.
    assert seal.FROZEN_PARAMS["seed"] == 0
    assert seal.FROZEN_PARAMS["n_perm"] == 10000
    assert seal.FROZEN_PARAMS["primary_k"] == 7
    assert seal.FROZEN_PARAMS["drift_threshold_pp"] == 5.0
    assert seal.FROZEN_PARAMS["multiplicity"] == {"family_size": 2, "method": "holm"}
    assert seal.FROZEN_PARAMS["dateEnd"] == "2026-12-07T00:00:00Z"
