"""
v2 ingest: freeze the Radar weekly user-agent series once, verify pins offline.

Usage:
    uv run python -m scripts.v2.ingest --verify   (default; offline)
    uv run python -m scripts.v2.ingest --fetch    (one-time; needs CLOUDFLARE_API_TOKEN)

--fetch writes data/v2/radar_user_agent_weekly.json (API response as returned,
plus a sibling request block) and data/v2/pins.json. CI never fetches.
"""

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import sys
import urllib.parse
import urllib.request

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data" / "v2"
RADAR_PATH = DATA_DIR / "radar_user_agent_weekly.json"
PINS_PATH = DATA_DIR / "pins.json"
MINTLIFY_PATH = REPO_ROOT / "seal" / "artifacts" / "mintlify_agents.json"

RADAR_ENDPOINT = (
    "https://api.cloudflare.com/client/v4/radar/ai/bots/timeseries_groups/user_agent"
)
RADAR_PARAMS = {
    "aggInterval": "1w",
    "dateEnd": "2026-12-14T00:00:00Z",
    "dateStart": "2025-12-22T00:00:00Z",
    "format": "json",
    "limitPerGroup": "100",
    "normalization": "PERCENTAGE",
}
EXPECTED_WEEKS = 51
FIRST_WEEK = "2025-12-22T00:00:00Z"
WEEK = datetime.timedelta(days=7)

MINTLIFY_PIN = {
    "commit": "ee1bc00a8c11086c5ddd853f871b8434f8531d0c",
    "file": "data/agents.json",
    "repo": "mintlify/agent-traffic",
    "sha256": "64bb2b241797d3645f210541fc5d46777af6759a383d9033e8cacf59fdf91800",
}


class IngestError(Exception):
    """A frozen input does not match its pin or its expected shape."""


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="ascii") as handle:
        json.dump(obj, handle, allow_nan=False, sort_keys=True, indent=2)
        handle.write("\n")


def parse_ts(value):
    return datetime.datetime.fromisoformat(value)


def load_radar_weeks(doc):
    """Return {"weeks": [...], "series": {ua: [float, ...]}} over complete weeks.

    Drops any bucket whose week ends after dateEnd (ts + 7d > dateEnd) and
    asserts exactly 51 weeks starting 2025-12-22 with no "other" series.
    """
    params = doc["request"]["params"]
    if params != RADAR_PARAMS:
        raise IngestError(f"request params differ from the pinned params: {params}")
    response = doc["response"]
    if response.get("success") is not True:
        raise IngestError("Radar response is not successful")
    meta = response["result"]["meta"]
    if (
        meta.get("aggInterval") != "ONE_WEEK"
        or meta.get("normalization") != "PERCENTAGE"
    ):
        raise IngestError(f"unexpected Radar meta: {meta}")
    serie = response["result"]["serie_0"]
    timestamps = serie["timestamps"]
    names = sorted(key for key in serie if key != "timestamps")
    if "other" in names:
        raise IngestError("Radar series contains an 'other' bucket")
    date_end = parse_ts(params["dateEnd"])
    keep = [i for i, ts in enumerate(timestamps) if parse_ts(ts) + WEEK <= date_end]
    weeks = [timestamps[i] for i in keep]
    if len(weeks) != EXPECTED_WEEKS or weeks[0] != FIRST_WEEK:
        raise IngestError(f"expected {EXPECTED_WEEKS} weeks from {FIRST_WEEK}")
    series = {}
    for name in names:
        values = serie[name]
        if len(values) != len(timestamps):
            raise IngestError(f"series {name!r} length differs from timestamps")
        series[name] = [float(values[i]) for i in keep]
    return {"weeks": weeks, "series": series}


def fetch():
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token:
        sys.exit("error: CLOUDFLARE_API_TOKEN is not set; the Radar API requires it")
    url = f"{RADAR_ENDPOINT}?{urllib.parse.urlencode(RADAR_PARAMS)}"
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "agent-traffic-clustering-exhibit/0.1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8"))
    fetched_at = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc = {
        "request": {
            "endpoint": RADAR_ENDPOINT,
            "fetched_at": fetched_at,
            "params": RADAR_PARAMS,
        },
        "response": payload,
    }
    write_json(RADAR_PATH, doc)
    radar = load_radar_weeks(doc)
    write_json(
        PINS_PATH,
        {
            "mintlify": {"path": "seal/artifacts/mintlify_agents.json", **MINTLIFY_PIN},
            "radar": {
                "endpoint": RADAR_ENDPOINT,
                "fetched_at": fetched_at,
                "params": RADAR_PARAMS,
                "path": "data/v2/radar_user_agent_weekly.json",
                "series_count": len(radar["series"]),
                "sha256": sha256_file(RADAR_PATH),
                "weeks_kept": len(radar["weeks"]),
            },
        },
    )
    print(
        f"fetched {len(radar['series'])} series, {len(radar['weeks'])} complete weeks"
    )


def verify():
    """Check both frozen inputs against data/v2/pins.json; return the Radar weeks."""
    pins = json.loads(PINS_PATH.read_text(encoding="ascii"))
    for key, path in (("radar", RADAR_PATH), ("mintlify", MINTLIFY_PATH)):
        digest = sha256_file(path)
        if digest != pins[key]["sha256"]:
            raise IngestError(f"{key}: sha256 {digest} does not match the pin")
    if pins["mintlify"]["sha256"] != MINTLIFY_PIN["sha256"]:
        raise IngestError("mintlify pin differs from the v1-pinned sha256")
    radar = load_radar_weeks(json.loads(RADAR_PATH.read_text(encoding="ascii")))
    if len(radar["series"]) != pins["radar"]["series_count"]:
        raise IngestError("Radar series count differs from the pinned count")
    return radar


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        fetch()
        return 0
    try:
        radar = verify()
    except IngestError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"ok: pins match; {len(radar['series'])} series, {len(radar['weeks'])} weeks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
