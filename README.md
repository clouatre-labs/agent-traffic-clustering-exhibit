<div align="center">

# Agent Traffic Clustering Exhibit

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25487120.svg)](https://doi.org/10.5281/zenodo.25487120)
[![Result](https://img.shields.io/badge/result-v2-v4_sealed-red)](#v4-sealed-endpoints)
[![Pre-registration](https://img.shields.io/badge/prereg-v2--v4-purple)](seal/v4/seal.json)
[![Corpora](https://img.shields.io/badge/corpora-2-orange)](#corpora)
[![Schema](https://img.shields.io/badge/schema-validated-green)](validate_schema.py)

## Abstract

Does unsupervised clustering of catalogued AI-agent user-agent strings agree with the operators that publish them, and how much of Cloudflare-identified AI-bot traffic falls outside a fixed allowlist of the five most common bots? Version 2 of this exhibit answers both under a pre-registered protocol ([METHODOLOGY-v2.md](METHODOLOGY-v2.md)), frozen by [seal/v2/seal.json](seal/v2/seal.json) and the tag `prereg-v2`, with the sealed run executed in CI on the pinned Linux platform. On 36 Mintlify catalog records from 7 operators, Ward clustering at k = 7 agrees with operator labels more than chance in both feature arms after Holm correction (identity_stripped ARI 0.1845, Holm p 0.0020; names_included ARI 0.1415, Holm p 0.0047), but both values are low in absolute terms: above chance, not recovery of operators. Descriptively, the five-bot allowlist covered a mean 83.0037 percent of Cloudflare-identified AI-bot requests in weeks 1-13 and 67.3315 percent in weeks 14-51. Version 3 found the coverage drift persistent across all four quarters, and version 4, applying the same sealed protocol to the 2234-bot Radar catalog corpus, no longer rejects H0 (Holm p 0.1576 in both arms) while the exploratory drift extends to operator level (5.22 pp) but not to crawl-purpose mix (0.00 pp); the v1 sealed result is superseded for interpretation by its audit ([DEVIATIONS.md](DEVIATIONS.md)).

</div>

## Status

**v2 sealed result: read.** The sealed run ([Sealed Run v2, CI run 50710927060](https://github.com/clouatre-labs/agent-traffic-clustering-exhibit/actions/runs/50710927060)) executed on `main` at commit `894667f3e284ab4c52f8169477c0e98b4fd56196`, the commit tagged `prereg-v2`. Its outputs are committed byte-for-byte in [results/v2/sealed/](results/v2/sealed/) and [figures/v2/](figures/v2/), and the required CI v2 Re-derivation job re-runs the sealed analysis and diffs both directories byte-for-byte.

- Primary (confirmatory): both Mintlify arms reject H0 after Holm step-down at alpha 0.05. The ARIs (0.1845 and 0.1415) sit well above the null 95th percentiles (0.0765 and 0.0708) but far below the 0.65 conventionally read as poor recovery (Steinley, 2004), where ARI 1 is perfect agreement.
- Radar endpoints (descriptive only): the Radar series was viewed during the v2 design, so allowlist coverage, change points, and trend carry no inference.
- v1 (superseded): the v1 sealed outputs stay unchanged and verified by [integrity/v1.sha256](integrity/v1.sha256); a post-seal audit disclosed 16 deviations in [DEVIATIONS.md](DEVIATIONS.md). See [History](#history).
- v3 (sealed result: read): [PROTOCOL_v3.md](PROTOCOL_v3.md) is frozen before the v3 data fetch and pinned by [seal/v3/seal.json](seal/v3/seal.json), which also pins the committed v2 sealed outputs so continuity is byte-for-byte. A fresh Radar retrieval of the frozen 51-week window is stored under [data/v3/](data/v3/) (fetch commit `70dcae1a45a52ac2be09ac840003a7324aa5a382`, 2026-12-21, 51 weeks, 54 series). The sealed run ([Sealed Run v3, CI run 50839734067](https://github.com/clouatre-labs/agent-traffic-clustering-exhibit/actions/runs/50839734067)) executed on `main` at the prereg commit `64d8301e2305f5a4b3090d89dd38f6ba08df651b`; its outputs are committed in [results/v3/sealed/](results/v3/sealed/) and [figures/v3/](figures/v3/), re-derived byte-for-byte by the CI v3 Re-derivation job. See [v3 sealed endpoints](#v3-sealed-endpoints).

- v4 (sealed result: read): [PROTOCOL_v4.md](PROTOCOL_v4.md) is frozen before any v4 fetch and pinned by [seal/v4/seal.json](seal/v4/seal.json), which pins the committed v2 AND v3 sealed outputs so continuity is byte-for-byte. The checksummed retrieval is stored under [data/v4/](data/v4/) (fetch commit `23f3bf019c784321b4ca56c9ba029a23677218b7`, 2026-12-21): one verbatim `/radar/bots` catalog dump (limit=5000, 2234 bots, offset-verified complete; the documented `botCategory`/`botOperator`/`botVerificationStatus` filters work live but are not sent, so the snapshot stays a single sha256-pinnable dump; `limitPerGroup` is omitted for CRAWL_PURPOSE only, which rejects it with code 2001), four weekly timeseries trees plus a VERIFIED-operator variant on the frozen 51-week window (2025-12-22 to 2026-12-07), the CRAWL_REFER_RATIO descriptive pull, and the ai-robots.txt corpus pinned at commit `d63d4aa3ea10227f659b47ec11f51e14193571d7`. The sealed run ([Sealed Run v4, CI run 50892459091](https://github.com/clouatre-labs/agent-traffic-clustering-exhibit/actions/runs/50892459091)) executed on `main` after the seal was merged; its outputs are committed in [results/v4/sealed/](results/v4/sealed/) and [figures/v4/](figures/v4/). Track B (edge-log transfer test) is out of scope for v4: no local edge-log export exists. See [v4 sealed endpoints](#v4-sealed-endpoints). Release mapping: v0.2.0 packages v2 and v3 (v1 retained unchanged); v0.3.0 packages v2, v3, and v4 and carries version DOI [10.5281/zenodo.25504420](https://doi.org/10.5281/zenodo.25504420); the concept DOI [10.5281/zenodo.25487120](https://doi.org/10.5281/zenodo.25487120) continues to cite all versions.

## Corpora

*Table 1: Checksum-pinned v2 inputs; pins live in [data/v2/pins.json](data/v2/pins.json).*

| Corpus | Source | Pin | Records |
| --- | --- | --- | --- |
| Mintlify agent-traffic | `mintlify/agent-traffic`, `data/agents.json` at commit `ee1bc00a8c11086c5ddd853f871b8434f8531d0c` | sha256 `64bb2b241797d3645f210541fc5d46777af6759a383d9033e8cacf59fdf91800` | 36 (7 operator classes) |
| Cloudflare Radar AI bots, weekly user-agent shares | `radar/ai/bots/timeseries_groups/user_agent`, `aggInterval=1w`, `normalization=PERCENTAGE`, 2025-12-22 to 2026-12-14, fetched 2026-12-21 | sha256 `63eea5de151d241372fe3ccf9a999947c745e604b57dc1011636a1d3fa36e499` | 51 weeks, 54 series |

## Primary endpoints

*Table 2: Ward ARI against operator labels, k = 7 per arm, one-sided permutation p over 10000 shared label permutations (seed 0), Holm step-down at alpha 0.05. Source: [results/v2/sealed/findings.md](results/v2/sealed/findings.md) and [results/v2/sealed/endpoints.json](results/v2/sealed/endpoints.json).*

| Arm | ARI | Permutation p | Holm p | Decision | Null q95 |
| --- | --- | --- | --- | --- | --- |
| identity_stripped | 0.1845 | 0.0010 | 0.0020 | reject H0 | 0.0765 |
| names_included | 0.1415 | 0.0047 | 0.0047 | reject H0 | 0.0708 |

Descriptive Mintlify fits carry no inference: silhouette selects k* = 12 (identity_stripped, ARI 0.1423) and k* = 2 (names_included, ARI -0.0220); DBSCAN gives ARI -0.0207 and -0.0212.

## Radar allowlist coverage

*Table 3: Descriptive Radar endpoints for the allowlist Googlebot, Meta-ExternalAgent, GPTBot, ClaudeBot, Bingbot (fixed from weeks 1-13). Values are percent shares of Cloudflare-identified AI-bot requests, not volumes.*

| Endpoint | Value |
| --- | --- |
| Mean coverage, weeks 1-13 | 83.0037 |
| Mean coverage, weeks 14-51 | 67.3315 |
| Long tail, week 1 (2025-12-22) | 14.1657 |
| Long tail, week 46 (2026-11-02, peak) | 42.8976 |
| Long tail, week 51 (2026-12-07) | 33.3884 |
| Change points, weeks 14-51 long tail | week 19 (2026-04-27), week 33 (2026-08-03), week 39 (2026-09-14) |
| Theil-Sen slope, weeks 14-51 long tail | 0.4851 per week (95% 0.3390 to 0.6048) |

Weekly shares are autocorrelated, so the Kendall p-value printed in findings.md is nominal. The long tail is declared, named bots, not undeclared or impersonating traffic.

## v3 sealed endpoints

*Table 4: Sealed v3 endpoints ([results/v3/sealed/findings.md](results/v3/sealed/findings.md)). Continuity and overlap are byte-level checks; the backtest is retrospective and exploratory; the operator test is exploratory with nominal correlations.*

| Endpoint | Value |
| --- | --- |
| v2 continuity | all 5 committed v2 sealed outputs re-derived byte-for-byte identical |
| Retrieval overlap | 2754 of 2754 (week, agent) pairs identical with the v2 stored input; 0 changed weeks |
| Drift backtest (5.0 pp, boundaries after weeks 13/26/39) | TRIP at all three boundaries: Q2 drop 9.9972, Q3 5.4858, Q4 6.5420 pp |
| Quarter means (Q1-Q4) | 83.0037, 73.0065, 67.5207, 60.9787; total drift 22.0250 pp |
| Change points (v3 long tail) | week 19 (2026-04-27, no event), week 33 (2026-08-03, no event), week 39 (2026-09-14, aligns descriptively with the 2026-09-15 mixed-use defaults) |
| ClaudeBot (exploratory) | mean 11.6826 in-sample, 12.9356 out-of-sample, delta +1.2530 |
| Claude-SearchBot (exploratory) | mean 0.6970 in-sample, 2.5267 out-of-sample, delta +1.8297 |
| Pair total (exploratory) | 12.3796 in-sample, 15.4623 out-of-sample: the operator total grew, so pure composition churn within a stable share is not supported |

Reading: drift is not a one-quarter event; coverage fell in every quarter against a re-baselined reference, and two of three change points align with no frozen policy event.

## v4 sealed endpoints

*Table 5: Sealed v4 endpoints ([results/v4/sealed/findings.md](results/v4/sealed/findings.md)). Continuity is a byte-level check; the confirmatory layer reuses the v2 protocol on the Radar catalog corpus; drift endpoints are exploratory.*

| Endpoint | Value |
| --- | --- |
| v2 and v3 continuity | all 5 committed v2 sealed outputs and all 3 committed v3 sealed outputs re-derived byte-for-byte identical |
| Primary, identity_stripped (confirmatory) | ARI 0.0156, permutation p 0.1116, Holm p 0.1576: retain H0 (127 records, 922 patterned) |
| Primary, names_included (confirmatory) | ARI 0.0243, permutation p 0.0788, Holm p 0.1576: retain H0 |
| Template collisions | 8 colliding unique token sets covering 17 of 922 patterned records (913 unique token sets); largest collision 3 records |
| ai-robots.txt arm (descriptive) | 216 records, 6 operators eligible at min class size 3, 0 matched to catalog bots by UA token overlap |
| Top-5 concentration drift (exploratory, 5.0 pp) | USER_AGENT total 19.9585 pp (TRIP, TRIP, TRIP); BOT_OPERATOR 5.2192 pp (TRIP, HOLD, HOLD; VERIFIED variant identical); CRAWL_PURPOSE 0.0000 pp |
| BotBase metadata (descriptive) | 2234 bots; accessLevel DIRECT 1807 / INTERMEDIARY 427; contentUse reference 1030 / immediate 806 / full 318 / null 80; 312 bots with multiple categories |

Reading: on the larger catalog corpus the v2 protocol no longer rejects H0, so the v2 above-chance agreement does not scale to 2234 catalog records under the same parameters; the exploratory drift finding extends from user-agent to operator level (both trip the 5.0 pp threshold) but not to crawl-purpose mix (flat at 100 percent top-5 concentration, a degenerate series).

## Figures

![Histogram per arm of the 10000 permutation-null ARIs with the observed Ward ARI and the null 95th percentile marked](figures/v2/fig1-primary-ari-null.png)

*Figure 1: Primary Ward ARI against the shared permutation null, per arm. The observed ARIs (0.1845, 0.1415) lie beyond the null 95th percentiles (0.0765, 0.0708).*

![Weekly Radar allowlist coverage over 51 weeks, in-sample weeks 1-13 shaded, with change points on weeks 14-51 marked as dashed lines](figures/v2/fig2-radar-allowlist-coverage.png)

*Figure 2: Radar allowlist coverage, in-sample weeks 1-13 shaded versus out-of-sample weeks 14-51, with change points as dashed lines. The y-axis unit is percent of Cloudflare-identified AI-bot requests.*

![Two-dimensional PCA of each arm, points colored by Ward cluster at k = 7 and shaped by operator](figures/v2/fig3-pca-ward-clusters.png)

*Figure 3: 2-D PCA per arm, colored by Ward cluster at k = 7, operator as marker shape. Records with identical token bags overplot: the identity_stripped panel shows about 14 positions for 36 records, a stacked marker shows only the last-drawn operator, and cluster colors are not comparable across panels.*

![Weekly top-5 concentration per series with quarter boundaries and drift trips marked](figures/v4/fig1-top5-concentration-drift.png)

*Figure 4: sealed v4 top-5 concentration per series (USER_AGENT, BOT_OPERATOR with its VERIFIED variant, CRAWL_PURPOSE) over the frozen 51-week window, with quarter boundaries and 5.0 pp drift trips marked. USER_AGENT trips in all three out-of-sample quarters; CRAWL_PURPOSE is degenerate at 100 percent.*

![Weekly Radar allowlist coverage over 51 weeks with quarter boundaries, drift trips, and change points marked](figures/v3/fig1-radar-coverage-backtest.png)

*Figure 4: v3 Radar allowlist coverage with 13-week quarter boundaries (dotted), drift trips at weeks 14, 27, and 40 (red), and change points at weeks 19, 33, and 39 (orange dashed). Generated by the sealed v3 run; re-derived byte-for-byte in CI.*

## Interpretation

Sealed numbers are quoted from [results/v2/sealed/findings.md](results/v2/sealed/findings.md). Statements marked exploratory come from post-hoc diagnostics on the committed inputs after the seal; they explain the sealed numbers and carry no inference.

Operator recovery. Both primary Ward ARIs exceed the permutation null (identity_stripped 0.1845, Holm p 0.0020; names_included 0.1415, Holm p 0.0047), but both are low in absolute terms: agreement is above chance, not recovery of operators. Exploratory: the identity_stripped arm holds 14 distinct bags for 36 records; one bag is shared by 11 records from OpenAI, Moonshot AI, Mistral, and Anthropic, and 8 records (Amazon 5, Google 3) reduce to the empty sentinel. Its clusters track user-agent templates, not operators. These duplicates make the silhouette rise mechanically with k, so k* = 12 is an artifact, not a count of consumers. The arm ordering is Ward-specific: k-means at k = 7 gives 0.1845 and 0.1819. Figure 3 overplots duplicate records.

Allowlist coverage. Mean coverage fell from 83.0037 (weeks 1-13) to 67.3315 (weeks 14-51). Values are shares of the AI-bot requests Cloudflare identifies, not volumes, and the series was viewed during design. Exploratory: Googlebot accounts for 10.30 of the 15.67-point drop and GPTBot for 4.16; Applebot, ShapBot, Bytespider, and Claude-SearchBot gained most. The five allowlisted agents remain the top five out of sample, and the long tail holds declared, named agents, not undeclared ones.

Not evaluable in v2: header-presence, request-cadence, signature-conflict, and impersonation endpoints, because neither corpus holds per-agent or per-request header data.

## Phases

*Table 5: Phases of the exhibit.*

| Phase | Question | Status | Record |
| --- | --- | --- | --- |
| v1 sealed run | Does pinned clustering of v1 records agree with operator labels beyond chance? | complete, superseded | [results/findings.md](results/findings.md) |
| v1 audit (#7) | Does the v1 sealed run follow its own protocol? | complete, 16 deviations | [DEVIATIONS.md](DEVIATIONS.md) |
| v2 protocol and frozen inputs (#8) | Are the v2 protocol, inputs, and label-free pilot frozen? | complete | [METHODOLOGY-v2.md](METHODOLOGY-v2.md), [data/v2/](data/v2/), [results/v2/pilot/](results/v2/pilot/) |
| v2 pre-registration (#9) | Are the v2 analysis script and parameters sealed before the run? | complete, tag `prereg-v2` | [seal/v2/seal.json](seal/v2/seal.json) |
| v2 sealed run | What do the sealed v2 endpoints read? | complete, CI run 50710927060 | [results/v2/sealed/](results/v2/sealed/), [figures/v2/](figures/v2/) |
| v2 results | Are the sealed outputs committed and re-derived byte-for-byte? | complete | [results/v2/sealed/](results/v2/sealed/), [figures/v2/](figures/v2/) |
| v3 protocol (#v3) | Is the v3 protocol frozen before any new data fetch? | complete | [PROTOCOL_v3.md](PROTOCOL_v3.md) |
| v3 retrieval | Is the fresh Radar retrieval pinned by fetch commit and API meta? | complete, fetch commit `70dcae1a45a52ac2be09ac840003a7324aa5a382` | [data/v3/](data/v3/) |
| v3 pre-registration | Is the v3 analysis sealed before the run? | complete | [seal/v3/seal.json](seal/v3/seal.json) |
| v3 sealed run | Do the drift backtest, change-point dating, and operator-vs-category tests read? | complete, CI run 50839734067 | [results/v3/sealed/](results/v3/sealed/), [figures/v3/](figures/v3/) |

| v4 protocol (#v4) | Is the v4 protocol frozen before any new data fetch? | complete | [PROTOCOL_v4.md](PROTOCOL_v4.md) |
| v4 retrieval | Is the catalog, timeseries, and ai-robots.txt retrieval pinned? | complete, fetch commit `23f3bf019c784321b4ca56c9ba029a23677218b7` | [data/v4/](data/v4/) |
| v4 pre-registration | Is the v4 analysis sealed before the run? | complete, tag `prereg-v4` | [seal/v4/seal.json](seal/v4/seal.json) |
| v4 sealed run | Does the confirmatory replication, drift panel, and v2/v3 continuity read? | complete, CI run 50892459091 | [results/v4/sealed/](results/v4/sealed/), [figures/v4/](figures/v4/) |

## Repository Layout

- [METHODOLOGY-v2.md](METHODOLOGY-v2.md) and [seal/v2/seal.json](seal/v2/seal.json) - the v2 protocol and its seal (sha256 of protocol, inputs, pilot, `scripts/v2/`, `pyproject.toml`, `uv.lock`, and the sealed-run workflow)
- [scripts/v2/](scripts/v2/) - v2 ingest, features, pilot, sealed analysis, and seal tool
- [data/v2/](data/v2/) - frozen v2 inputs and pins
- [results/v2/sealed/](results/v2/sealed/) and [figures/v2/](figures/v2/) - v2 sealed outputs, written only by the CI sealed run
- [tests/](tests/) - v2 unit tests
- [DEVIATIONS.md](DEVIATIONS.md) and [integrity/v1.sha256](integrity/v1.sha256) - v1 audit log and integrity manifest
- [PROTOCOL_v3.md](PROTOCOL_v3.md) and [seal/v3/seal.json](seal/v3/seal.json) - the v3 protocol and its seal (sha256 of protocol, v2 and v3 inputs, committed v2 sealed outputs, `scripts/v2/` and `scripts/v3/`, `pyproject.toml`, `uv.lock`, and the sealed-run workflow)
- [scripts/v3/](scripts/v3/) - v3 retrieval, sealed analysis (drift backtest, change-point dating, operator-vs-category test, v2 continuity re-derivation), and seal tool
- [data/v3/](data/v3/) - fresh Radar retrieval and pins (fetch commit and response meta recorded)
- [results/v3/sealed/](results/v3/sealed/) and [figures/v3/](figures/v3/) - v3 sealed outputs, written only by the CI sealed run and re-derived byte-for-byte by the CI v3 Re-derivation job

- [PROTOCOL_v4.md](PROTOCOL_v4.md) and `seal/v4/seal.json` (written at freeze time) - the v4 protocol and its seal (sha256 of protocol, v2/v3/v4 inputs, the committed v2 and v3 sealed outputs, `scripts/v2/`, `scripts/v3/`, `scripts/v4/`, `pyproject.toml`, `uv.lock`, and the sealed-run workflow)
- `scripts/v4/` - v4 fetch (catalog dump, timeseries trees, ai-robots.txt pin), sealed analysis (confirmatory Track A clustering, exploratory drift, v2+v3 continuity re-derivation), and seal tool
- `data/v4/`, `results/v4/sealed/`, `figures/v4/` - v4 frozen inputs, sealed outputs, and figures (written only by the CI sealed run at freeze time)

## Reproduction

1. Install [uv](https://docs.astral.sh/uv/), clone this repository on `main`, install the locked environment, and verify the seal and the v1 integrity manifest:

   ```bash
   uv sync --locked
   uv run --locked python -m scripts.v2.seal --verify
   shasum -a 256 -c integrity/v1.sha256
   ```

2. Run the synthetic self-test and unit tests (no agreement number on real labels):

   ```bash
   uv run --locked python -m scripts.v2.analyze --synthetic-selftest
   uv run --locked pytest -q
   ```

3. The sealed run is authoritative only on linux aarch64 with Python 3.13, through the [sealed-run-v2 workflow](.github/workflows/sealed-run-v2.yml). On every code change the CI v2 Re-derivation job (`ubuntu-26.04-arm`) runs `python -m scripts.v2.analyze --sealed-run` into a temporary directory and diffs it byte-for-byte against [results/v2/sealed/](results/v2/sealed/) and [figures/v2/](figures/v2/).

4. For v3, verify both seals and run the v3 synthetic self-test (no real data is analysed locally):

   ```bash
   uv run --locked python -m scripts.v3.seal --verify
   uv run --locked python -m scripts.v3.fetch --verify
   uv run --locked python -m scripts.v3.analyze --synthetic-selftest
   ```

   The v3 sealed run (`python -m scripts.v3.analyze --sealed-run`) is CI-only: it re-derives the v2 sealed outputs byte-for-byte, backtests the 5.0 pp drift rule at every 13-week boundary, dates the change points against the 2026-07-01 and 2026-09-15 policy events, and runs the exploratory ClaudeBot vs Claude-SearchBot operator-vs-category test.

5. For v4 (after freeze), verify all three seals and run the v4 synthetic self-test (no real data is analysed locally):

   ```bash
   uv run --locked python -m scripts.v4.seal --verify
   uv run --locked python -m scripts.v4.fetch --verify
   uv run --locked python -m scripts.v4.analyze --synthetic-selftest
   ```

   The v4 sealed run (`python -m scripts.v4.analyze --sealed-run`) is CI-only: it verifies `seal/v4/seal.json`, re-derives the v2 and v3 sealed outputs byte-for-byte, runs the confirmatory Track A clustering of the catalog corpus plus the ai-robots.txt arm, and reports the exploratory drift and metadata endpoints.

## History

v1 (protocol [METHODOLOGY.md](METHODOLOGY.md), seal [seal/seal.json](seal/seal.json), outputs [results/findings.md](results/findings.md) and [results/sealed-endpoints.json](results/sealed-endpoints.json), figures in [figures/](figures/)) reported weak Mintlify operator structure and a Radar long-tail share. Its post-seal audit found, among 16 deviations, that the allowlist contradicts its declared rule (D1), the Radar ARI is not evaluable (D2), the header bits are a substring heuristic (D3), and the Mintlify primary is platform-dependent (D16). The v1 files stay unchanged and CI verifies them; v1 is not evidence for operator-recovery or allowlist-staleness claims.

## Citing This Work

If you cite this work, see [CITATION.cff](CITATION.cff) or:

Clouatre, Hugues. *Agent Traffic Clustering Exhibit*. Apache-2.0. Dataset, https://github.com/clouatre-labs/agent-traffic-clustering-exhibit. Archived on Zenodo; the concept DOI [10.5281/zenodo.25487120](https://doi.org/10.5281/zenodo.25487120) cites all versions.

The practitioner-facing companion post is published at <https://clouatre.ca/posts/clustering-the-crawlers/> and is recorded in the Zenodo metadata as an `isSupplementedBy` related identifier.
