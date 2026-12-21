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

## v2

The v2 protocol is [METHODOLOGY-v2.md](METHODOLOGY-v2.md). Everything above
describes v1 and stays unchanged. Every v2 JSON file is written with
`allow_nan=False`, `sort_keys=True`, `indent=2`, and ASCII encoding.

### v2 file status

| File | Writer | Status |
| --- | --- | --- |
| `data/v2/radar_user_agent_weekly.json` | `python -m scripts.v2.ingest --fetch` | Sealed: frozen input, sha256-pinned by `data/v2/pins.json` and `seal/v2/seal.json` |
| `data/v2/pins.json` | `python -m scripts.v2.ingest --fetch` | Sealed: pinned by `seal/v2/seal.json`; `ingest --verify` checks both pins offline |
| `results/v2/pilot/pilot.json` | `python -m scripts.v2.pilot --plumbing-only` | Sealed: pinned by `seal/v2/seal.json`; CI regenerates it with `--check` and diffs against the committed file |
| `seal/v2/seal.json` | `python -m scripts.v2.seal --write` | The seal itself; `seal --verify` recomputes every hash and `params` |
| `results/v2/sealed/endpoints.json` | `python -m scripts.v2.analyze --sealed-run` | Generated output, not pinned; CI re-derives it on the pinned platform and diffs byte for byte |
| `results/v2/sealed/findings.md` | `python -m scripts.v2.analyze --sealed-run` | Generated Markdown rendering of `endpoints.json`, re-derived and diffed with it |

`<arm>` below is `names_included` (arm A) or `identity_stripped` (arm B).
Week numbers are 1-based: week 1 starts 2025-12-22; weeks 1-13 are in sample,
weeks 14-51 out of sample.

### data/v2/radar_user_agent_weekly.json

The Cloudflare Radar response stored as returned, next to the request that
produced it.

| Field | Type | Unit / range | Meaning |
| --- | --- | --- | --- |
| `request.endpoint` | string | URL | `https://api.cloudflare.com/client/v4/radar/ai/bots/timeseries_groups/user_agent` |
| `request.fetched_at` | string | ISO 8601 UTC, seconds | Fetch time |
| `request.params` | object | strings | Query parameters: `aggInterval=1w`, `dateStart=2025-12-22T00:00:00Z`, `dateEnd=2026-12-14T00:00:00Z`, `format=json`, `limitPerGroup=100`, `normalization=PERCENTAGE`; the loader rejects any other value |
| `response.success` | boolean | `true` | API success flag; the loader requires `true` |
| `response.errors` | array | empty | API errors |
| `response.result.meta.aggInterval` | string | `ONE_WEEK` | Bucket width; the loader requires `ONE_WEEK` |
| `response.result.meta.normalization` | string | `PERCENTAGE` | Value normalization; the loader requires `PERCENTAGE` |
| `response.result.meta.dateRange[]` | array of object | ISO 8601 UTC | `startTime`, `endTime` of the requested range (one entry) |
| `response.result.meta.lastUpdated` | string | ISO 8601 UTC | Radar data freshness at fetch time |
| `response.result.meta.units[]` | array of object | | `name`, `value` pairs; `value` is `requests` |
| `response.result.meta.confidenceInfo` | object | | `annotations` (array) and `level` (null) as returned |
| `response.result.serie_0.timestamps[]` | array of string | ISO 8601 UTC | Week bucket starts, Monday 00:00 UTC; 52 entries, 2025-12-22 to 2026-12-14 |
| `response.result.serie_0.<user agent>[]` | array of string | decimal string, percent, 0-100 | One series per user agent (54 series, no `other`), aligned with `timestamps` |

Values are the PERCENTAGE share of AI-bot requests per week (the series sum
to 100 per week), not request volumes; no v2 input carries absolute volumes.
`scripts.v2.ingest.load_radar_weeks` converts values to float and drops every
bucket whose week ends after `dateEnd` (start + 7 days > `dateEnd`), so the
partial final bucket (2026-12-14) is dropped and 51 complete weeks remain.

### data/v2/pins.json

| Field | Type | Unit / range | Meaning |
| --- | --- | --- | --- |
| `mintlify.repo` | string | | `mintlify/agent-traffic` |
| `mintlify.commit` | string | 40-hex git sha | Pinned commit |
| `mintlify.file` | string | path | File in the upstream repository (`data/agents.json`) |
| `mintlify.path` | string | path | Local copy (`seal/artifacts/mintlify_agents.json`, the v1 pin reused) |
| `mintlify.sha256` | string | 64-hex | sha256 of the local copy |
| `radar.endpoint` | string | URL | Same as `request.endpoint` |
| `radar.fetched_at` | string | ISO 8601 UTC | Same as `request.fetched_at` |
| `radar.params` | object | strings | Same as `request.params` |
| `radar.path` | string | path | `data/v2/radar_user_agent_weekly.json` |
| `radar.sha256` | string | 64-hex | sha256 of the stored Radar file |
| `radar.series_count` | integer | 54 | User-agent series in the response |
| `radar.weeks_kept` | integer | 51 | Complete weeks after the partial-bucket drop |

