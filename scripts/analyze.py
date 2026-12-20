"""
Analysis pipeline for the pinned clustering protocol.

Modes:
- --plumbing-only: validates schema conformance, checks non-empty cluster
  counts, and generates the findings table. Computes and prints NO
  cluster/label agreement number (no ARI, no contingency of clusters versus
  labels). This is the only mode allowed before seal.json is committed.
- (default, after seal) reserved for the sealed run; refuses to run unless
  seal.json exists.

Usage:
    uv run python scripts/analyze.py --plumbing-only [--records DIR]...
"""

import argparse
import json
import math
import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SEAL_DIR = REPO_ROOT / "seal"
sys.path.insert(0, str(REPO_ROOT))
import validate_schema  # noqa: E402

HEADER_BITS = validate_schema.HEADER_BITS
K_RANGE = range(2, 13)
DBSCAN_QUANTILES = (0.10, 0.90)


def load_records(paths):
    envelopes = []
    for path in paths:
        with open(path, encoding="utf-8") as handle:
            envelopes.append(json.load(handle))
    return envelopes


def build_primary_space(records):
    """Pinned primary space with block weighting (max Euclidean distance 2)."""
    import numpy as np
    from sklearn.preprocessing import normalize

    tokens = sorted({t for r in records for t in r["user_agent_token_bag"]})
    b = len(HEADER_BITS)
    bit_block = []
    token_block = []
    for r in records:
        bag = r["user_agent_token_bag"]
        token_block.append([float(bag.get(t, 0)) for t in tokens])
        bit_block.append([1.0 if r["header_bits"][bit] else 0.0 for bit in HEADER_BITS])
    bits = np.asarray(bit_block, dtype=float) / math.sqrt(b)
    toks = normalize(np.asarray(token_block, dtype=float), norm="l2", axis=1)
    return np.hstack([bits, toks])


def rank_features(values):
    import numpy as np

    arr = np.asarray(values, dtype=float)
    order = arr.argsort().argsort().astype(float)
    n = len(arr) - 1 if len(arr) > 1 else 1
    return order / n


def build_secondary(records):
    import numpy as np

    fields = ["records_per_day_p50", "records_per_day_p90", "records_per_day_p99"]
    cols = []
    for field in fields:
        values = [r["cadence"][field] if r.get("cadence") else 0.0 for r in records]
        cols.append(rank_features(values))
    return np.column_stack(cols)


def cluster_counts(space):
    """Run the pinned algorithms and return non-empty cluster counts only."""
    import numpy as np
    from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans
    from sklearn.metrics import pairwise_distances

    counts = {}
    dists = pairwise_distances(space)
    offdiag = dists[~np.eye(dists.shape[0], dtype=bool)]
    lo, hi = np_quantiles(offdiag, DBSCAN_QUANTILES)
    eps = round(float(lo + (hi - lo) / 2.0), 6)
    db = DBSCAN(eps=eps, min_samples=2).fit(space)
    counts["dbscan"] = len({l for l in db.labels_ if l != -1})

    best_k, curve = choose_k(space)
    counts["kmeans"] = len({l for l in KMeans(n_clusters=best_k, n_init=10, random_state=0).fit(space).labels_})
    counts["ward"] = len({l for l in AgglomerativeClustering(n_clusters=best_k).fit(space).labels_})
    return counts, best_k, curve, eps


def np_quantiles(values, qs):
    import numpy as np

    return [float(np.quantile(values, q)) for q in qs]


def choose_k(space):
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    curve = {}
    for k in K_RANGE:
        if k >= len(space):
            break
        labels = KMeans(n_clusters=k, n_init=10, random_state=0).fit(space).labels_
        curve[k] = float(silhouette_score(space, labels))
    best_k = max(curve, key=curve.get)
    return best_k, curve


def findings_table(named_envelopes, cluster_counts_by_corpus, best_k_by_corpus):
    lines = [
        "| Corpus | Records | Known-operator labels | k | k-means clusters | DBSCAN clusters | Ward clusters |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, envelope in named_envelopes:
        records = envelope["records"]
        n_labels = len({r["operator_label"] for r in records})
        cc = cluster_counts_by_corpus[name]
        lines.append(
            f"| {name} | {len(records)} | {n_labels} | {best_k_by_corpus[name]} | "
            f"{cc['kmeans']} | {cc['dbscan']} | {cc['ward']} |"
        )
    return "\n".join(lines)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plumbing-only", action="store_true")
    parser.add_argument("--records", action="append", default=[], help="record file or directory")
    parser.add_argument("--findings-out", default=None)
    args = parser.parse_args(argv)

    if not args.plumbing_only:
        if not (SEAL_DIR / "seal.json").exists():
            sys.exit(
                "refusing to run: seal.json not committed; use --plumbing-only "
                "until the protocol is sealed"
            )
        sys.exit("sealed run is not implemented in this bootstrap; see METHODOLOGY.md")

    paths = []
    for item in args.records:
        p = pathlib.Path(item)
        if p.is_dir():
            paths += sorted(p.glob("*.json"))
        else:
            paths.append(p)
    if not paths:
        pilot = REPO_ROOT / "results" / "pilot"
        paths = sorted(pilot.glob("*.json")) if pilot.is_dir() else []
    if not paths:
        sys.exit("error: no record files found; run scripts/ingest.py --pilot first")

    schema_failures = []
    for path in paths:
        schema_failures += validate_schema.validate_file(path)
    if schema_failures:
        print("SCHEMA FAILED")
        for line in schema_failures:
            print(f"  {line}")
        return 1
    print(f"schema OK for {len(paths)} file(s)")

    envelopes = load_records(paths)
    counts_by_corpus = {}
    best_k_by_corpus = {}
    curves = {}
    for path, envelope in zip(paths, envelopes):
        name = envelope["corpus"]
        records = envelope["records"]
        space = build_primary_space(records)
        counts, best_k, curve, eps = cluster_counts(space)
        counts_by_corpus[name] = counts
        best_k_by_corpus[name] = best_k
        curves[name] = curve
        empty = [alg for alg, c in counts.items() if c == 0]
        status = "OK" if not empty else f"EMPTY for {empty}"
        print(f"clusters [{name}]: k={best_k} dbscan={counts['dbscan']} "
              f"kmeans={counts['kmeans']} ward={counts['ward']} -> {status}")
        if empty:
            return 1

    table = findings_table(
        [(envelope["corpus"], envelope) for envelope in envelopes],
        counts_by_corpus,
        best_k_by_corpus,
    )
    print(table)
    out = pathlib.Path(args.findings_out) if args.findings_out else REPO_ROOT / "results" / "pilot" / "findings-table.md"
    out.write_text(table + "\n", encoding="utf-8")
    print(f"findings table written to {out.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
