# Scripts

Install dependencies with `python -m pip install -r requirements.txt`. Run `run_return_curve_similarity.py` from the repository root:

```bash
python scripts/run_return_curve_similarity.py \
  --curves /path/to/train_returns.parquet \
  --manifest /path/to/factors.json \
  --threshold 0.90 \
  --min-train-days 20 \
  --output-dir /path/to/output \
  --train-start 2020-01-01 \
  --train-end 2023-12-31
```

The command writes a registered ranked factor set together with cluster assignments, method metadata, method-specific arrays and audit receipts. The command writes cluster membership and exclusion tables together with a Train correlation matrix. Outputs belong outside the repository or under an ignored output directory.
