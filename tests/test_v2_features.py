import collections
import datetime

import numpy as np
import pytest

from scripts.v2 import features, ingest, pilot


@pytest.fixture(scope="module")
def selected():
    return features.select_records(features.load_agents())


def test_select_records_returns_36_records_across_7_operators(selected):
    # Arrange
    records, labels = selected

    # Act
    sizes = collections.Counter(labels)

    # Assert
    assert len(records) == 36
    assert len(sizes) == 7
    assert "Various" not in sizes
    assert min(sizes.values()) >= 3


def test_build_bag_name_and_url_only_yields_empty_sentinel():
    # Arrange
    agent = {
        "id": "foobot",
        "name": "FooBot",
        "operator": "Foo Labs",
        "examples": ["FooBot/1.0 (+https://foo.example/bot; bot@foo.example)"],
    }
    stoplist = features.build_stoplist([agent])

    # Act
    bag = features.build_bag(agent, "identity_stripped", stoplist)
    _, matrix = features.vectorize([bag, {"mozilla/<v>": 1}])

    # Assert
    assert bag == {features.EMPTY: 1}
    assert np.all(np.isfinite(matrix))
    assert np.allclose(np.linalg.norm(matrix, axis=1), 1.0)


def test_build_bag_identity_stripped_has_no_stoplist_or_url_token(selected):
    # Arrange
    records, _ = selected
    stoplist = features.build_stoplist(records)

    # Act
    bags = [
        features.build_bag(agent, "identity_stripped", stoplist) for agent in records
    ]
    tokens = {token for bag in bags for token in bag}

    # Assert
    assert not [t for t in tokens if any(term in t for term in stoplist)]
    assert not [t for t in tokens if "http" in t or "@" in t or ".com" in t]


def test_tokenize_regex_patterns_leave_no_artifacts_and_mask_versions():
    # Arrange
    patterns = [r"\bGPTBot/[\d.]+\b", r"^Claude-User \(claude-code/(?<version>[\d.]+)"]

    # Act
    tokens = [token for pattern in patterns for token in features.tokenize(pattern)]

    # Assert
    assert tokens == ["gptbot/<v>", "claude-user", "claude-code/<v>"]


def test_load_radar_weeks_drops_partial_final_bucket():
    # Arrange
    start = datetime.datetime(2025, 12, 22)
    stamps = [
        (start + datetime.timedelta(weeks=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for i in range(52)
    ]
    serie = {"timestamps": stamps, **{f"Bot{i}": ["1.0"] * 52 for i in range(54)}}
    doc = {
        "request": {"params": dict(ingest.RADAR_PARAMS)},
        "response": {
            "success": True,
            "result": {
                "meta": {"aggInterval": "ONE_WEEK", "normalization": "PERCENTAGE"},
                "serie_0": serie,
            },
        },
    }

    # Act
    radar = ingest.load_radar_weeks(doc)

    # Assert
    assert len(radar["weeks"]) == 51
    assert radar["weeks"][0] == "2025-12-22T00:00:00Z"
    assert "2026-12-14T00:00:00Z" not in radar["weeks"]
    assert all(len(values) == 51 for values in radar["series"].values())


@pytest.mark.parametrize(
    ("distances", "silhouette"),
    [
        ([1.0, 1.0, 1.0], {2: 0.1, 3: 0.3}),
        ([0.5, 1.0, 1.4], {2: 0.2, 3: 0.2005}),
    ],
    ids=["all_equal_distances", "flat_silhouette"],
)
def test_gates_fail_closed_on_degenerate_geometry(distances, silhouette):
    # Arrange
    counts = {"n_records": 36, "n_classes": 7, "min_class_size": 3}
    radar = {
        "n_weeks": 51,
        "allowlist": [{"mean_share_weeks_1_13": 1.0, "user_agent": "x"}] * 5,
    }
    arm = {
        "distances": distances,
        "silhouette": silhouette,
        "fit_clusters": {"kmeans": 7, "ward": 7, "dbscan": 1},
    }

    # Act
    results = pilot.gates(counts, {"names_included": arm}, radar)
    with pytest.raises(SystemExit) as excinfo:
        pilot.enforce(results)

    # Assert
    assert excinfo.value.code == 1
    assert sum(not passed for passed in results.values()) == 1
