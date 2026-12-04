"""Deduplicate factors using signed Train-period portfolio return correlation."""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
from threadpoolctl import threadpool_limits

from curve_runtime import (Result, assignments, cli_base, dates, emit, json_file, manifest_names,
                           output_allowed, percentile, read_table, sha256, train_slice)


def checked_train(path, required, args):
    frame = read_table(path)
    missing = set(required) - set(frame.columns)
    if missing:
        raise ValueError(f'Input is missing columns: {sorted(missing)}')
    return train_slice(frame, args.train_start, args.train_end)


def matured(frame, args, value_col, allow_same_day=False):
    end = dates(frame['return_end_date'])
    values = pd.to_numeric(frame[value_col], errors='coerce').to_numpy(float)
    finite = np.isfinite(values)
    bad_order = end.lt(frame['date']) if allow_same_day else end.le(frame['date'])
    if (finite & (end.isna() | bad_order).to_numpy()).any():
        raise ValueError('Finite Train returns require a valid return_end_date on or after the observation date'
                         if allow_same_day else 'Finite Train forward returns require return_end_date after the formation date')
    return end, end.notna() & end.le(pd.Timestamp(args.train_end)) & ~bad_order, values


def panel_curves(path, names, args):
    reserved = {'date', 'ticker', 'forward_return', 'return_end_date'}
    if set(names) & reserved:
        raise ValueError('Factor IDs collide with reserved panel columns')
    frame = checked_train(path, reserved | set(names), args)
    tickers = frame['ticker'].astype('string')
    if tickers.isna().any() or tickers.str.strip().eq('').any():
        raise ValueError('Empty ticker in Train panel')
    frame['ticker'] = tickers
    if frame.duplicated(['date', 'ticker']).any():
        raise ValueError('Duplicate (date, ticker) keys in Train panel')
    end, eligible, values = matured(frame, args, 'forward_return')
    frame = frame.assign(forward_return=np.where(np.isfinite(values), values, np.nan), horizon_end=end)
    mature = frame.loc[eligible].sort_values(['date', 'ticker'])
    if mature.empty:
        raise ValueError('No return horizons end within Train')
    # A stock with a different horizon is not a comparable member of the same portfolio.
    if mature.groupby('date')['horizon_end'].nunique().gt(1).any():
        raise ValueError('Mixed eligible return end dates within a Train panel cross-section')
    records, daily = [], []
    for date, day in mature.groupby('date', sort=True):
        x = day[names].apply(pd.to_numeric, errors='coerce').to_numpy(float)
        y = day['forward_return'].to_numpy(float)
        for j, name in enumerate(names):
            use = np.isfinite(x[:, j]) & np.isfinite(y)
            a, b = x[use, j], y[use]
            portfolio_return = np.nan
            side = 0
            reason = ''
            if len(a) < args.min_cross_section:
                reason = 'insufficient_usable_stocks'
            elif a.std(ddof=0) <= 1e-12:
                reason = 'constant_cross_section'
            else:
                z = (a - a.mean()) / a.std(ddof=0)
                side = max(1, int(np.floor(len(a) * args.tail_fraction)))
                ranked = b[np.argsort(z, kind='stable')]
                portfolio_return = float(ranked[-side:].mean() - ranked[:side].mean())
            records.append(dict(date=date, factor=name, portfolio_return=portfolio_return))
            daily.append(dict(date=str(date.date()), factor=name, mature_horizon_stocks=len(day),
                              usable_stocks=len(a), stocks_per_side=side, reason=reason))
    source_audit = dict(train_panel_rows=len(frame), mature_horizon_rows=len(mature),
                        rows_with_later_horizon=int(end.gt(pd.Timestamp(args.train_end)).sum()))
    return pd.DataFrame(records), {'daily_panel_audit': pd.DataFrame(daily)}, source_audit


