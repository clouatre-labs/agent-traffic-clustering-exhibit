"""
v4 seal: sha256-pin every input of the sealed run and the frozen protocol parameters.

Usage:
    uv run python -m scripts.v4.seal --verify   (default; exits 1 naming each mismatch)
    uv run python -m scripts.v4.seal --build    (once, after every pinned file is final)

seal/v4/seal.json cannot hash itself; after merge it is immutable.
"""

import argparse
import datetime
import hashlib
import io
import json
import sys

from scripts.v3.seal import PLATFORM as V3_PLATFORM
from scripts.v4.fetch import (
    AI_ROBOTS_BLOBS,
    AI_ROBOTS_COMMIT,
    CATALOG_FILE,
    DETAIL_FILE,
    PINS_PATH,
    REFER_RATIO_FILE,
    REPO_ROOT,
    SERIES_FILES,
    RADAR_PARAMS,
)

SEAL_PATH = REPO_ROOT / "seal" / "v4" / "seal.json"
# Frozen by PROTOCOL_v4.md Section 8 before the fetch; not pilot-derived.
FROZEN_PARAMS = {
    "aggInterval": RADAR_PARAMS["aggInterval"],
    "ai_robots_commit": AI_ROBOTS_COMMIT,
    "ai_robots_robots_blob": AI_ROBOTS_BLOBS["robots.json"],
    "alpha": 0.05,
    "catalog_limit": 5000,
    "dateEnd": RADAR_PARAMS["dateEnd"],
    "dateStart": RADAR_PARAMS["dateStart"],
    "detail_sample_size": 5,
    "drift_threshold_pp": 5.0,
    "expected_weeks": 51,
    "first_week": RADAR_PARAMS["dateStart"],
    "in_sample_weeks": [1, 13],
    "kmeans": {"n_init": 10, "random_state": 0},
    "min_class_size": 3,
    "multiplicity": {"family_size": 2, "method": "holm"},
    "n_classes": 7,
    "n_perm": 10000,
    "out_of_sample_weeks": [14, 51],
    "primary_k": 7,
    "quarter_boundaries_after_week": [13, 26, 39],
    "seed": 0,
    "silhouette_k_range": [2, 12],
}
V2_BASELINE_FILES = (
    "results/v2/sealed/endpoints.json",
    "results/v2/sealed/findings.md",
    "figures/v2/fig1-primary-ari-null.png",
    "figures/v2/fig2-radar-allowlist-coverage.png",
    "figures/v2/fig3-pca-ward-clusters.png",
)
V3_BASELINE_FILES = (
    "results/v3/sealed/endpoints.json",
    "results/v3/sealed/findings.md",
    "figures/v3/fig1-radar-coverage-backtest.png",
)
PINNED_FILES = (
    ".github/workflows/sealed-run-v4.yml",
    "PROTOCOL_v4.md",
    "data/v2/pins.json",
    "data/v2/radar_user_agent_weekly.json",
    "data/v3/pins.json",
    "data/v3/radar_user_agent_weekly.json",
    "pyproject.toml",
    "uv.lock",
    *(
        f"data/v4/{name}"
        for name in (
            CATALOG_FILE,
            DETAIL_FILE,
            REFER_RATIO_FILE,
            "ai_robots_robots.json",
            "ai_robots_table.md",
            *SERIES_FILES.values(),
            PINS_PATH.name,
        )
    ),
    *V2_BASELINE_FILES,
    *V3_BASELINE_FILES,
)
PLATFORM = V3_PLATFORM


def pinned_paths(root=REPO_ROOT):
    scripts = sorted(
        p.relative_to(root).as_posix()
        for pattern in ("scripts/v2/*.py", "scripts/v3/*.py", "scripts/v4/*.py")
        for p in root.glob(pattern)
    )
    return sorted({*PINNED_FILES, *scripts})


def file_hashes(root, paths):
    return {rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in paths}


def build(root=REPO_ROOT):
    return {
        "files": file_hashes(root, pinned_paths(root)),
        "params": dict(FROZEN_PARAMS),
        "platform": dict(PLATFORM),
        "protocol": "PROTOCOL_v4.md",
        "sealed_at": datetime.date.today().isoformat(),
    }


def load(path=SEAL_PATH):
    return json.loads(path.read_text(encoding="ascii"))


def verify(doc=None, root=REPO_ROOT):
    """Sorted list of mismatching paths (empty when the seal holds)."""
    doc = load() if doc is None else doc
    sealed = doc["files"]
    mismatches = set(pinned_paths(root)) - set(sealed)
    for rel, digest in sealed.items():
        path = root / rel
        if not path.is_file() or file_hashes(root, [rel])[rel] != digest:
            mismatches.add(rel)
    if doc.get("params") != FROZEN_PARAMS:
        mismatches.add("params")
    if doc.get("platform") != PLATFORM:
        mismatches.add("platform")
    return sorted(mismatches)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if args.build:
        SEAL_PATH.parent.mkdir(parents=True, exist_ok=True)
        buffer = io.StringIO()
        json.dump(build(), buffer, allow_nan=False, sort_keys=True, indent=2)
        SEAL_PATH.write_text(buffer.getvalue() + "\n", encoding="ascii")
        print(f"wrote {SEAL_PATH.relative_to(REPO_ROOT)}")
        return 0
    mismatches = verify()
    for rel in mismatches:
        print(f"error: seal mismatch: {rel}", file=sys.stderr)
    if mismatches:
        return 1
    print("ok: seal/v4/seal.json matches every pinned file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
