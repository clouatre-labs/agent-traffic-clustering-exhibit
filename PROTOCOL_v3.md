# Protocol v3

Pre-registered: this text is frozen before any v3 data fetch. The seal
`seal/v3/seal.json` pins by sha256 this text, the frozen inputs under `data/v3/`
and `data/v2/`, every script under `scripts/v2/` and `scripts/v3/`, the committed
v2 sealed outputs under `results/v2/sealed/` and `figures/v2/`, `pyproject.toml`,
`uv.lock`, and the sealed-run workflow, before any v3 fit. Nothing under `seal/`,
`results/`, or `figures/` from v1 or v2 is edited; v2 sealed results stand
unchanged (continuity, Section 6).

Commit ordering: (1) this protocol is committed alone; (2) retrieval and analysis
code is committed; (3) data is fetched at that commit with a clean worktree and
committed; (4) the seal is written and the sealed-run workflow merged. The seal
is one-way after merge.

## 1. Motivation

v2 sealed findings (`results/v2/sealed/findings.md`) report a five-bot allowlist
whose share of Cloudflare-identified AI-bot requests fell 15.67 points between
weeks 1-13 (83.0037) and weeks 14-51 (67.3315), with three unexplained structure
findings:

1. Change points at weeks 19 (2026-04-27), 33 (2026-08-03), and 39 (2026-09-14)
   carry no calendar grounding in v2.
2. No drift rule was ever declared or tested: v2 has no sequential decision rule
   anywhere in its sealed artifacts. The premise that a drift rule was "tested on
   one quarter only" is false for v2 as sealed; v3 therefore declares the rule
   for the first time (Section 3) and labels it retrospective.
3. ClaudeBot gained inside the allowlist (+1.25 in-sample to out-of-sample mean)
   while Claude-SearchBot gained outside it (+1.83). Both are Anthropic agents,
   so the coverage loss may track behavior-category churn within an operator
   rather than operator share (Section 5).

## 2. Data: Radar retrieval

v3 replaces no v2 input. It makes one fresh retrieval, on the frozen window, of
the same endpoint v2 used, so every v3 analysis runs on the same 51 weeks and
API-side revisions between retrievals become measurable.

Frozen retrieval specification:

- Endpoint: `GET https://api.cloudflare.com/client/v4/radar/ai/bots/timeseries_groups/user_agent`.
  The path is documentation-marked deprecated in favor of a successor family;
  v3 pins the proven path anyway, because byte-level comparability with the v2
  stored response outweighs deprecation risk inside a one-way sealed protocol.
