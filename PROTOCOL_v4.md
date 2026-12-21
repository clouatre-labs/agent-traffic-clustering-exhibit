# Protocol v4

Pre-registered: this text is frozen before any v4 data fetch. The seal
`seal/v4/seal.json` pins by sha256 this text, the frozen inputs under `data/v4/`
together with `data/v2/` and `data/v3/`, every script under `scripts/v2/`,
`scripts/v3/`, and `scripts/v4/`, the committed v2 and v3 sealed outputs under
`results/v2/sealed/`, `figures/v2/`, `results/v3/sealed/`, and `figures/v3/`,
`pyproject.toml`, `uv.lock`, and the sealed-run workflow, before any v4 fit.
Nothing under `seal/`, `results/`, or `figures/` from v1, v2, or v3 is edited;
v2 and v3 sealed results stand unchanged (continuity, Section 7).

Commit ordering: (1) this protocol is committed alone; (2) retrieval and
analysis code is committed; (3) data is fetched at that commit with a clean
worktree and committed; (4) the seal is written and the sealed-run workflow
merged. The seal is one-way after merge.

Scope: Track A only (public-data scale and taxonomy extension). Track B
(edge-log transfer test) is out of scope for v4: no local edge-log export is
available to this exhibit, and no Track B endpoint is declared, fetched, or
analyzed here.

## 1. Motivation

v2 sealed findings establish that Ward clustering of 36 Mintlify records agrees
with operator labels above chance (identity_stripped ARI 0.1845, Holm p 0.0020)
but does not recover operators, and that template collisions (identical token
bags across operators) drive the structure. The v2 corpus is small; Cloudflare
Radar now publishes a `/radar/bots` catalog of thousands of bots with
operator, category, accessLevel, contentUse, and userAgentPatterns metadata,
plus a weekly taxonomy of bot, bot-operator, user-agent, and crawl-purpose
shares. v4 asks whether the v2 conclusion (agreement above chance, driven by
UA templates, not operator recovery) holds at catalog scale against Radar's
own taxonomy, and whether the v3 drift finding extends to operator and
crawl-purpose level. The confirmatory layer reuses the exact v2 protocol
parameters; everything else is exploratory or descriptive.

## 2. Data: Radar retrieval

v4 replaces no v2 or v3 input. It makes one fresh retrieval set, on the frozen
window, of the endpoints below, and one pinned snapshot of the ai-robots.txt
corpus.

Frozen retrieval specification:

- Catalog: `GET /client/v4/radar/bots?limit=5000` in one call. Verified live:
  all server-side query filters on this endpoint (categories, accessLevel,
  contentUse, operator, name, slug, userAgentPatterns, and the deprecated
  category and kind params) are accepted with HTTP 200 and silently ignored;
  responses return the same alphabetical first-N regardless of filter values.
  v4 therefore never sends a server-side filter and performs all filtering
  client-side (Section 5). The raw dump is stored verbatim with a recorded
  bot count.
- Catalog detail: `GET /client/v4/radar/bots/{slug}` for a frozen sample of
  5 slugs (the first 5 slugs in alphabetical order of the stored catalog dump),
  as descriptive documentation of documentationUrl and operatorWebsiteUrl.
- Timeseries (all with `aggInterval=1w`, `dateStart=2025-12-22T00:00:00Z`,
  `dateEnd=2026-12-07T00:00:00Z`, `normalization=PERCENTAGE`,
  `limitPerGroup=100`, `format=json`; a v3-style 51-week window):
  - `GET /radar/bots/timeseries_groups/BOT`
  - `GET /radar/bots/timeseries_groups/BOT_OPERATOR` and the same path with
    `botVerificationStatus=VERIFIED`
  - `GET /radar/ai/bots/timeseries_groups/USER_AGENT`
  - `GET /radar/ai/bots/timeseries_groups/CRAWL_PURPOSE`
  Endpoint-tree rule: USER_AGENT and CRAWL_PURPOSE exist only under
  `/radar/ai/bots/timeseries_groups/`; BOT and BOT_OPERATOR only under
  `/radar/bots/timeseries_groups/`. The deprecated lowercase
  `.../timeseries_groups/user_agent` path (used by v2 and v3) is never sent;
  the capitalized USER_AGENT dimension path replaces it (DEVIATIONS.md).
  The deprecated `botKind` filter is never sent.