def precomputed_curves(path, names, args):
    frame = checked_train(path, ('date', 'factor'), args)
    col = next((col for col in ('portfolio_return', 'layer_spread') if col in frame), None)
    if col is None:
        raise ValueError('Curve table requires portfolio_return or layer_spread')
    factor = frame['factor'].astype('string')
    if factor.isna().any() or factor.str.strip().eq('').any():
        raise ValueError('Empty factor ID in Train curves')
    frame['factor'] = factor
    if frame.duplicated(['date', 'factor']).any():
        raise ValueError('Duplicate (date, factor) keys in Train curves')
    if set(factor) - set(names):
        raise ValueError('Train curve table contains factor IDs outside the frozen manifest')
    has_end = 'return_end_date' in frame
    if has_end:
        end, eligible, values = matured(frame, args, col, allow_same_day=True)
        # Dates whose only entries are immature are not part of the eligible calendar.
        observed = frame.loc[eligible, 'date']
        frame = frame.loc[frame['date'].isin(observed)].assign(
            portfolio_return=pd.Series(np.where(eligible, values, np.nan), index=frame.index))
        beyond = int(end.gt(pd.Timestamp(args.train_end)).sum())
    else:
        frame['portfolio_return'] = pd.to_numeric(frame[col], errors='coerce')
        beyond = None
    if frame.empty:
        raise ValueError('No eligible dates in Train curve input')
    return frame, {}, dict(return_column=col, return_end_date_checked=has_end, rows_with_later_horizon=beyond)


def audit_curves(frame, candidates, min_days):
    calendar = pd.DatetimeIndex(sorted(frame.date.unique()))
    wide = frame.pivot(index='date', columns='factor', values='portfolio_return').reindex(index=calendar, columns=candidates)
    data = wide.to_numpy(float).T
    names, curves, audit = [], [], []
    for name, values in zip(candidates, data):
        n_valid = int(np.isfinite(values).sum())
        reason = ''
        if n_valid == 0:
            reason = 'no_finite_train_returns'
        elif n_valid < min_days:
            reason = 'insufficient_train_days'
        elif n_valid != len(calendar):
            reason = 'incomplete_train_curve'
        elif np.std(values, ddof=1) <= 1e-12:
            reason = 'constant_train_curve'
        else:
            names.append(name)
            curves.append(values)
        audit.append(dict(factor=name, valid_days=n_valid, train_days=len(calendar),
                          coverage=n_valid / len(calendar), reason=reason))
    return calendar, names, np.asarray(curves), audit


def pair_summary(corr, threshold):
    pairs = corr[np.triu_indices(len(corr), k=1)]
    return dict(pair_count=len(pairs), mean_signed_correlation=float(pairs.mean()) if len(pairs) else None,
                mean_absolute_correlation=float(np.abs(pairs).mean()) if len(pairs) else None,
                max_signed_correlation=float(pairs.max()) if len(pairs) else None,
                pairs_at_or_above_threshold=int(np.count_nonzero(pairs >= threshold)))


