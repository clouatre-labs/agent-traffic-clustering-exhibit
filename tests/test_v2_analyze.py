"""v2 analysis tests on synthetic fixtures only; no real Mintlify labels are clustered."""

import numpy as np
import pytest
from sklearn.metrics import adjusted_rand_score

from scripts.v2 import analyze, seal


def test_permutation_null_is_seeded_and_p_counts_ties():
    # Arrange
    labels = np.array(list("aabbbccdd"))
    null_values = np.array([0.1, 0.5, 0.5, 0.9, -0.2])

    # Act
    first = analyze.permutation_null(labels, n=50, seed=0)
    second = analyze.permutation_null(labels, n=50, seed=0)
    p = analyze.permutation_p(0.5, null_values)

    # Assert
    assert np.array_equal(first, second)
    assert all(sorted(row) == sorted(labels) for row in first)
    assert p == (1 + 3) / (1 + 5)


def test_holm_matches_hand_computed_two_test_example():
    # Arrange
    pvals = [0.04, 0.01]

    # Act
    adjusted, reject = analyze.holm(pvals, alpha=0.05)

    # Assert
    assert adjusted == pytest.approx([0.04, 0.02])
    assert reject == [True, True]
    assert analyze.holm([0.03, 0.04])[0] == pytest.approx([0.06, 0.06])


def test_ward_primary_recovers_planted_clusters():
    # Arrange
    data = analyze.synthetic_data()

    # Act
    ward = analyze.ward_primary(data["arms"]["names_included"], 7)

    # Assert
    assert adjusted_rand_score(data["labels"], ward) == 1.0


@pytest.mark.parametrize(
    ("step", "expected"),
    [(10.0, [19]), (0.0, [])],
    ids=["planted_step", "flat_noise"],
)
def test_binary_segmentation_detects_planted_step_only(step, expected):
    # Arrange
    rng = np.random.default_rng(1)
    series = np.where(np.arange(38) < 19, 0.0, step) + rng.normal(0, 0.3, 38)

    # Act
    result = analyze.binary_segmentation(series)

    # Assert
    assert result["change_points"] == expected


def test_binary_segmentation_respects_min_segment_and_max_change_points():
    # Arrange
    rng = np.random.default_rng(0)
    early = np.r_[[50.0, 50.0], np.zeros(36)] + rng.normal(0, 0.1, 38)
    stairs = np.repeat([0.0, 10.0, 20.0, 30.0, 40.0], [8, 8, 8, 7, 7])

    # Act
    early_cps = analyze.binary_segmentation(early)["change_points"]
    stair_cps = analyze.binary_segmentation(stairs + rng.normal(0, 0.1, 38))

    # Assert
    assert all(4 <= cp <= 34 for cp in early_cps)
    assert len(stair_cps["change_points"]) == 3


def test_dbscan_labels_turns_noise_into_distinct_singletons():
    # Arrange
    dense = np.array([[0.0, 0.0], [0.0, 0.01], [0.01, 0.0]])
    far = np.array([[5.0, 5.0], [-5.0, 5.0]])

    # Act
    labels = analyze.dbscan_labels(np.vstack([dense, far]), eps=0.1, min_samples=3)

    # Assert
    assert len(set(labels[:3])) == 1
    assert len(set(labels)) == 3
    assert -1 not in labels


@pytest.mark.parametrize(
    ("mismatches", "machine"),
    [(["uv.lock"], "aarch64"), ([], "x86_64")],
    ids=["seal_fails", "platform_mismatch"],
)
def test_sealed_run_refuses_without_seal_or_platform(
    monkeypatch, capsys, mismatches, machine
):
    # Arrange
    pinned = {"machine": "aarch64", "python": "3.13", "sys_platform": "linux"}
    monkeypatch.setattr(seal, "verify", lambda: mismatches)
    monkeypatch.setattr(seal, "load", lambda: {"platform": pinned})
    monkeypatch.setattr(
        analyze, "platform_info", lambda: {**pinned, "machine": machine}
    )
    monkeypatch.setattr(analyze, "sealed_data", pytest.fail)

    # Act
    code = analyze.main(["--sealed-run"])

    # Assert
    assert code == 1
    assert "error:" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("n_labels", "primary_k"),
    [(36, 7), (35, 7), (36, 6)],
    ids=["matches_seal", "record_count_mismatch", "primary_k_mismatch"],
)
def test_check_design_fails_closed_on_sealed_count_mismatch(n_labels, primary_k):
    # Arrange
    labels = analyze.synthetic_data()["labels"][:n_labels]
    params = {"n_classes": 7, "n_records": 36, "primary_k": primary_k}
    mismatch = (n_labels, primary_k) != (36, 7)

    # Act
    try:
        analyze.check_design(labels, params)
        raised = False
    except analyze.AnalysisError:
        raised = True

    # Assert
    assert raised is mismatch


@pytest.mark.parametrize("target", [*seal.PINNED_FILES, "scripts/v2/analyze.py"])
def test_seal_verify_names_path_with_one_byte_change(tmp_path, target):
    # Arrange
    for rel in [*seal.PINNED_FILES, "scripts/v2/analyze.py"]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"pinned " + rel.encode())
    doc = {"files": seal.file_hashes(tmp_path, seal.pinned_paths(tmp_path))}
    data = bytearray((tmp_path / target).read_bytes())
    data[0] ^= 1

    # Act
    (tmp_path / target).write_bytes(bytes(data))
    mismatches = seal.verify(doc, tmp_path)

    # Assert
    assert mismatches == [target]
