# Return-curve similarity algorithm notes

## Input and time semantics

The manifest freezes factor IDs. Panel mode requires stock-level factor columns and forward returns with horizon ends. A finite forward return is eligible only when `formation_date < return_end_date <= train_end`; each date must use one comparable mature horizon. Curve mode accepts `portfolio_return` or `layer_spread`; when horizon ends exist, realized same-day observations are allowed.

## Panel-to-curve transformation

For each date and factor, retain stocks with finite signal and return. If count and variance checks pass:

```text
z = (signal - mean(signal)) / std(signal, ddof=0)
m = max(1, floor(n * tail_fraction))
portfolio_return = mean(return of top m) - mean(return of bottom m)
```

Input is sorted by date and ticker before stable ranking, so tied signals resolve deterministically.

## Similarity and threshold clustering

Usable factors require at least `min_train_days`, a complete eligible Train calendar, and non-constant returns. No imputation is performed.

```text
rho(i,j) = signed Pearson(return_i, return_j)
d(i,j) = 1 - rho(i,j)
complete-link cut = 1 - threshold
```

Exact duplicate correlations are snapped to one within floating-point tolerance. Signed—not absolute—correlation preserves economically opposite directions.

## Representative and failure policy

Quality is the cross-sectional percentile of Train `mean(return)/std(return, ddof=1)`. Centrality ranks negative mean within-cluster distance. The real representative maximizes `.80 quality + .20 centrality`.

No usable curves produces `factor_audit.csv` and a failed `audit_receipt.json` before exiting. Normal runs retain failed/excluded reasons, cluster membership, correlation matrices, portfolio returns, linkage, parameters, and hashes.

## Complexity and implementation

Curve correlation costs `O(N²T)`, the distance matrix uses `O(N²)`, and complete linkage is quadratic-scale in N.

| File | Responsibility |
|---|---|
| `scripts/run_return_curve_similarity.py` | CLI entrypoint |
| `scripts/return_similarity.py` | Maturity checks, curve construction, clustering, audits |
| `scripts/curve_runtime.py` | Shared representatives and output emission |
| `scripts/ranked_factor_output.py` | QuantSkills envelope |
