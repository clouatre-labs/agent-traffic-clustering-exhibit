# Methodology v2

Pre-registered: frozen by seal/v2/seal.json. This document, the frozen inputs under `data/v2/`, the feature builder under `scripts/v2/`, and the label-free pilot under `results/v2/pilot/` land before any v2 analysis code exists. The next change adds the analysis script and freezes this text, the code, the inputs, the pilot output, and `uv.lock` by hash in a new seal file under `seal/v2/`, before any v2 fit. The v1 protocol in [METHODOLOGY.md](METHODOLOGY.md) and every v1 file under `seal/`, `results/`, and `figures/` stay unchanged.

## Why v2 exists

The v1 audit in [DEVIATIONS.md](DEVIATIONS.md) found that the v1 endpoints cannot answer the questions they were registered for: Radar labels are singletons (D2), header bits carry no per-agent data (D3), operator names leak into the token bag (D4), the allowlist is in-sample over 4 weeks (D6), and the v1 primary is platform-dependent (D16). v2 re-registers endpoints that the data that actually exists can answer.

## Commit ordering

1. This change: protocol text, frozen inputs, feature builder, label-free pilot with fail-closed gates.
2. Next change: the v2 analysis script and `seal/v2/`, hashing every input of the sealed run. The script refuses a sealed run when a hash differs.
3. Final change: the sealed run, executed only in CI.

No cluster/label agreement number, permutation statistic, label-cluster crosstab, or Radar coverage on weeks 14-51 is computed before step 3.

## Data

Mintlify: `data/agents.json` of `mintlify/agent-traffic` at commit `ee1bc00a8c11086c5ddd853f871b8434f8531d0c`, stored at `seal/artifacts/mintlify_agents.json` with sha256 `64bb2b241797d3645f210541fc5d46777af6759a383d9033e8cacf59fdf91800` (the v1 pin, reused byte for byte).

Cloudflare Radar: `GET /client/v4/radar/ai/bots/timeseries_groups/user_agent` with `dateStart=2025-12-22T00:00:00Z`, `dateEnd=2026-12-14T00:00:00Z`, `aggInterval=1w`, `limitPerGroup=100` (the API maximum), `normalization=PERCENTAGE`, `format=json`. The API requires a token (`CLOUDFLARE_API_TOKEN`). The response is fetched once by `python -m scripts.v2.ingest --fetch`, stored as returned under `response` in `data/v2/radar_user_agent_weekly.json` next to a `request` block (endpoint, parameters, fetch timestamp), and pinned by sha256 in `data/v2/pins.json`. CI never fetches; `python -m scripts.v2.ingest --verify` checks both sha256 pins offline.

Complete-week rule: the loader drops every bucket whose week ends after `dateEnd` (timestamp + 7 days > `dateEnd`) and asserts exactly 51 weeks, the first at 2025-12-22, no `other` series, and the pinned series count (54). Week 1 is 2025-12-22; weeks 1-13 end 2026-03-22.

Values are weekly shares of AI-bot requests in percent (they sum to 100 per week). No endpoint returns absolute volumes, so no volume weighting is possible.

Disclosure: the Radar series was viewed during the design of v2 (for example the Googlebot share over the year). Every Radar endpoint below is therefore descriptive, not confirmatory. The Mintlify corpus was analysed in v1, so the Mintlify endpoints are a secondary-data pre-registration.

## Record selection

From the 98 Mintlify agents, drop operator `Various` (a pseudo-operator) and every agent without a literal `examples` entry, then drop every operator with fewer than 3 remaining agents. The expected result is 36 records across 7 operators (Google 10, Amazon 9, Anthropic 4, Meta 4, OpenAI 3, Mistral 3, Moonshot AI 3); the pilot asserts the record count, the class count, and the minimum class size. The operator field is the label. Labels are used only for record selection, the stoplist, and the sealed agreement tests.

## Feature arms

Both arms use only the literal user-agent strings in `examples`; `userAgents` regex patterns do not enter the bag.

Tokenizer (`scripts/v2/features.tokenize`): remove regex syntax (named and non-capturing group openers, character classes, `\d`, letter escapes such as `\b`; escaped punctuation becomes the literal character; a class or `\d` becomes a version), lowercase, replace each digit run (with `.` or `_` separators) by `<v>`, and take tokens that start with a letter or `<v>` and continue over letters, `/`, `_`, `.`, `-`, and `<v>`, with trailing `/._-` stripped. This fixes the v1 artifacts (`bgptbot/`, `version>`, `claude-code/<`).

- Arm A, names-included: the token-count bag of every example. It measures whether declared brand tokens group agents by operator.
- Arm B, identity-stripped UA structure: as arm A, but every URL or email address is replaced by one `<url>` sentinel before version masking, and every token that contains a stoplist term as a substring is removed. It is a falsification test of structure beyond declared identity; with names and URLs stripped the space collapses toward a few browser and bot templates, so a null result is the expected outcome and is reported as such.

Stoplist (`build_stoplist`): every token from the operator name, agent id, and agent name of the 36 selected records, plus each alphabetic part of those tokens, kept when 4 or more characters long, sorted. It is generated by the committed code and recorded in `results/v2/pilot/pilot.json`; it is not edited by hand.

