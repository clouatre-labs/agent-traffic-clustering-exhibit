"""
v2 label-free plumbing pilot with fail-closed gates.

Usage:
    uv run python -m scripts.v2.pilot --plumbing-only           (writes pilot.json)
    uv run python -m scripts.v2.pilot --plumbing-only --check   (diffs, writes nothing)

Records geometry-derived parameters (DBSCAN eps per arm) and the Radar
out-of-sample allowlist (weeks 1-13 only). Computes no ARI, no permutation
statistic, no label-cluster crosstab, and no Radar coverage on weeks 14-51.
"""

import argparse
import collections
import difflib
import io
import json
import math
import os
import pathlib
import sys
import tempfile

import numpy as np

from scripts.v2 import features
from scripts.v2.ingest import REPO_ROOT, IngestError, verify

PILOT_PATH = REPO_ROOT / "results" / "v2" / "pilot" / "pilot.json"
EXPECTED_RECORDS = 36
EXPECTED_CLASSES = 7
PRIMARY_K = 7
K_RANGE = range(2, 13)
SILHOUETTE_MIN_RANGE = 1e-3
EPS_QUANTILE = 0.10
DBSCAN_MIN_SAMPLES = 3
ALLOWLIST_WEEKS = 13
ALLOWLIST_SIZE = 5
DISTANCE_QUANTILES = (0.0, 0.10, 0.25, 0.50, 0.75, 0.90, 1.0)
DIGITS = 10


def rnd(value):
    return round(float(value), DIGITS)


def silhouette_curve(matrix):
    """Silhouette of Ward fits over k = 2..12 (no labels)."""
    from sklearn.cluster import AgglomerativeClustering
    from sklearn.metrics import silhouette_score

    curve = {}
    for k in K_RANGE:
        fit = AgglomerativeClustering(n_clusters=k, linkage="ward").fit(matrix)
        curve[k] = rnd(silhouette_score(matrix, fit.labels_))
    return curve


def fit_cluster_counts(matrix, eps):
    """Number of non-empty clusters per family at k = 7 (DBSCAN: non-noise)."""
    from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans

    fits = {
        "kmeans": KMeans(n_clusters=PRIMARY_K, random_state=0, n_init=10).fit(matrix),
        "ward": AgglomerativeClustering(n_clusters=PRIMARY_K, linkage="ward").fit(
            matrix
        ),
        "dbscan": DBSCAN(eps=eps, min_samples=DBSCAN_MIN_SAMPLES).fit(matrix),
    }
    return {name: len(set(fit.labels_) - {-1}) for name, fit in fits.items()}


def arm_metrics(records, arm, stoplist):
    from scipy.spatial.distance import pdist

    bags = [features.build_bag(agent, arm, stoplist) for agent in records]
    vocabulary, matrix = features.vectorize(bags)
    distances = pdist(matrix)
    eps = rnd(np.quantile(distances[distances > 0], EPS_QUANTILE))
    return {
        "bags": bags,
        "distances": distances,
        "eps": eps,
        "fit_clusters": fit_cluster_counts(matrix, eps),
        "silhouette": silhouette_curve(matrix),
        "vocabulary": vocabulary,
    }


def radar_allowlist(radar):
    """Top-5 user agents by mean weekly share over weeks 1-13 (ties by name)."""
    means = {
        name: float(np.mean(values[:ALLOWLIST_WEEKS]))
        for name, values in radar["series"].items()
    }
    ranked = sorted(means.items(), key=lambda item: (-item[1], item[0]))
    return [
        {"mean_share_weeks_1_13": rnd(share), "user_agent": name}
        for name, share in ranked[:ALLOWLIST_SIZE]
    ]


