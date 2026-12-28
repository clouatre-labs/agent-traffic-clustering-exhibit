# Deviations

Disclosure log for the v1 sealed run. A post-seal audit compared the protocol ([METHODOLOGY.md](METHODOLOGY.md), [seal/seal.json](seal/seal.json), [DATA_DICTIONARY.md](DATA_DICTIONARY.md)) with what the committed code and artifacts actually do.

**Status:** the v1 sealed result is retained unchanged. Every file under `seal/`, `results/`, and `figures/` is byte-identical to the sealed commit and is checked in CI against [integrity/v1.sha256](integrity/v1.sha256). For interpretation, v1 is superseded by a forthcoming v2 pre-registration, which lands as a new seal file before any v2 fit. Nothing in this file changes a sealed number; the diagnostics below are labeled deviation diagnostics, not endpoints.

## Deviation table

*Table 1: v1 audit deviations. Evidence cites the file, field, or command that shows each one; impact states the effect on the v1 claim.*

| ID | Protocol item | Protocol said | What was done | Evidence | Impact |
| --- | --- | --- | --- | --- | --- |
| D1 | Co-primary allowlist | `allowlist_source`: "top-5 by request share in seal/artifacts/radar_summary.json" | Sealed list is Googlebot, Bingbot, ClaudeBot, GPTBot, Meta-ExternalAgent; the declared rule gives Googlebot, ClaudeBot, Bingbot, GPTBot, ShapBot (ShapBot 8.461578 outranks Meta-ExternalAgent 7.781257) | `seal/seal.json`; `result.summary_0` in `seal/artifacts/radar_summary.json`; `uv run python scripts/diagnostics/v1_declared_allowlist.py` (output below) | High. Weekly outside share falls under the sealed list (0.3591, 0.3437, 0.3334, 0.3373) but rises under the declared rule (0.3312, 0.3385, 0.3371, 0.3408); the trend direction depends on the discrepancy, so v1 supports no direction claim |
| D2 | Radar primary endpoint (ARI) | ARI against known-operator labels vs a 10,000-permutation null | `operator_label` is the user-agent string, so 9 records carry 9 singleton labels; all 36 pairwise distances equal sqrt(2). The summary call sends `limit=50`, but the API parameter is `limitPerGroup`, so only the default top 9 plus `other` came back | `build_radar_records` and `fetch_radar` in `scripts/ingest.py`; `results/raw/radar_records.json` | High. With all-singleton labels ARI == 0 for any clustering and every permuted ARI is 0, so p = 1 by construction. The Radar ARI rows are not evaluable; they are not evidence of no agreement |
| D3 | Header-presence bits | Bits come from `data/headers.json` cross-referenced with `data/agents.json` (DATA_DICTIONARY) | Bits are a substring heuristic over the serialized agent JSON; `headers.json` is a 10-entry generic glossary with no per-agent header data and is never fetched or pinned. `accept_language`, `accept_encoding`, `connection` are false for 98/98; `accept` is true for 1/98; `vendor_identifying` is true for 11/98, 4 of them spurious matches; 87/98 rows are all-zero | `build_mintlify_records` in `scripts/ingest.py`; `mintlify/agent-traffic` `data/headers.json` at `ee1bc00` | High. The primary space is effectively token-bag only; no header-signature finding is supported, and Figure 3 describes the heuristic, not observed headers |
| D4 | User-agent token bag | Lowercase alphanumeric tokens with versions masked to `<V>` (DATA_DICTIONARY) | 69/98 Mintlify bags contain an operator-name token (for example `google`, `amazon`); regex-literalized `userAgents` patterns leave artifact tokens such as `bgptbot/`, `version>`, and `claude-code/<`; 3 bags fall back to the agent id | `build_mintlify_records` in `scripts/ingest.py`; `results/raw/mintlify_records.json` | Medium. Token agreement with operator labels is partly tautological (operator names leak into features), so any agreement overstates structure beyond declared names |
| D5 | Mintlify label validity and effect size | ARI vs operator labels, read at alpha = 0.05 | 98 records carry 54 operator labels, 38 of them singletons, plus a 7-agent `Various` pseudo-operator. Sealed ARI is 0.0397 (k-means) and 0.0449 (Ward); silhouette peaks at 0.105, with k*=5 ahead of k=3 by 0.0005 | `results/sealed-endpoints.json`; operator histogram of `results/raw/mintlify_records.json` | Medium. Both ARIs are significant and survive Bonferroni over 6 tests on macOS (0.0078, 0.0012), but sit far below the 0.65 "poor recovery" threshold of Steinley (2004). Read as statistically detectable, very weak agreement; not operator recovery. The best-of-3 family selection was not disclosed |
| D6 | Co-primary computation | "Fraction of request volume (Radar weights) ... per Radar week"; descriptive change-point | Artifact normalization is `PERCENTAGE`, so each weekly value is an unweighted sum of hourly shares, not volume-weighted. The 28-day window (2026-11-22T23:00Z onward, 664 hourly points) yields 4 weeks, the last of 160 h. The allowlist comes from the same window (in-sample). The "change point" is the largest absolute of 3 week-over-week deltas; the denominator is AI-bot traffic only | `result.meta` in `seal/artifacts/radar_timeseries.json`; `co_primary` in `scripts/analyze.py` | High. Descriptive only. An in-sample allowlist over 4 weeks cannot measure staleness, trend, or a change point |
| D7 | Artifact pinning | Both artifacts sha256-pinned in `seal/pins.json` before records are derived | `radar_timeseries.json`, the sole co-primary input, has no pin; the timeseries call's `limit=15` was also ignored (10 series including `other`). `pins.json` lacks the `allowlist` field DATA_DICTIONARY lists. `--sealed-run` verifies no pin at runtime | `seal/pins.json`; sha256 of `seal/artifacts/radar_timeseries.json` is `c78ac64c944aa8ea9c937310ecbd5cd4e126566af0411f06ebb6be16ac31c6ff` | Medium. Co-primary input integrity rests on git history and, from this change on, on `integrity/v1.sha256`, not on a pre-seal pin |
| D8 | Planned endpoints | The pre-seal design brief listed operator-count-k sensitivity, a per-cluster impersonation-candidate table, a designated best-agreement family, and a first-party clouatre.ca traffic slice | None was implemented or reported; METHODOLOGY.md omits them | `run_sealed` in `scripts/analyze.py`; `results/findings.md` | High. Sensitivity and impersonation questions were never tested. No impersonation finding exists; a conflict rule would need per-request headers, which neither corpus has |
| D9 | Seal and pilot ordering | Green pilot committed before the seal; seal committed before the sealed fit | Seal, pilot, raw records, results, and figures land in one squash commit (`f88519e`). On the PR branch the seal commit (`ef63304`) precedes the pilot commit (`1f1b4bc`); branch commits were authored within 1 s (batch-constructed); the first CI run (`c4f75dc`) was red (`IsADirectoryError` in `validate_schema.py`, fixed in `5aeb151`). The Radar pilot is the full corpus (same sha256 as raw) | `git log` of the PR branch; GitHub Actions run history; `results/pilot/radar_records.json` | Medium. Seal-before-fit is unverifiable: the seal reached GitHub about 9.5 min before results, which does not exclude an earlier local fit. Pilot-before-seal was not met |
| D10 | Radar access | Radar described as a public, rate-limited service | Unauthenticated requests return HTTP 400 (code 9106); a Cloudflare API token is required. `summary/user_agent` is deprecated in favour of `summary/{dimension}` | `curl` without a token; Cloudflare Radar API docs | Low. Reproduction from the stored artifacts needs no token; a fresh fetch does |
| D11 | Radar k selection and DBSCAN | Silhouette argmax over k = 2..12; DBSCAN `eps` from pilot quantiles | `choose_k` stops at k >= n, so the Radar curve covers 2..8; silhouette is 0.0 at every k and k*=2 is a tie-break; `eps` 1.414214 exceeds sqrt(2), so DBSCAN returns one cluster of 9. The secondary space reuses primary k and `eps` | `choose_k` and `run_sealed` in `scripts/analyze.py`; `radar.silhouette_curve` in `results/sealed-endpoints.json` | Medium. Radar structure rows are arbitrary; the sensitivity variant is uninformative |
| D12 | CI verification | Sealed outputs re-derive from committed records | CI re-ran `--sealed-run` without comparing outputs to the committed files, used tag-pinned actions and `ubuntu-latest` | `.github/workflows/ci.yml` before this change | Low. Fixed here: SHA-pinned actions, `ubuntu-26.04-arm`, `sha256sum -c integrity/v1.sha256`, and an informational Linux re-derivation artifact (D16) |
| D13 | Reproduction instructions | "Nothing live is needed to reproduce" | README pinned `ff65f1b`, which predates the figure-code change in `200243c`, and step 2 ran online `ingest.py`, which needs a token and overwrites `seal/artifacts/`, `seal/pins.json`, and `results/raw/` with a new window | README before this change | Low. Fixed in README: offline ingest only, `200243c`, `uv sync --locked` |
| D14 | Findings links | Figures and METHODOLOGY linked from findings | `results/findings.md` links `METHODOLOGY.md` and `figures/*.png` relative to `results/`, so the links and images are broken | `results/findings.md` lines 11, 55, 59, 63 | Low. Left as is: regenerating findings.md would change sealed bytes. Use the README figures and links |
| D15 | Dependency pinning | Byte-identical re-derivation from pinned code | `uv.lock` was gitignored; only scikit-learn and matplotlib were pinned, leaving numpy, scipy, pillow, and Python free | `.gitignore` and `pyproject.toml` before this change | Medium. Fixed here: `uv.lock` committed as resolved (CPython 3.13: numpy 2.5.5, scipy 1.18.1) |
| D16 | Platform invariance of the primary | Sealed outputs re-derive exactly | The committed outputs come from macOS (uv 0.14.0, CPython 3.13.18, numpy 2.5.5, scipy 1.18.1, scikit-learn 1.7.2, matplotlib 3.10.8). Linux arm64 with the same lockfile and versions gives a different primary | Command and values below; CI artifact `v1-linux-rederivation` | High. The v1 primary is platform-dependent: the near-tied silhouette argmax flips k* and both significant ARIs change |