Empty bags: a bag with no token other than the `<v>` and `<url>` sentinels is encoded as the single `<empty>` sentinel. Vectors use a fixed sorted vocabulary, raw counts, and L2 normalization, so no row is zero and every pairwise Euclidean distance lies in [0, sqrt(2)].

Not evaluable: the header block and the impersonation endpoint. Neither corpus holds per-agent or per-request header data (Mintlify `data/headers.json` is a 10-entry generic glossary; Radar returns aggregates), and catalog entries are self-declared, so a declared operator equals the label by construction.

## Primary endpoints (Mintlify, one per arm)

- Clustering: Ward agglomerative clustering (scikit-learn 1.7.2, Euclidean) at k = number of operator classes (7).
- Statistic: adjusted Rand index (ARI) between the Ward partition and the operator labels, computed with `sklearn.metrics.adjusted_rand_score`.
- Null: records are ordered by agent id ascending. One generator `rng = numpy.random.default_rng(0)` draws 10,000 permuted label vectors as `rng.permutation(labels)` in sequence; the 10,000 vectors are generated once and shared by both arms and by the descriptive families. One-sided p = (1 + #{null ARI >= observed ARI}) / (1 + 10000).
- Multiplicity: Holm step-down over the 2 arm p-values at family-wise alpha 0.05.
- Effect context: the null 95th percentile, `numpy.quantile(null, 0.95, method="linear")`, is reported next to each observed ARI.

Ward is deterministic and does not depend on the silhouette argmax, which flipped across platforms in v1 (D16).

## Descriptive endpoints (Mintlify, no inference)

- Silhouette curve of Ward fits over k = 2..12 and k* = argmax (ties to the smaller k).
- k-means (`random_state=0`, `n_init=10`) at k = 7 and at k*, with ARI against labels reported as descriptive.
- DBSCAN takes no k: it is fit once per arm with the pilot-recorded `eps` and `min_samples=3`, descriptive only. `eps` per arm = 0.10 quantile of the nonzero pairwise Euclidean distances of that arm; the value is recorded by the pilot and sealed. For descriptive ARI, each DBSCAN noise point (label -1) is its own singleton cluster.

## Radar descriptive endpoints

- Allowlist (out of sample): the top 5 user agents by mean weekly share over weeks 1-13, ties broken by name. The pilot records it with the weeks 1-13 means only.
- Coverage: weekly summed share of the allowlist on weeks 14-51, with weeks 1-13 reported for in-sample contrast. Long-tail share = 100 minus coverage.
- Change points: binary segmentation on the weeks 14-51 long-tail share series, implemented in numpy (no new dependency). Cost = sum of squared deviations from the segment mean; candidate splits leave at least 4 weeks on each side; at each step, split the segment whose best split gives the largest cost reduction, and accept it only if the reduction exceeds penalty = 2 sigma^2 ln(n), where n is the series length (38). sigma = median(|d - median(d)|) / (0.6745 sqrt(2)), where d is the first differences of the series. Stop at 3 change points or when no split exceeds the penalty.
- Trend: Theil-Sen slope with Kendall tau (scipy 1.18.1) on the weeks 14-51 long-tail series. Weekly shares are autocorrelated, so the Kendall p-value is nominal and descriptive only.

## Platform

The sealed run executes only in CI on `ubuntu-26.04-arm` with `uv sync --locked` and CPython 3.13 (`requires-python = ">=3.13,<3.14"`), numpy 2.5.5, scipy 1.18.1, scikit-learn 1.7.2, and matplotlib 3.10.8 pinned in `pyproject.toml` and `uv.lock`. CI regenerates the pilot output and diffs it against the committed file; when macOS and Linux differ, the Linux CI output is authoritative.

## Pilot gates

`python -m scripts.v2.pilot --plumbing-only` runs the offline pin check, builds both arms, and fails closed (nonzero exit) unless:

- 36 records, 7 classes, minimum class size 3, and fewer labels than records;
- per arm, the pairwise distances are not all equal and the maximum is at most sqrt(2) + 1e-9;
- per arm, the Ward silhouette curve over k = 2..12 has a range above 1e-3;
- per arm, k-means and Ward at k = 7 return 7 non-empty clusters and DBSCAN returns at least one non-noise cluster;
- Radar has 51 weeks and the allowlist is computable.

The pilot uses no labels beyond the class counts and the stoplist. It records counts, per-arm distinct-vector and empty-bag counts, vocabulary size, distance quantiles, the silhouette curve, DBSCAN `eps`, gate results, the stoplist, and the Radar allowlist. A failed gate is recorded and stops the pipeline; rules are not tuned to pass it.

## Deviations policy

Before the seal, changes to this document land through reviewed pull requests and restart the pilot. After the seal, nothing here, in `scripts/v2/`, or in `data/v2/` changes; any departure during the sealed run is reported as a dated, labeled deviation next to the results, and a methodology change requires a new seal file and a new sealed run, never an edit to the existing seal.