def run(args):
    source = args.panel or args.curves
    if not 0 < args.threshold <= 1 or not 0 < args.tail_fraction <= 0.5:
        raise ValueError('threshold must be in (0, 1]; tail-fraction must be in (0, 0.5]')
    if args.min_train_days < 3 or args.min_cross_section < 2:
        raise ValueError('min-train-days must be >= 3 and min-cross-section must be >= 2')
    output_allowed(args.output_dir)
    if args.output_dir.exists() and any(args.output_dir.iterdir()):
        raise ValueError(f'Output directory is not empty: {args.output_dir}')
    candidates = manifest_names(args.manifest)
    hashes = {str(p.resolve()): sha256(p) for p in (source, args.manifest)}
    frame, extra, source_audit = (panel_curves if args.panel else precomputed_curves)(source, candidates, args)
    calendar, names, returns, audit = audit_curves(frame, candidates, args.min_train_days)
    if not names:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([dict(row, status='failed') for row in audit]).to_csv(args.output_dir / 'factor_audit.csv', index=False)
        json_file(args.output_dir / 'audit_receipt.json', dict(status='failed', reason='no_usable_train_curves',
                  train_range=[args.train_start, args.train_end], inputs_sha256=hashes,
                  outputs_sha256={'factor_audit.csv': sha256(args.output_dir / 'factor_audit.csv')}))
        raise ValueError('No usable Train return curves; see factor_audit.csv')
    centered = returns - returns.mean(axis=1, keepdims=True)
    standardized = centered / returns.std(axis=1, ddof=0, keepdims=True)
    corr = np.clip(standardized @ standardized.T / len(calendar), -1, 1)
    # Snap roundoff at perfect correlations so threshold=1 groups exact duplicates.
    corr[np.abs(corr - 1) <= 8 * np.finfo(float).eps] = 1
    np.fill_diagonal(corr, 1.0)
    distance = 1 - corr
    if len(names) == 1:
        tree = np.empty((0, 4))
        labels = np.zeros(1, dtype=int)
    else:
        tree = linkage(squareform(distance), method='complete')
        labels = fcluster(tree, t=1 - args.threshold, criterion='distance') - 1
    ratios = returns.mean(axis=1) / returns.std(axis=1, ddof=1)
    scores = percentile(ratios)
    parameters = dict(input_mode='panel' if args.panel else 'precomputed_curves', similarity='signed Pearson',
                      threshold=args.threshold, linkage='complete', min_train_days=args.min_train_days,
                      raw_panel_min_stocks=args.min_cross_section if args.panel else None,
                      raw_panel_tail_fraction=args.tail_fraction if args.panel else None,
                      raw_panel_rule='z-score ddof=0; equal-weight upper minus lower tail; ties by ticker' if args.panel else None,
                      missing_rule='no imputation; require complete Train calendar', return_direction='preserve signed direction')
    result = Result(labels, parameters, distance=distance, rule='80% Train mean/std percentile + 20% mean-distance centrality; ties by factor ID',
                    arrays=dict(train_correlation=corr, linkage=tree, train_portfolio_returns=returns),
                    fields={'train_mean_std_ratio': ratios})
    members, selected, n_clusters = assignments(names, scores, result, None)
    winners = {row['cluster']: row['factor'] for row in selected}
    by_name = {row['factor']: row for row in members}
    for row in audit:
        member = by_name.get(row['factor'])
        if member is None:
            row.update(status='failed', cluster=None, representative_factor=None)
        else:
            row.update(status='retained' if member['representative'] else 'excluded', cluster=member['cluster'],
                       representative_factor=winners[member['cluster']],
                       reason='' if member['representative'] else 'redundant_within_cluster')
    keep = [i for i, name in enumerate(names) if by_name[name]['representative']]
    details = dict(**source_audit, input_factor_count=len(candidates), usable_factors=len(names),
                   selected_factors=n_clusters, redundant_factors=len(names) - n_clusters,
                   failed_factors=len(candidates) - len(names),
                   train_dates=calendar.strftime('%Y-%m-%d').tolist(),
                   mean_coverage_before_audit=float(np.mean([row['coverage'] for row in audit])),
                   mean_coverage_after_selection=1.0,
                   correlation_before_selection=pair_summary(corr, args.threshold),
                   correlation_after_selection=pair_summary(corr[np.ix_(keep, keep)], args.threshold))
    factor_audit = pd.DataFrame(audit)
    extra.update(cluster_members=pd.DataFrame(members), factor_audit=factor_audit,
                 excluded_factors=factor_audit.loc[factor_audit['status'] != 'retained'])
    emit(args.output_dir, 'return_curve_similarity', args, names, scores, details, result, None, hashes,
         aliases=True, extras=extra)


def main():
    parser = cli_base(__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--panel', type=Path, help='Wide stock/factor panel with forward returns and horizon end dates')
    source.add_argument('--curves', type=Path, help='Long table of precomputed daily portfolio returns or layer spreads')
    parser.add_argument('--threshold', type=float, default=0.90, help='Minimum signed correlation within each cluster')
    parser.add_argument('--min-train-days', type=int, default=20)
    parser.add_argument('--min-cross-section', type=int, default=20, help='Panel mode only')
    parser.add_argument('--tail-fraction', type=float, default=0.20, help='Panel mode only: stock fraction per tail')
    args = parser.parse_args()
    if not args.manifest:
        parser.error('--manifest is required')
    try:
        with threadpool_limits(limits=1):
            run(args)
    except (ValueError, OSError, ImportError, KeyError) as exc:
        parser.exit(2, f'error: {exc}\n')