## D1 diagnostic output

`uv run python scripts/diagnostics/v1_declared_allowlist.py` reads `seal/seal.json`, `seal/artifacts/radar_summary.json`, and `seal/artifacts/radar_timeseries.json`, applies the same weekly aggregation as `co_primary`, and writes nothing:

```text
sealed allowlist:   Googlebot, Bingbot, ClaudeBot, GPTBot, Meta-ExternalAgent
declared-rule top5: Googlebot, ClaudeBot, Bingbot, GPTBot, ShapBot
week_start  sealed_outside  declared_rule_outside
2026-11-22  0.3591          0.3312
2026-11-29  0.3437          0.3385
2026-12-06  0.3334          0.3371
2026-12-13  0.3373          0.3408
```

## D16 Linux arm64 re-derivation

Run on 2026-12-20 in a scratch copy (`git archive 200243c` plus the committed `uv.lock`), never in the repository tree, with image digest `sha256:3da2f1d8000bcd8aedc28ef09c8c19f2c792f405fa6b01b242dc58030fb4a233`:

```bash
podman run --rm --platform linux/arm64 -v "$SCRATCH:/work" -w /work \
  docker.io/library/python:3.13-bookworm \
  sh -c 'pip install -q uv==0.14.0 && uv sync --locked -q && uv run python scripts/analyze.py --sealed-run'
```

