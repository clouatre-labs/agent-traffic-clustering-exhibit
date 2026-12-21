"""
v3 fetch: one fresh Radar retrieval on the frozen v2 window, verified offline.

Usage:
    uv run python -m scripts.v3.fetch --verify   (default; offline)
    uv run python -m scripts.v3.fetch --fetch    (one-time; needs CLOUDFLARE_API_TOKEN
                                                 and a clean worktree at the frozen commit)

--fetch writes data/v3/radar_user_agent_weekly.json (API response as returned,
plus a sibling request block) and data/v3/pins.json per PROTOCOL_v3.md
Section 2. CI never fetches; CI verifies offline.
"""

import argparse
import hashlib
import json
import os
import pathlib
import subprocess
import sys

from scripts.v2.ingest import EXPECTED_WEEKS, FIRST_WEEK, RADAR_PARAMS, REPO_ROOT, load_radar_weeks

DATA_DIR = REPO_ROOT / "data" / "v3"
RADAR_PATH = DATA_DIR / "radar_user_agent_weekly.json"
PINS_PATH = DATA_DIR / "pins.json"

API_BASE = "https://api.cloudflare.com/client/v4"
RADAR_ENDPOINT = f"{API_BASE}/radar/ai/bots/timeseries_groups/user_agent"


class FetchError(Exception):
    """The retrieval or the stored input does not match the frozen protocol."""


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch_commit():
    """Commit SHA of a clean worktree; the fetch refuses to run dirty."""
    if subprocess.run(["git", "-C", str(REPO_ROOT), "diff", "--quiet"]).returncode:
        raise FetchError("worktree is dirty; PROTOCOL_v3.md Section 2 forbids fetching")
    if subprocess.run(
        ["git", "-C", str(REPO_ROOT), "diff", "--cached", "--quiet"]
    ).returncode:
        raise FetchError("index is staged; PROTOCOL_v3.md Section 2 forbids fetching")
    if subprocess.run(["git", "-C", str(REPO_ROOT), "status", "--porcelain"]).stdout:
        raise FetchError("worktree has untracked or modified files; fetch refused")
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def fetch():
    import datetime
    import urllib.parse
    import urllib.request

    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token:
        sys.exit("error: CLOUDFLARE_API_TOKEN is not set; the Radar API requires it")
    commit = fetch_commit()
    url = f"{RADAR_ENDPOINT}?{urllib.parse.urlencode(RADAR_PARAMS)}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request) as response:
        body = json.loads(response.read().decode("utf-8"))
    if body.get("success") is not True:
        raise FetchError(f"Radar API did not succeed: {body.get('errors')}")
    document = {
        "request": {
            "api": API_BASE,
            "endpoint": RADAR_ENDPOINT,
            "params": RADAR_PARAMS,
            "fetched_at": datetime.datetime.now(datetime.UTC).isoformat(
                timespec="seconds"
            ).replace("+00:00", "Z"),
            "fetch_commit": commit,
        },
        "response": body,
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(document, sort_keys=True, indent=2) + "\n"
    RADAR_PATH.write_text(text, encoding="ascii")
    meta = body["result"]["meta"]
    weeks = load_radar_weeks(document)
    pins = {
        "radar": {
            "api": API_BASE,
            "endpoint": RADAR_ENDPOINT,
            "fetched_at": document["request"]["fetched_at"],
            "fetch_commit": commit,
            "meta": {
                "aggInterval": meta["aggInterval"],
                "dateRange": meta["dateRange"],
                "lastUpdated": meta["lastUpdated"],
                "normalization": meta["normalization"],
            },
            "params": RADAR_PARAMS,
            "path": RADAR_PATH.relative_to(REPO_ROOT).as_posix(),
            "series_count": len(load_series(document)),
            "sha256": sha256_file(RADAR_PATH),
            "weeks_kept": len(weeks["weeks"]),
        }
    }
    PINS_PATH.write_text(json.dumps(pins, sort_keys=True, indent=2) + "\n", encoding="ascii")
    print(f"wrote {RADAR_PATH.relative_to(REPO_ROOT)} and {PINS_PATH.relative_to(REPO_ROOT)}")


def load_series(document):
    """Raw serie_0 mapping (user agent -> per-bucket values), timestamps excluded."""
    return {
        name: values
        for name, values in document["response"]["result"]["serie_0"].items()
        if name != "timestamps"
    }


def verify():
    """Offline: pins match the stored bytes, request matches the frozen spec."""
    if not RADAR_PATH.is_file() or not PINS_PATH.is_file():
        raise FetchError("stored retrieval or pins.json is missing")
    pins = json.loads(PINS_PATH.read_text("ascii"))["radar"]
    if pins["sha256"] != sha256_file(RADAR_PATH):
        raise FetchError(f"sha256 mismatch for {RADAR_PATH.name}")
    document = json.loads(RADAR_PATH.read_text("ascii"))
    request = document["request"]
    for key, expected in (
        ("api", API_BASE),
        ("endpoint", RADAR_ENDPOINT),
        ("params", RADAR_PARAMS),
    ):
        if request[key] != expected:
            raise FetchError(f"request {key} differs from the frozen spec: {request[key]}")
    if not request.get("fetch_commit"):
        raise FetchError("request block lacks fetch_commit")
    meta = document["response"]["result"]["meta"]
    if pins["meta"] != {
        "aggInterval": meta["aggInterval"],
        "dateRange": meta["dateRange"],
        "lastUpdated": meta["lastUpdated"],
        "normalization": meta["normalization"],
    }:
        raise FetchError("pinned meta differs from the stored response meta")
    if pins["params"] != RADAR_PARAMS or len(load_radar_weeks(document)["weeks"]) != EXPECTED_WEEKS:
        raise FetchError(
            f"expected {EXPECTED_WEEKS} complete weeks from {FIRST_WEEK}"
        )
    if pins["series_count"] != len(load_series(document)):
        raise FetchError("pinned series_count differs from the stored response")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        try:
            fetch()
        except FetchError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        return 0
    try:
        verify()
    except FetchError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"ok: {PINS_PATH.relative_to(REPO_ROOT)} matches the stored v3 retrieval")
    return 0


if __name__ == "__main__":
    sys.exit(main())