def gates(counts, arms, radar):
    """Gate name -> passed. Label-free except the class counts."""
    results = {
        "n_records": counts["n_records"] == EXPECTED_RECORDS,
        "n_classes": counts["n_classes"] == EXPECTED_CLASSES,
        "min_class_size": counts["min_class_size"] >= features.MIN_CLASS_SIZE,
        "n_labels_lt_n_records": counts["n_classes"] < counts["n_records"],
        "radar_weeks": radar["n_weeks"] == 51,
        "radar_allowlist": len(radar["allowlist"]) == ALLOWLIST_SIZE
        and all(math.isfinite(e["mean_share_weeks_1_13"]) for e in radar["allowlist"]),
    }
    for arm, m in arms.items():
        distances = np.asarray(m["distances"])
        curve = list(m["silhouette"].values())
        results[f"{arm}.distances_not_all_equal"] = bool(np.ptp(distances) > 0)
        results[f"{arm}.max_distance_le_sqrt2"] = bool(
            distances.max() <= math.sqrt(2) + 1e-9
        )
        results[f"{arm}.silhouette_range"] = (
            max(curve) - min(curve) > SILHOUETTE_MIN_RANGE
        )
        results[f"{arm}.fits_non_empty"] = (
            m["fit_clusters"]["kmeans"] == PRIMARY_K
            and m["fit_clusters"]["ward"] == PRIMARY_K
            and m["fit_clusters"]["dbscan"] >= 1
        )
    return results


def enforce(results):
    """Fail closed: exit 1 if any gate failed."""
    failed = sorted(name for name, passed in results.items() if not passed)
    if failed:
        print(f"error: pilot gates failed: {', '.join(failed)}", file=sys.stderr)
        raise SystemExit(1)


def build_pilot():
    radar_weeks = verify()
    records, labels = features.select_records(features.load_agents())
    sizes = collections.Counter(labels)
    counts = {
        "class_sizes": dict(sorted(sizes.items())),
        "min_class_size": min(sizes.values()),
        "n_classes": len(sizes),
        "n_records": len(records),
    }
    stoplist = features.build_stoplist(records)
    arms = {arm: arm_metrics(records, arm, stoplist) for arm in features.ARMS}
    radar = {
        "allowlist": radar_allowlist(radar_weeks),
        "n_weeks": len(radar_weeks["weeks"]),
    }
    results = gates(counts, arms, radar)
    pilot = {
        "counts": counts,
        "gates": results,
        "radar": {
            "allowlist_rule": "top-5 user agents by mean weekly share, weeks 1-13",
            "allowlist_weeks": [radar_weeks["weeks"][0], radar_weeks["weeks"][12]],
            "allowlist": radar["allowlist"],
            "n_series": len(radar_weeks["series"]),
            "n_weeks": radar["n_weeks"],
        },
        "stoplist": stoplist,
        "arms": {},
    }
    for arm, m in arms.items():
        curve = m["silhouette"]
        pilot["arms"][arm] = {
            "dbscan": {
                "eps": m["eps"],
                "eps_rule": "q0.10 nonzero pairwise distances",
                "min_samples": DBSCAN_MIN_SAMPLES,
            },
            "distance_quantiles": {
                f"q{q:.2f}": rnd(np.quantile(m["distances"], q))
                for q in DISTANCE_QUANTILES
            },
            "distinct_vectors": len(
                {json.dumps(bag, sort_keys=True) for bag in m["bags"]}
            ),
            "empty_bags": sum(bag == {features.EMPTY: 1} for bag in m["bags"]),
            "fit_cluster_counts_k7": m["fit_clusters"],
            "silhouette_curve_ward": {str(k): v for k, v in curve.items()},
            "silhouette_k_star": max(curve, key=lambda k: (curve[k], -k)),
            "vocabulary_size": len(m["vocabulary"]),
        }
    return pilot, results


def render(pilot):
    buffer = io.StringIO()
    json.dump(pilot, buffer, allow_nan=False, sort_keys=True, indent=2)
    return buffer.getvalue() + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--plumbing-only", action="store_true", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        pilot, results = build_pilot()
    except IngestError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    text = render(pilot)
    if args.check:
        out_dir = pathlib.Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp())
        (out_dir / "pilot.json").write_text(text, encoding="ascii")
        committed = PILOT_PATH.read_text(encoding="ascii")
        if text != committed:
            sys.stdout.writelines(
                difflib.unified_diff(
                    committed.splitlines(True),
                    text.splitlines(True),
                    "committed",
                    "regenerated",
                )
            )
            print(
                "error: regenerated pilot.json differs from committed", file=sys.stderr
            )
            return 1
    else:
        PILOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        PILOT_PATH.write_text(text, encoding="ascii")
    enforce(results)
    print("ok: all pilot gates passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