The container reported aarch64, CPython 3.13.18, numpy 2.5.5, scipy 1.18.1, scikit-learn 1.7.2, matplotlib 3.10.8. All five regenerated outputs (`sealed-endpoints.json`, `findings.md`, three figures) differ from the committed sha256.

*Table 2: v1 Mintlify primary by platform, copied from `results/sealed-endpoints.json` (macOS) and the Linux run's regenerated file.*

| Endpoint | macOS (committed) | Linux arm64 |
| --- | --- | --- |
| k* (silhouette at k=3 / k=5) | 5 (0.1044 / 0.1049) | 3 (0.1044 / 0.0719) |
| ARI k-means | 0.0397, p=0.0013 | 0.0170, p=0.0188 |
| ARI Ward | 0.0449, p=0.0002 | 0.0175, p=0.0206 |
| ARI DBSCAN | 0.0007, p=0.4592 | 0.0007, p=0.4592 |

Radar rows and the co-primary series are identical on both platforms. The Linux k-means and Ward p-values are below 0.05 but not after Bonferroni over 6 tests (0.113, 0.124). An independent audit run observed the same Linux values with 1 and 4 OpenMP/OpenBLAS threads, which points to platform numerics (BLAS and float ordering), not threading. CI uploads the Linux re-derivation on every non-docs run as the artifact `v1-linux-rederivation` (`continue-on-error`, never a required failure).

## What still holds

- Every sealed number re-derives byte-identically on macOS from the committed records, artifacts, and script with the committed lockfile.
- The Mintlify artifact matches upstream `mintlify/agent-traffic` at `ee1bc00` byte for byte, and both pinned artifacts match `seal/pins.json`.
- On macOS, Mintlify k-means and Ward agreement with operator labels exceeds the 10,000-permutation null (D5, D16 for the platform caveat); DBSCAN does not.
- Clustering structure in the pinned Mintlify space is weak: silhouette at most 0.105 across k = 2..12.
- Over the pinned 28-day window, roughly a third (0.33 to 0.36 weekly) of Radar AI-bot hourly-share mass falls outside the sealed 5-agent allowlist, read descriptively with the D1 and D6 caveats.

