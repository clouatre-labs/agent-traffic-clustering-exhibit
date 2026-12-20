# Methodology

Pre-registered protocol. Everything in this document is pinned before the
sealed run; no feature is added or dropped at run time, and any methodology
change after the pilot restarts the pilot.

## Corpora

1. Cloudflare Radar AI bot aggregates, fetched from the public Radar API
   (`/radar/ai/bots/summary/user_agent` and
   `/radar/ai/bots/timeseries_groups/user_agent`). Authentication uses a
   Cloudflare API token read from the environment (`CLOUDFLARE_API_TOKEN`);
   the Radar API is a public, rate-limited service and the response is stored
   verbatim and checksum-pinned in `seal/pins.json`, so no live key is needed
   to reproduce.
2. Mintlify agent-traffic corpus, `data/agents.json` at a pinned commit of
   `github.com/mintlify/agent-traffic`, checksum-pinned in `seal/pins.json`.

Both artifacts are sha256-pinned before any record is derived; the pins are
committed under `seal/` and are never re-derived.

## Pinned feature space

The primary space concatenates two blocks:

- (a) header-presence bits: the five bits defined in
  [DATA_DICTIONARY.md](DATA_DICTIONARY.md) (`accept`, `accept_language`,
  `accept_encoding`, `connection`, `vendor_identifying`).
- (b) the L2-normalized user-agent token bag, after lowercase normalization
  and version masking.

Block weighting: the header-bit block is divided by `sqrt(B)`, where `B` is
the number of header bits (5). The token bag block is L2-normalized to unit
norm. With this construction the concatenated vector has max Euclidean
distance exactly 2 (bit block contributes at most 1, token block at most 1).

Sensitivity variant only: rank-normalized cadence features
(`records_per_day_p50`/`p90`/`p99`) enter a pinned secondary space. Cadence
features never enter the primary space.

## Pinned algorithms

Implemented with scikit-learn (pinned 1.7.2), `random_state=0` everywhere a
seed applies:

- k-means (`KMeans`, n_init=10, random_state=0)
- DBSCAN with `eps` and `min_samples` taken from pilot distance-distribution
  quantiles; the values are recorded in `seal.json` at seal time and never
  re-derived
- agglomerative Ward (`AgglomerativeClustering`, metric euclidean,
  linkage ward) at the same k as k-means

## Pinned k selection rule

k is chosen as the silhouette argmax over k = 2..12 on the pinned primary
space. The full silhouette curve for k = 2..12 is reported. The rule is
descriptive only: it fixes k for the three algorithms and makes no claim about
cluster validity.

## Endpoints

- Primary endpoint: adjusted Rand index (`sklearn.metrics.adjusted_rand_score`)
  between the pinned clustering and the known-operator labels, tested against
  a permutation null of 10,000 label permutations at alpha = 0.05 with a
  pinned seed.
- Co-primary endpoint: fraction of request volume (Radar weights) outside a
  pinned top-5 user-agent allowlist, per Radar week. Descriptive
  change-point description only; no causal claim.

## Sealing and plumbing

- `scripts/ingest.py` downloads both corpora, sha256-pins them, and writes
  `seal/pins.json`. The allowlist and DBSCAN parameters are recorded at seal
  time in `seal.json`; after the seal they are read, never recomputed.
- `scripts/analyze.py --plumbing-only` validates schema conformance, checks
  non-empty cluster counts, and generates the findings table. It computes and
  prints no cluster/label agreement number. The agreement number stays sealed
  until `seal.json` is committed and the sealed run executes.
- Raw per-agent records are written to `results/raw/` with
  `allow_nan=False`; the pilot slice is committed under `results/pilot/`.

## Change control

No feature is added or dropped at run time. Any methodology change after the
pilot restarts the pilot.
