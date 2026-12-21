# Data Dictionary

This document defines the schema and field meanings for the per-agent records
produced by `scripts/ingest.py`. `validate_schema.py` enforces the required
fields below; run `uv run python validate_schema.py` before every PR that
touches `results/`. Records validate identically wherever they live:
`results/raw/` (full ingest) and `results/pilot/` (pilot slice).

Runtime pin: Python 3.11+ and scikit-learn 1.7.2 (pinned in `pyproject.toml`).

## Layout

- `results/raw/radar_records.json` - per-agent records derived from the pinned Cloudflare Radar AI bot aggregates
- `results/raw/mintlify_records.json` - per-agent records derived from the pinned Mintlify agent-traffic corpus
- `results/pilot/` - the same schema, small real slice of both corpora, committed for CI
- `seal/pins.json` - corpus pins and SHA-256 digests (see below)
- `seal/seal.json` - sealed analysis configuration, including the co-primary allowlist

## Record file envelope

Each record file is a JSON object with `allow_nan=False` serialization:

| Field | Type | Meaning |
| --- | --- | --- |
| `schema_version` | string | Semver of this schema, currently `1.0.0` |
| `corpus` | string | `radar` or `mintlify` |
| `source` | object | Provenance: URL (or repo and commit for Mintlify), retrieval date, sha256 of the pinned artifact |
| `records` | array | One object per agent, fields below |

## Per-agent record

| Field | Type | Meaning |
| --- | --- | --- |
| `record_id` | string | Stable identifier, `<corpus>:<agent-slug>` |
| `user_agent_token_bag` | object | Map of user-agent token (lowercased, version numbers masked to `<V>`) to occurrence count in the agent's documented user-agent strings |
| `header_bits` | object | Presence bits, each `true`/`false`: `accept`, `accept_language`, `accept_encoding`, `connection`, `vendor_identifying` |
| `corpus_source_label` | string | Which corpus and which artifact slice the record came from |
| `operator_label` | string | Known-operator attribution label; `unknown` when the corpus does not attribute an operator |
| `cadence` | object or null | Sensitivity variant only: `records_per_day_p50`, `records_per_day_p90`, `records_per_day_p99` quantiles; `null` when the corpus exposes no cadence signal |

### header_bits semantics

| Bit | `true` when |
| --- | --- |
| `accept` | The corpus documents a distinctive `Accept` header for this agent |
| `accept_language` | The corpus documents `Accept-Language` as sent by this agent |
| `accept_encoding` | The corpus documents `Accept-Encoding` as sent by this agent |
| `connection` | The corpus documents `Connection` as sent by this agent |
| `vendor_identifying` | The corpus documents vendor-identifying headers (for example `Signature-Agent`, `Signature`, `Signature-Input`, or a vendor product header) for this agent |

The Cloudflare Radar aggregates do not expose per-agent header presence, so
Radar records carry `false` bits and are distinguished by
`corpus_source_label`; the pinned primary space is therefore driven by Radar
user-agent token bags.

Mintlify bits are a substring heuristic: `scripts/ingest.py` sets a bit when a header name or vendor marker string appears anywhere in the lowercased, serialized `data/agents.json` entry (including notes and docs). `data/headers.json` is a generic header glossary with no per-agent header data; ingest never fetches, pins, or uses it. `accept_language`, `accept_encoding`, and `connection` are false for every Mintlify record, so the bits are not observed header presence ([DEVIATIONS.md](DEVIATIONS.md) D3).

### user_agent_token_bag derivation

Lowercase the documented user-agent strings, split into alphanumeric tokens,
and mask digit runs and dotted version numbers to `<V>`. Counts are occurrence
counts across all documented strings for the agent; the feature transform
(L2 normalization, block weighting) is defined in [METHODOLOGY.md](METHODOLOGY.md)
and applied at analysis time, never stored.

### cadence (sensitivity variant only)

Radar weekly timeseries groups per user agent are converted to records-per-day
values per week; the p50/p90/p99 quantiles across weeks form the cadence
object. Cadence features enter the pinned secondary space only, never the
primary. Mintlify exposes no cadence, so its records carry `cadence: null`.

## seal/pins.json

Written by `scripts/ingest.py`; the `seal/` directory is the single location
for checksum pins and the sealed analysis configuration.

| Field | Type | Meaning |
| --- | --- | --- |
| `radar` | object | Endpoint URL, query parameters, retrieval date, `sha256` of the stored response |
| `mintlify` | object | Repository, pinned commit sha, `sha256` of `data/agents.json` at that commit, retrieval date |

`pins.json` has no allowlist field: the co-primary allowlist lives in `seal/seal.json` (`allowlist_top5_user_agents`, with `allowlist_source`); it contradicts its declared rule ([DEVIATIONS.md](DEVIATIONS.md) D1). `pins.json` also does not pin `seal/artifacts/radar_timeseries.json`, the co-primary input; its sha256 is recorded in DEVIATIONS.md D7 and checked through [integrity/v1.sha256](integrity/v1.sha256).
