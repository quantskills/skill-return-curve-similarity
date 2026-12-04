# Return-Curve Similarity Selection

[Simplified Chinese](README.md) | English

`skill-return-curve-similarity` is an independent QuantSkills Community Project. Remove redundant factors by comparing train-only factor return or evaluation curves and retaining real representatives.

## Scope

- Use when an agent needs to reduce a factor pool using similarity between historical factor curves.
- Do not use this skill for raw-data quality filtering, predictive-model fitting, or OOS-driven threshold selection.
- Valid and OOS or holdout data must follow the freeze and leakage rules in `SKILL.md`.

## Pipeline and two input modes

```mermaid
flowchart LR
 A[Frozen manifest] --> B{Input mode}
 B -->|panel| C[Daily scaling and long-short tail return]
 B -->|curves| D[Read realized portfolio return / spread]
 C --> E[Maturity and complete-calendar audit]
 D --> E
 E --> F[Signed Pearson correlation]
 F --> G[Complete-linkage threshold cut]
 G --> H[Representatives, exclusions, and receipts]
```

| Mode | Required columns | Meaning |
|---|---|---|
| `--panel` | `date,ticker,forward_return,return_end_date` plus manifest factor columns | Build factor portfolio returns from stock cross-sections |
| `--curves` | `date,factor` plus `portfolio_return` or `layer_spread` | Consume precomputed daily curves; `return_end_date` is optional |

`--manifest` is required in both modes. Finite panel forward returns must satisfy `formation_date < return_end_date <= train_end`; mixed mature horizons on one date fail. If curve mode supplies `return_end_date`, already realized same-day returns are allowed: `date <= return_end_date <= train_end`.

## Method

This skill removes redundancy with signed Pearson correlation between Train-period factor portfolio-return curves; it does not use absolute correlation. Two input modes are supported:

- `--panel` builds daily upper-minus-lower tail returns from stock-level factor values and matured forward returns.
- `--curves` reads precomputed `portfolio_return` or `layer_spread` curves.

Panel mode applies daily `ddof=0` z-scores, resolves ties by stable ticker order, and calculates equal-weight tail spreads. A return is eligible only when `return_end_date <= train_end`. After curve audit, the implementation builds `distance = 1 - correlation`, fits complete linkage, and cuts at `correlation >= threshold`, so no cluster count is required.

## Portfolio construction, clustering, and representatives

Panel mode processes each date and factor using eligible stocks: cross-sectional z-score uses `ddof=0`, ticker order stably resolves signal ties, and equal-weight upper and lower `tail_fraction` portfolios form upper-minus-lower return. Too-small or constant cross-sections retain explicit failure reasons.

On complete Train calendars the method computes signed Pearson correlation:

```text
similarity(i,j) = corr(return_i, return_j)
distance(i,j) = 1 - similarity(i,j)
cut_distance = 1 - threshold
```

Complete linkage ensures the most distant same-cluster pair meets the declared threshold. Signed correlation means strongly negative factors are not collapsed merely because absolute correlation is high. Representatives maximize `0.80 × Train mean/std percentile + 0.20 × mean-distance centrality`; factor ID breaks ties.

## Representatives and failure policy

- Curves must cover the complete eligible Train calendar; there is no imputation.
- Strongly negative curves are not grouped merely because absolute correlation is high.
- Each group selects a real factor with `0.80 × Train mean/std percentile + 0.20 × mean-distance centrality`.
- Insufficient, incomplete, and constant curves retain explicit failure reasons.
- When no usable curve remains, the skill writes `factor_audit.csv` and a failure receipt before refusing an empty factor set.

## Parameters and outputs

| Parameter | Meaning |
|---|---|
| `--threshold` | Minimum signed within-group correlation in `(0, 1]` |
| `--min-train-days` | Minimum usable Train days per factor |
| `--min-cross-section` | Minimum usable stocks per day in panel mode |
| `--tail-fraction` | Stock fraction per side in panel mode, in `(0, 0.5]` |
| `--manifest` | Required frozen candidate-factor manifest |

Outputs include `ranked_factor_set.json`, `cluster_members.csv`, `excluded_factors.csv`, `factor_audit.csv`, `train_correlation.npy`, `train_portfolio_returns.npy`, and `audit_receipt.json`.

## Uses and limitations

- Useful for threshold-based redundancy removal without predeclaring cluster count.
- Results depend on return definition, horizon, tail fraction, and Train sample.
- Signed correlation retains oppositely directed factors; absolute-correlation removal requires a different protocol.
- Complete linkage imposes a strict farthest-member relationship within groups.
- In-sample return-curve similarity does not guarantee future performance.

## Research disclosure

- Data source: use only public data, user-provided local data, or material the user has the right to use, and record provenance.
- Assumptions: state time semantics, universe construction, factor direction, missing-value handling, and label availability.
- Parameters: persist thresholds, seeds, split boundaries, preprocessing, and method settings.
- Limitations: disclose sample dependence, instability, approximations, missingness, and untested regimes.
- Risk boundary: all artifacts are for quantitative research and education only.

## Current status

- Catalog: `02.factor-selection`
- Workflow: `factor-screening`
- Validation: `runnable`
- License: `GPL-3.0-only`

The repository contains an execution-tested Python CLI, independent dependencies, a synthetic fixture generator, and pytest smoke tests.

## Runnable implementation

```bash
python -m pip install -r requirements.txt
python scripts/run_return_curve_similarity.py \
  --curves /path/to/train_returns.parquet \
  --manifest /path/to/factors.json \
  --threshold 0.90 \
  --min-train-days 20 \
  --output-dir /path/to/output \
  --train-start 2020-01-01 \
  --train-end 2023-12-31
python -m pytest -q
```

The primary structured output is `ranked_factor_set.json` using the `ranked-factor-set` 1.0.0 profile. Additional artifacts provide method-specific audit evidence.

## Entrypoints

- `SKILL.md`: canonical Skill instructions and QuantSkills frontmatter.
- `references/algorithm.md`: input modes, maturity rules, formulas, complexity, and implementation map.
- `references/protocol.md`: temporal boundary, input audit, and output acceptance contract.
- `references/source_boundary.md`: data, licensing, privacy, and research-risk boundary.

## Disclaimer

This project is for quantitative research and education only. It is not investment advice, a return guarantee, or production approval.