## Blog-facing consequences

- No claim that clustering recovers or separates operator structure: Mintlify agreement is very weak and platform-dependent (D5, D16), and the Radar ARI is not evaluable (D2).
- No claim that a top-5 allowlist covers a shrinking fraction of traffic: the direction flips with the declared rule, and an in-sample 4-week window supports no trend (D1, D6).
- No claim of growth in undeclared or impersonating agents from v1: the long tail consists of named, declared bots plus `other`, and no impersonation output exists (D3, D8).
- No header-signature finding (D3).


## v4 pre-registration disclosures

Pre-seal protocol notes, disclosed before the v4 fetch and before `seal/v4/seal.json` exists, per the frozen [PROTOCOL_v4.md](PROTOCOL_v4.md); unlike the v1 post-seal audit deviations above, none of these post-dates a sealed run and none changes a sealed number.

- **Deprecated lowercase user_agent path replaced.** v2 and v3 pinned the deprecated `/radar/ai/bots/timeseries_groups/user_agent` path for byte-level comparability. v4 switches to the capitalized `USER_AGENT` dimension path (`/radar/ai/bots/timeseries_groups/USER_AGENT`) to be deprecation-safe; the old path still works today but is never sent by v4.
- **Radar catalog: undocumented filter params silently ignored; documented filters work but are not used.** Query params named after response-body fields (`categories`, `accessLevel`, `contentUse`, `operator`, `name`, `slug`, `userAgentPatterns`, plus the deprecated `category`/`kind`) are accepted with HTTP 200 and silently ignored (live-verified); they are response fields to parse, not documented filters. The documented query filters (`botCategory`, `botOperator`, `botVerificationStatus`, with `limit`, `offset`, `format`) do work (live-verified: `botOperator=OpenAI` returns only OpenAI-operated bots). v4 still sends none of them and fetches one `limit=5000` dump, filtering client-side: a single verbatim dump gives a complete, sha256-pinnable snapshot, and `offset=2234` returns an empty page, proving no silent truncation.
- **CRAWL_PURPOSE rejects limitPerGroup.** The frozen retrieval spec lists `limitPerGroup=100` for every timeseries request, but the Radar API rejects that param for the CRAWL_PURPOSE dimension (HTTP 400, code 2001: "limit_per_group is incompatible with AIBotsGroupingDimensions.CRAWL_PURPOSE"), live-verified at fetch time. The fetch sends the frozen params to every endpoint except CRAWL_PURPOSE, which omits `limitPerGroup` only; every other frozen param is unchanged, and each stored document records its exact request params. PROTOCOL_v4.md itself is untouched: the frozen window, granularity, normalization, and endpoint set all hold.
- **One pre-run seal rebuild.** The first Sealed Run v4 dispatch (CI run 50891526781) failed before producing any sealed output: `robots.json` is a JSON object keyed by bot name, and the ai-robots arm iterated its keys instead of its entries. The one-line load fix plus a regression test against the committed snapshot landed before any v4 sealed result existed, so `seal/v4/seal.json` was rebuilt exactly once to pin the corrected `scripts/v4/`; no frozen parameter changed and no sealed artifact was ever written.
- **Version-string drift deferred.** `pyproject.toml` still reads version 0.1.0 while `CITATION.cff` reads 0.2.0; bumping it would invalidate both `seal/v2/seal.json` and `seal/v3/seal.json`, which pin `pyproject.toml` by sha256. The bump is deferred to the v0.3.0 release, whose seal will pin the updated file.

## v4 post-seal disclosures

Found after the v4 sealed run (CI run 50892459091). No sealed file or sealed number changes.

- **Week filter wording differs from the code.** Section 2 of [PROTOCOL_v4.md](PROTOCOL_v4.md) says the 51-week filter drops any bucket that ends after `dateEnd` (bucket end = ts + 7d), the rule of `scripts.v2.ingest.load_radar_weeks`. `scripts/v4/fetch.py` (`filter_weeks`) instead drops buckets that start after `dateEnd`. With the frozen `dateEnd=2026-12-07T00:00:00Z`, the written rule would keep 50 weeks and contradict the protocol's own "exactly 51 weeks"; the code keeps 51, 2025-12-22 through 2026-12-07. The kept weeks are complete: the last one ended on 2026-12-14, before the 2026-12-21 retrieval, and all 51 weeks of the v4 USER_AGENT series equal the v3 series for all 54 agents. All five v4 timeseries responses hold exactly 51 timestamps, so the filter removed nothing.