### results/v2/pilot/pilot.json

Label-free pilot. Floats are rounded to 10 decimals (`pilot.DIGITS`); counts
are integers.

| Field | Type | Unit / range | Meaning |
| --- | --- | --- | --- |
| `counts.n_records` | integer | 36 | Selected Mintlify agents |
| `counts.n_classes` | integer | 7 | Operator classes |
| `counts.min_class_size` | integer | >= 3 | Smallest class |
| `counts.class_sizes.<operator>` | integer | >= 3 | Agents per operator |
| `stoplist[]` | array of string | sorted, each >= 4 chars | Arm B stoplist from `features.build_stoplist` (73 terms) |
| `gates.<gate>` | boolean | | Global gates: `n_records`, `n_classes`, `min_class_size`, `n_labels_lt_n_records`, `radar_weeks`, `radar_allowlist`; `true` = passed |
| `gates.<arm>.<gate>` | boolean | | Per-arm gates: `distances_not_all_equal`, `max_distance_le_sqrt2`, `silhouette_range`, `fits_non_empty` |
| `arms.<arm>.vocabulary_size` | integer | >= 1 | Distinct tokens in the arm vocabulary |
| `arms.<arm>.distinct_vectors` | integer | 1-36 | Distinct token bags |
| `arms.<arm>.empty_bags` | integer | 0-36 | Bags encoded as the `<empty>` sentinel |
| `arms.<arm>.distance_quantiles.q<q>` | number | Euclidean, [0, sqrt(2)] | Pairwise-distance quantiles at q = 0.00, 0.10, 0.25, 0.50, 0.75, 0.90, 1.00 |
| `arms.<arm>.dbscan.eps` | number | Euclidean, (0, sqrt(2)] | DBSCAN radius = 0.10 quantile of nonzero pairwise distances |
| `arms.<arm>.dbscan.eps_rule` | string | | Text of the `eps` rule |
| `arms.<arm>.dbscan.min_samples` | integer | 3 | DBSCAN `min_samples` |
| `arms.<arm>.fit_cluster_counts_k7.<family>` | integer | >= 0 | Non-empty clusters for `kmeans`, `ward` at k = 7, and non-noise clusters for `dbscan` |
| `arms.<arm>.silhouette_curve_ward.<k>` | number | [-1, 1] | Silhouette of the Ward fit, k = "2".."12" (string keys) |
| `arms.<arm>.silhouette_k_star` | integer | 2-12 | Argmax of the curve, ties to the smaller k |
| `radar.n_weeks` | integer | 51 | Complete Radar weeks |
| `radar.n_series` | integer | 54 | Radar user-agent series |
| `radar.allowlist_rule` | string | | Text of the allowlist rule |
| `radar.allowlist_weeks` | array of 2 string | ISO 8601 UTC | Start of week 1 and week 13 |
| `radar.allowlist[].user_agent` | string | Radar series name | Top-5 user agent, ranked by share, ties by name |
| `radar.allowlist[].mean_share_weeks_1_13` | number | percent, 0-100 | Mean weekly share over weeks 1-13 |

### seal/v2/seal.json

| Field | Type | Unit / range | Meaning |
| --- | --- | --- | --- |
| `protocol` | string | | `METHODOLOGY-v2.md` |
| `sealed_at` | string | `YYYY-MM-DD`, local date | Date the seal was written |
| `files.<path>` | string | 64-hex | sha256 of each pinned file: `METHODOLOGY-v2.md`, `data/v2/*.json`, `results/v2/pilot/pilot.json`, `scripts/v2/*.py`, `seal/artifacts/mintlify_agents.json`, `pyproject.toml`, `uv.lock`, `.github/workflows/sealed-run-v2.yml` |
| `params.alpha` | number | 0.05 | Holm family-wise alpha |
| `params.multiplicity` | object | | `method` (`holm`), `family_size` (2) |
| `params.n_perm` | integer | 10000 | Permutation count |
| `params.seed` | integer | 0 | `numpy.random.default_rng` seed |
| `params.n_records`, `params.n_classes` | integer | 36, 7 | Copied from the pilot `counts` |
| `params.primary_k` | integer | 7 | Ward k for the primary endpoints |
| `params.silhouette_k_range` | array of 2 integer | [2, 12] | Inclusive k range of the silhouette curve |
| `params.kmeans` | object | | `random_state` (0), `n_init` (10) |
| `params.dbscan.<arm>` | object | | `eps` (copied from the pilot, 10 decimals) and `min_samples` (3) |
| `params.radar.allowlist[]` | array of string | 5 names | Pilot allowlist user agents |
| `params.radar.in_sample_weeks` | array of 2 integer | [1, 13] | Inclusive week range |
| `params.radar.out_of_sample_weeks` | array of 2 integer | [14, 51] | Inclusive week range |
| `params.radar.min_segment` | integer | 4 | Minimum weeks per change-point segment |
| `params.radar.max_change_points` | integer | 3 | Change-point cap |
| `platform.runner` | string | | `ubuntu-26.04-arm` |
| `platform.machine`, `platform.sys_platform`, `platform.python` | string | | `aarch64`, `linux`, `3.13` |
| `platform.packages.<name>` | string | version | Pinned matplotlib, numpy, scikit-learn, scipy |

