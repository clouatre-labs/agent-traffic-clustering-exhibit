"""
v3 seal: sha256-pin every input of the sealed run and the frozen protocol parameters.

Usage:
    uv run python -m scripts.v3.seal --verify   (default; exits 1 naming each mismatch)
    uv run python -m scripts.v3.seal --write    (once, after every pinned file is final)

seal/v3/seal.json cannot hash itself; after merge it is immutable.
"""

import argparse
import datetime
import hashlib
import io
import json
import sys

from scripts.v3.fetch import REPO_ROOT
from scripts.v2.seal import PLATFORM as V2_PLATFORM

SEAL_PATH = REPO_ROOT / "seal" / "v3" / "seal.json"
PINNED_FILES = (
    ".github/workflows/sealed-run-v3.yml",
    "PROTOCOL_v3.md",
    "data/v2/pins.json",
    "data/v2/radar_user_agent_weekly.json",
    "data/v3/pins.json",
    "data/v3/radar_user_agent_weekly.json",
    "figures/v2/fig1-primary-ari-null.png",
    "figures/v2/fig2-radar-allowlist-coverage.png",
    "figures/v2/fig3-pca-ward-clusters.png",
    "pyproject.toml",
    "results/v2/sealed/endpoints.json",
    "results/v2/sealed/findings.md",
    "seal/v2/seal.json",
    "uv.lock",
)
PLATFORM = V2_PLATFORM
# Frozen by PROTOCOL_v3.md Section 7 before the fetch; not pilot-derived.
FROZEN_PARAMS = {
    "allowlist": ["Bingbot", "ClaudeBot", "GPTBot", "Googlebot", "Meta-ExternalAgent"],
    "drift_threshold_pp": 5.0,
    "exploratory_agents": ["ClaudeBot", "Claude-SearchBot"],
    "in_sample_weeks": [1, 13],
    "max_change_points": 3,
    "min_segment": 4,
    "out_of_sample_weeks": [14, 51],
    "policy_events": [
        {"date": "2026-07-01", "label": "Content Independence Day categories"},
        {"date": "2026-09-15", "label": "Mixed-use crawler defaults effective"},
    ],
    "quarter_boundaries_after_week": [13, 26, 39],
    "seed": 0,
}


def pinned_paths(root=REPO_ROOT):
    scripts = sorted(
        p.relative_to(root).as_posix()
        for pattern in ("scripts/v2/*.py", "scripts/v3/*.py")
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
        "protocol": "PROTOCOL_v3.md",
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
    print("ok: seal/v3/seal.json matches every pinned file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
