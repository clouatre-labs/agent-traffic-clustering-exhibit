"""
v2 seal: sha256-pin every input of the sealed run and the pilot-derived parameters.

Usage:
    uv run python -m scripts.v2.seal --verify   (default; exits 1 naming each mismatch)
    uv run python -m scripts.v2.seal --write    (once, after every pinned file is final)

seal/v2/seal.json cannot hash itself; after merge it is immutable.
"""

import argparse
import datetime
import hashlib
import io
import json
import sys

from scripts.v2.ingest import REPO_ROOT

SEAL_PATH = REPO_ROOT / "seal" / "v2" / "seal.json"
PINNED_FILES = (
    "METHODOLOGY-v2.md",
    "data/v2/pins.json",
    "data/v2/radar_user_agent_weekly.json",
    "seal/artifacts/mintlify_agents.json",
    "results/v2/pilot/pilot.json",
    "pyproject.toml",
    "uv.lock",
    ".github/workflows/sealed-run-v2.yml",
)
PLATFORM = {
    "machine": "aarch64",
    "packages": {
        "matplotlib": "3.10.8",
        "numpy": "2.5.5",
        "scikit-learn": "1.7.2",
        "scipy": "1.18.1",
    },
    "python": "3.13",
    "runner": "ubuntu-26.04-arm",
    "sys_platform": "linux",
}


def pinned_paths(root=REPO_ROOT):
    scripts = sorted(
        p.relative_to(root).as_posix() for p in root.glob("scripts/v2/*.py")
    )
    return sorted({*PINNED_FILES, *scripts})


def file_hashes(root, paths):
    return {rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in paths}


def pinned_params(root=REPO_ROOT):
    """Pilot-recorded parameters plus the protocol constants of METHODOLOGY-v2.md."""
    pilot = json.loads((root / "results/v2/pilot/pilot.json").read_text("ascii"))
    return {
        "alpha": 0.05,
        "dbscan": {
            arm: {"eps": m["dbscan"]["eps"], "min_samples": m["dbscan"]["min_samples"]}
            for arm, m in sorted(pilot["arms"].items())
        },
        "kmeans": {"n_init": 10, "random_state": 0},
        "multiplicity": {"family_size": 2, "method": "holm"},
        "n_classes": pilot["counts"]["n_classes"],
        "n_perm": 10000,
        "n_records": pilot["counts"]["n_records"],
        "primary_k": 7,
        "radar": {
            "allowlist": [e["user_agent"] for e in pilot["radar"]["allowlist"]],
            "in_sample_weeks": [1, 13],
            "max_change_points": 3,
            "min_segment": 4,
            "out_of_sample_weeks": [14, 51],
        },
        "seed": 0,
        "silhouette_k_range": [2, 12],
    }


def build(root=REPO_ROOT):
    return {
        "files": file_hashes(root, pinned_paths(root)),
        "params": pinned_params(root),
        "platform": PLATFORM,
        "protocol": "METHODOLOGY-v2.md",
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
    if "params" in doc and doc["params"] != pinned_params(root):
        mismatches.add("params")
    if "platform" in doc and doc["platform"] != PLATFORM:
        mismatches.add("platform")
    return sorted(mismatches)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if args.write:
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
    print("ok: seal/v2/seal.json matches every pinned file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