### results/v2/sealed/endpoints.json

Every float is rounded to 10 decimals (`analyze.rnd`); integers and booleans
are written as is. p-values are one-sided permutation p = (1 + #{null ARI >=
observed}) / (1 + `n_perm`), so they lie in [1/10001, 1].

| Field | Type | Unit / range | Meaning |
| --- | --- | --- | --- |
| `protocol` | string | | `METHODOLOGY-v2.md` |
| `alpha`, `n_perm`, `seed`, `primary_k` | number / integer | | Echo of the sealed `params` |
| `n_records`, `n_classes` | integer | 36, 7 | Records and operator classes in the run |
| `primary.<arm>.ari` | number | ARI, [-1, 1] | Ward (k = 7) partition vs operator labels |
| `primary.<arm>.null_q95` | number | ARI | 95th percentile of the permutation null (linear) |
| `primary.<arm>.p` | number | (0, 1] | Permutation p-value |
| `primary.<arm>.p_holm` | number | (0, 1] | Holm-adjusted p over the 2 arms |
| `primary.<arm>.reject_h0` | boolean | | `true` when `p_holm` <= `alpha` |
| `descriptive.<arm>.silhouette_curve_ward.<k>` | number | [-1, 1] | As in the pilot |
| `descriptive.<arm>.k_star` | integer | 2-12 | Silhouette argmax, ties to the smaller k |
| `descriptive.<arm>.<fit>.ari` | number | ARI, [-1, 1] | Descriptive ARI for `kmeans_k7`, `kmeans_k_star`, `ward_k_star`, `dbscan` |
| `descriptive.<arm>.<fit>.n_clusters` | integer | >= 1 | Clusters in the fit; DBSCAN noise points count as singletons |
| `descriptive.<arm>.<fit>.p_nominal` | number | (0, 1] | Nominal permutation p, no multiplicity control |
| `descriptive.<arm>.dbscan.eps`, `.min_samples` | number, integer | | Sealed DBSCAN parameters |
| `radar.allowlist[]` | array of string | 5 names | Sealed allowlist |
| `radar.weeks[].week` | integer | 1-51 | Week number |
| `radar.weeks[].start` | string | ISO 8601 UTC | Monday 00:00 UTC bucket start |
| `radar.weeks[].sample` | string | `in` or `out` | Weeks 1-13 or 14-51 |
| `radar.weeks[].coverage` | number | percent, 0-100 | Summed allowlist share that week |
| `radar.weeks[].long_tail` | number | percent, 0-100 | 100 minus `coverage` |
| `radar.coverage_mean.in_sample_weeks_1_13` | number | percent | Mean coverage, weeks 1-13 |
| `radar.coverage_mean.out_of_sample_weeks_14_51` | number | percent | Mean coverage, weeks 14-51 |
| `radar.change_points[]` | array of object | 0-3 entries | `week` (integer, first week of a new segment) and `start` (its ISO 8601 date) on the weeks 14-51 long-tail series |
| `radar.segmentation.n` | integer | 38 | Series length |
| `radar.segmentation.sigma` | number | percentage points | MAD-based noise scale |
| `radar.segmentation.penalty` | number | squared percentage points | 2 sigma^2 ln(n) |
| `radar.trend_weeks_14_51.theil_sen_slope` | number | percentage points per week | Theil-Sen slope of the long-tail share |
| `radar.trend_weeks_14_51.theil_sen_slope_95_low`, `_95_high` | number | percentage points per week | 95% slope interval |
| `radar.trend_weeks_14_51.theil_sen_intercept` | number | percent | Intercept at week 0 |
| `radar.trend_weeks_14_51.kendall_tau` | number | [-1, 1] | Kendall tau, week vs long tail |
| `radar.trend_weeks_14_51.kendall_p_nominal` | number | [0, 1] | Nominal p, descriptive only (autocorrelated series) |
| `environment.packages.<name>` | string | version | Installed matplotlib, numpy, scikit-learn, scipy |
| `environment.machine`, `.sys_platform`, `.python` | string | | Platform that produced the run |
| `deviations[]` | array of string | | Package-version mismatches against the seal; empty when none |