- Params: `aggInterval=1w`, `dateStart=2025-12-22T00:00:00Z`,
  `dateEnd=2026-12-14T00:00:00Z`, `normalization=PERCENTAGE`,
  `limitPerGroup=100`, `format=json` (identical to v2's request block).
- Retrieval window: the 51 complete weeks 2025-12-22 to 2026-12-14; incomplete
  buckets are dropped by the same rule as v2 (bucket end after `dateEnd`).
- API version pin: the Cloudflare API exposes no version field on this endpoint.
  v3 pins the `client/v4` base path, the response `meta` block
  (`aggInterval`, `normalization`, `dateRange`, `lastUpdated`) byte-for-byte via
  the stored raw response, and the commit SHA at which the fetch ran. The fetch
  refuses to run on a dirty worktree, so the recorded commit identifies the
  exact code that produced the stored bytes.
- Storage: `data/v3/radar_user_agent_weekly.json` holds the API response
  verbatim under `response` beside a `request` block (`endpoint`, `params`,
  `fetched_at`, `fetch_commit`, `api` base path). sha256 pins live in
  `data/v3/pins.json`. CI never fetches; CI verifies offline.

## 3. Sequential drift backtest (retrospective, exploratory)

v2 declared no drift rule; the following rule is new in v3 and is a
retrospective backtest over fixed historical data, not a prospective sequential
test. No inferential p-value is attached to it.

- Statistic: weekly allowlist coverage = the sum of the five frozen allowlist
  user-agent weekly shares (Bingbot, ClaudeBot, Googlebot, GPTBot,
  Meta-ExternalAgent, the v2 allowlist unchanged), over the 51 weeks.
- Boundaries: after weeks 13, 26, and 39 (every 13 weeks of the series; the
  first boundary is v2's in-sample/out-of-sample boundary). Quarter Q1 = weeks
  1-13, Q2 = 14-26, Q3 = 27-39, Q4 = 40-51.
- Rule: threshold frozen at 5.0 percentage points. The initial baseline is the
  Q1 mean. At each boundary in order, if the mean of the quarter just ended is
  at least 5.0 pp below the baseline in effect, the boundary is a TRIP and the
  baseline is re-set to the mean of the quarter just ended (re-baseline
  cascade); otherwise it is a HOLD and the baseline is unchanged.
- Reporting: every boundary with its exact week-start dates, the baseline in
  effect, the quarter mean, the decision, and the final baseline and total
  drift from Q1.

## 4. Change-point dating (descriptive)

The v2 segmentation method (penalized binary segmentation, maximum 3 change
points, minimum segment 4 weeks) is re-run unchanged on the v3 long-tail series
(100 minus coverage) over weeks 14-51. Change-point weeks are mapped to their
week-start dates from the API series. Two policy events are frozen:

- 2026-07-01: Cloudflare's second Content Independence Day (per-crawler
  Search/Agent/Training categories announced).
- 2026-09-15: mixed-use crawler defaults effective for new and free-tier
  domains.

Alignment is reported descriptively: a change point "aligns" with an event when
the event date falls within the [week start, week start + 7 days) of the
change-point week or the immediately preceding week. No causal claim is made;
the series is autocorrelated and the events are many.

## 5. Operator-vs-category test (exploratory)

Pre-registered hypothesis: coverage loss tracks behavior-category churn within
an operator rather than operator share. Frozen operationalization on the v3
per-bot weekly series, labeled exploratory throughout:

- Agents: ClaudeBot and Claude-SearchBot (both Anthropic), both present in the
  v2 stored series.
- Endpoints per agent: mean share in weeks 1-13, mean in weeks 14-51, and the
  difference; plus the combined share of the two agents (Anthropic pair total)
  in and out, testing whether the operator's total share is stable while its
  composition shifts.
- Churn: week-over-week differences (50 values) of each agent's share; Pearson
  and Spearman correlation between the two agents' weekly shares and between
  their week-over-week differences, with nominal p-values (autocorrelated
  series; no inference).

A result supports the hypothesis descriptively when the pair total is roughly
stable while ClaudeBot falls and Claude-SearchBot rises; it is not a
confirmatory test and carries no multiplicity correction.

## 6. Continuity

- v2 sealed results stand unchanged. `scripts.v2.seal --verify` must pass as a
  precondition of the v3 sealed run.
- The v3 sealed run re-derives the v2 sealed outputs by re-running
  `scripts.v2.analyze --sealed-run` into a temporary directory on the pinned
  platform and diffs every file byte-for-byte against the committed
  `results/v2/sealed/{endpoints.json,findings.md}` and `figures/v2/*.png`.
  Re-derived figures: primary ARI null histogram, allowlist coverage with
  change points, PCA clusters (all three v2 figures). Every file's committed
  and re-derived sha256 and the match verdict are disclosed in v3 findings;
  any divergence is reported byte-for-byte (both digests per file), not
  silently accepted.
- Overlap weeks: the fresh v3 retrieval covers the same 51 weeks as the v2
  stored input. Every common (week, user agent) pair is compared; identical,
  changed, added, and removed series are disclosed with the maximum absolute
  difference per changed week. The v3 endpoints above are computed on the v3
  retrieval; overlap divergences qualify, but do not override, their reading.

## 7. Frozen parameters

Not pilot-derived; frozen by this text before the fetch:

```json
{
  "allowlist": ["Bingbot", "ClaudeBot", "GPTBot", "Googlebot", "Meta-ExternalAgent"],
  "drift_threshold_pp": 5.0,
  "quarter_boundaries_after_week": [13, 26, 39],
  "in_sample_weeks": [1, 13],
  "out_of_sample_weeks": [14, 51],
  "max_change_points": 3,
  "min_segment": 4,
  "exploratory_agents": ["ClaudeBot", "Claude-SearchBot"],
  "policy_events": [
    {"date": "2026-07-01", "label": "Content Independence Day categories"},
    {"date": "2026-09-15", "label": "Mixed-use crawler defaults effective"}
  ],
  "seed": 0
}
```

## 8. Platform and determinism

Same as v2: the sealed run executes only on `ubuntu-26.04-arm`, CPython 3.13,
with the package versions pinned in the seal and `uv.lock`. One seeded random
discipline (`seed = 0`; the v3 endpoints themselves are deterministic, seeds
govern only the re-used v2 permutation nulls inside the continuity
re-derivation). Outputs are sorted-key ASCII JSON rounded to 10 decimals and
must re-derive byte-for-byte in CI. `results/v3/sealed/findings.md` follows the
v2 format: title, generator line, Methodology, Continuity, Results, Caveats,
Deviations, and is written only by `python -m scripts.v3.analyze --sealed-run`,
executed only in CI after `seal/v3/seal.json` is merged. Locally, only
`--synthetic-selftest` runs.