- Envelope keys, asserted exactly by the fetch module: catalog list
  `result.bots`, catalog detail `result.bot`, timeseries `result.serie_0`
  (singular; a `series_0` key is a parse error), summary `result.summary_0`.
- Week filter: raw window responses legitimately carry 52 timestamps; the
  51-week filter drops any bucket whose week ends after `dateEnd` by the same
  rule as `scripts.v2.ingest.load_radar_weeks` (bucket end = ts + 7d), keeping
  exactly 51 weeks starting 2025-12-22T00:00:00Z.
- CRAWL_REFER_RATIO: `GET /radar/bots/crawlers/summary/CRAWL_REFER_RATIO`
  is pulled once as a descriptive refer-to-crawl ratio map by operator, with
  the retrieval date recorded; no inference is attached.
- API version pin: the `client/v4` base path, the response `meta` block, and
  the commit SHA at which the fetch ran are recorded. The fetch refuses to run
  on a dirty worktree and requires `CLOUDFLARE_API_TOKEN`; the token is never
  printed or stored.
- ai-robots.txt: `robots.json` and `table-of-bot-metrics.md` from
  `ai-robots-txt/ai.robots.txt` at the frozen commit
  `d63d4aa3ea10227f659b47ec11f51e14193571d7` (robots.json blob
  `c0e46dc96b41318abb56858dec97711877dfed3d`, 216 entries, each with an
  `operator` field), fetched via raw.githubusercontent.com at that SHA.
- Storage: `data/v4/*.json` hold API responses verbatim under `response`
  beside a `request` block; sha256 pins live in `data/v4/pins.json` with meta
  (series_count, weeks_kept, lastUpdated) per series. CI never fetches; CI
  verifies offline.

## 3. Confirmatory clustering (Track A)

The v2 protocol parameters are reused unchanged through the unmodified
`scripts.v2` feature and analysis functions:

- Corpus: catalog bots whose operator is non-null and whose userAgentPatterns
  are non-empty (documented patterns), grouped by normalized operator
  (Section 6); operators with fewer than 3 records are dropped (v2
  MIN_CLASS_SIZE = 3, unchanged).
- Arms: names_included and identity_stripped, built by
  `scripts.v2.features` (tokenize, stoplist, build_bag, vectorize) on catalog
  records mapped to the v2 record shape (operator, id = slug, name,
  examples = userAgentPatterns). The stoplist is rebuilt on the v4 records
  by the frozen v2 rule.
- Test: Ward clustering at k = 7 (primary_k from the v2 seal params), ARI
  against normalized operator labels, one-sided permutation p over 10000
  shared-label permutations (seed 0), Holm step-down with family_size 2
  (the two arms) at alpha 0.05. Silhouette k sweep 2-12 descriptive;
  k-means n_init 10 random_state 0 and DBSCAN (eps from the v2 seal params)
  descriptive.
- Falsification-test applicability: the falsification test is declared for
  the identity-stripped arm. A template collision is defined by unique token
  sets, not total records: two bots collide when their pattern token sets are
  identical. The duplicate-UA collision report counts colliding unique token
  sets and the records they cover; clusters are interpreted against that
  report, so an ARI above chance is attributed to operator recovery only if
  it survives exclusion of colliding token sets (descriptive comparison,
  both reported).
- ai-robots.txt arm: a parallel clustering over the pinned corpus, with
  operator labels derived from robots.json `.operator` after the frozen
  normalization rule of Section 6, joined to Radar bots by UA-pattern token
  match. If fewer than 3 normalized operators reach MIN_CLASS_SIZE after
  normalization (119 free-text operator strings normalize noisily), the arm
  falls back to a strictly descriptive summary of the corpus (entry counts
  by normalized operator) with no clustering claim. Which path ran is
  disclosed in the sealed findings.

## 4. Exploratory drift and concentration

Mirroring the v3 quarterly machinery:

- Statistic per series: top-5 concentration (sum of the 5 largest weekly
  shares) and per-series shares for USER_AGENT, BOT_OPERATOR (raw and
  VERIFIED), CRAWL_PURPOSE, and BOT.
- Rule: the v3 sequential drift rule unchanged, threshold 5.0 pp, boundaries
  after weeks 13, 26, 39, TRIP re-baselines. The USER_AGENT series overlaps
  51 v2/v3 weeks; its drift is labeled descriptive for overlap weeks (API-side
  revisions possible), exploratory for the extension to operator and purpose.
- No policy-event alignment is declared for v4; the v3 events stay frozen in
  v3 artifacts only.

## 5. Client-side filtering rules

Because server-side filters are silently ignored, the frozen client-side
filters replicate them exactly on the full dump: equality on `operator`,
`accessLevel`, `contentUse`, and slug; substring on `name`; membership on
`categories` (the array; the deprecated singular `category` is ignored).
Filters are pure functions of the stored dump and are covered by unit tests.

## 6. Operator normalization and null handling

Frozen before the fetch:

- Normalization: lowercase; every run of characters outside [a-z0-9] becomes
  one `_`; leading and trailing `_` stripped. Deterministic and total.
- Null operator in the catalog: the record is excluded from every labeled
  analysis (no "unknown" class is created).
- Null or empty userAgentPatterns: the record is excluded from the
  confirmatory arms (no pattern evidence) and retained in catalog counts.
- Null contentUse or accessLevel: retained as explicit null in the BotBase
  metadata summary; never imputed.

BotBase metadata summary (descriptive): counts of bots per category
(`categories` array, exploded), per accessLevel, per contentUse (null shown
as its own bucket), pattern overlap with the pinned ai-robots.txt corpus
(UA token-set intersection), and multi-category counts.

## 7. Continuity

- v2 and v3 sealed results stand unchanged. `scripts.v2.seal --verify` and
  `scripts.v3.seal --verify` must pass as a precondition of the v4 sealed run.
- The v4 sealed run first verifies `seal/v4/seal.json`, then re-derives the
  v2 sealed outputs by re-running `scripts.v2.analyze --sealed-run` into a
  temporary directory and diffs every file byte-for-byte against the
  committed `results/v2/sealed/{endpoints.json,findings.md}` and
  `figures/v2/*.png` (the v3 `rederive_v2` pattern), then re-derives the v3
  sealed outputs the same way against `results/v3/sealed/` and `figures/v3/`.
  Every file's committed and re-derived sha256 and the match verdict are
  disclosed in v4 findings; any divergence is reported byte-for-byte, never
  silently accepted.
- The v4 writes only under `results/v4/` and `figures/v4/`.

## 8. Frozen parameters

Not pilot-derived; frozen by this text before the fetch:

```json
{
  "aggInterval": "1w",
  "dateStart": "2025-12-22T00:00:00Z",
  "dateEnd": "2026-12-07T00:00:00Z",
  "expected_weeks": 51,
  "first_week": "2025-12-22T00:00:00Z",
  "drift_threshold_pp": 5.0,
  "quarter_boundaries_after_week": [13, 26, 39],
  "in_sample_weeks": [1, 13],
  "out_of_sample_weeks": [14, 51],
  "seed": 0,
  "n_perm": 10000,
  "multiplicity": {"family_size": 2, "method": "holm"},
  "alpha": 0.05,
  "primary_k": 7,
  "n_classes": 7,
  "silhouette_k_range": [2, 12],
  "kmeans": {"n_init": 10, "random_state": 0},
  "min_class_size": 3,
  "catalog_limit": 5000,
  "detail_sample_size": 5,
  "ai_robots_commit": "d63d4aa3ea10227f659b47ec11f51e14193571d7",
  "ai_robots_robots_blob": "c0e46dc96b41318abb56858dec97711877dfed3d"
}
```

## 9. Platform and determinism

Same as v2/v3: the sealed run executes only on `ubuntu-26.04-arm`, CPython
3.13, with the package versions pinned in the seal and `uv.lock`. One seeded
random discipline (`seed = 0`; the v4 clustering endpoints themselves are
deterministic, seeds govern only the re-used v2 permutation nulls inside the
continuity re-derivation). Outputs are sorted-key ASCII JSON rounded to 10
decimals and must re-derive byte-for-byte in CI. `results/v4/sealed/findings.md`
follows the v2/v3 format and is written only by
`python -m scripts.v4.analyze --sealed-run`, executed only in CI after
`seal/v4/seal.json` is merged. Locally, only `--synthetic-selftest` runs.
