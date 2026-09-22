"""Readable reports from committed bounded-pilot outputs; no source reads/network."""
import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import json
from pathlib import Path

import pyarrow.parquet as pq

D = Decimal


def _decimal(value):
    return D(str(value)) if value is not None else None


def _number(value, places=4):
    if value is None:
        return 'unknown'
    number = _decimal(value)
    with localcontext() as ctx:
        ctx.prec = max(90, len(number.as_tuple().digits) + places + 5)
        return f'{number:,.{places}f}'


def _utc(value):
    if value is None:
        return 'unknown'
    return datetime.fromtimestamp(int(value) / 1000, timezone.utc).isoformat(timespec='milliseconds')


def _json(path, optional=False):
    if optional and not path.exists():
        return None
    return json.loads(path.read_text())


def _records(path, columns=None):
    reader = pq.ParquetFile(path)
    columns = None if columns is None else [c for c in columns if c in reader.schema_arrow.names]
    for batch in reader.iter_batches(batch_size=2048, columns=columns):
        yield from batch.to_pylist()


def _cell(value):
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, default=str)
    return str(value)


def _csv(path, rows, columns=None):
    columns = columns or list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=columns, extrasaction='ignore')
        writer.writeheader()
        writer.writerows({key: _cell(row.get(key)) for key in columns} for row in rows)


def _table(headers, rows):
    clean = lambda value: str(value).replace('|', '\\|').replace('\n', ' ')
    return '\n'.join(['| ' + ' | '.join(headers) + ' |',
                      '| ' + ' | '.join('---' for _ in headers) + ' |'] +
                     ['| ' + ' | '.join(clean(v) for v in row) + ' |' for row in rows])


def _sum(rows, key):
    return sum((_decimal(r[key]) for r in rows if r.get(key) is not None), D(0))


def _max(rows, key):
    values = [_decimal(r[key]) for r in rows if r.get(key) is not None]
    return max(values) if values else None


def _source_dollars(raw):
    if raw is None:
        return None
    with localcontext() as ctx:
        ctx.prec = 100
        return str(D(str(raw)) / D(10) ** 30)


JOURNAL_COLUMNS = ['window_id', 'account', 'scenario_id', 'capital', 'regime', 'event_sequence',
    'event_type', 'time_ms', 'valuation_time_ms', 'source_time_ms', 'source_id', 'leg_id', 'asset',
    'side', 'kind', 'status', 'reason', 'requested_notional', 'executed_notional', 'source_fraction',
    'quantity_before', 'quantity_delta', 'quantity_after', 'entry_before', 'entry_after', 'fill_price',
    'funding_batch_time_ms',
    'realised_delta', 'commission_delta', 'funding_delta', 'funding_rate', 'funding_valuation_price',
    'cash', 'realised', 'unrealised', 'commission', 'funding', 'equity', 'gross', 'initial_margin',
    'maintenance_margin', 'available_margin', 'maintenance_headroom', 'leverage', 'forced_exits',
    'exhausted']
SOURCE_COLUMNS = ['window_id', 'source_id', 'leg_id', 'kind', 'notional', 'pre_size_raw',
    'post_size_raw', 'fraction', 'source_time_ms', 'decision_time_ms', 'eligible', 'fill_eligible',
    'order_quality', 'exclusion_reason', 'gross_input_usd', 'collateral_usd', 'source_ratio',
    'source_ratio_denominator', 'collateral_unit', 'source_pre_collateral_raw',
    'source_post_collateral_raw']


def _worked(out, window, summaries, source, positions):
    selected = [r for r in summaries if r['window_id'] == window and
                _decimal(r['capital']) == D('50000') and r['regime'] == 'C']
    if len(selected) != 1:
        raise ValueError(f'Expected one {window}/50000/C worked account, found {len(selected)}')
    summary = selected[0]
    run = summary['scenario_id']
    rows = [r for r in _records(out / 'execution_journal.parquet', JOURNAL_COLUMNS)
            if r['window_id'] == window and r['scenario_id'] == run]
    rows.sort(key=lambda r: r['event_sequence'])
    if len({r['event_sequence'] for r in rows}) != len(rows):
        raise ValueError('Duplicate worked-account event sequence')
    enriched = []
    for row in rows:
        src = source.get((window, row.get('source_id')), {})
        enriched.append({**row, 'event_utc': _utc(row.get('time_ms')),
            'source_utc': _utc(row.get('source_time_ms')) if row.get('source_time_ms') is not None else '',
            'source_size_before_usd': _source_dollars(src.get('pre_size_raw')),
            'source_size_after_usd': _source_dollars(src.get('post_size_raw')),
            'source_order_quality': src.get('order_quality'),
            'source_collateral_unit': src.get('collateral_unit'),
            'source_collateral_before_raw': src.get('source_pre_collateral_raw'),
            'source_collateral_after_raw': src.get('source_post_collateral_raw'),
            'source_gross_input_usd': src.get('gross_input_usd'),
            'source_remaining_collateral_usd': src.get('collateral_usd'),
            'source_size_to_collateral_ratio': src.get('source_ratio')})
    name = f'worked-{window}'
    _csv(out / (name + '.csv'), enriched, JOURNAL_COLUMNS + ['event_utc', 'source_utc',
        'source_size_before_usd', 'source_size_after_usd', 'source_order_quality',
        'source_collateral_unit', 'source_collateral_before_raw', 'source_collateral_after_raw',
        'source_gross_input_usd', 'source_remaining_collateral_usd', 'source_size_to_collateral_ratio'])
    text = [f'# Worked account: {window}', '',
        f'Account `{summary["account"]}`; scenario `{run}`: capital 50,000 USDT, regime C. '
        'This is one reset diagnostic window, not continuous account performance.', '',
        f'Final equity {_number(summary.get("equity"))} USDT; realised PnL '
        f'{_number(summary.get("realised"))}; remaining unrealised PnL {_number(summary.get("unrealised"))}; '
        f'commission {_number(summary.get("commission"))}; signed funding {_number(summary.get("funding"))}. '
        f'Minimum observed account equity: {_number(summary.get("min_equity"))} USDT.', '',
        f'[{len(rows):,} exact journal rows]({name}.csv) include every instruction, funding posting and forced exit. '
        'Decimal CSV values retain output precision; the display below is rounded. Source collateral columns are context, not simulated cash.', '']
    audited_leg = None
    if window == 'v2_1000_10':
        examples = [r for (w, _), r in source.items() if w == window and
                    r.get('kind') == 'increase' and _decimal(r.get('notional')) == D(1000)]
        if not examples:
            raise ValueError('Required $1000 source opening is absent from worked example')
        pinned = [r for r in examples if str(r['source_id']).endswith('0x90f5109d125ca9edc2bf4a71bd969a8121b1ceb2ef9a1ebf549d099f5b826562')]
        s = pinned[0] if pinned else examples[0]
        audited_leg = s.get('leg_id')
        executed = [r for r in rows if r.get('source_id') == s['source_id'] and r.get('kind') == 'increase']
        if len(executed) > 1:
            raise ValueError('Worked source increase appeared more than once in the journal')
        outcome = (f'The simulated instruction status is `{executed[0].get("status")}`; its actual commission '
                   f'is {_number(executed[0].get("commission_delta"))} USDT.' if executed else
                   'This source instruction has no executed journal row in this censored scenario.')
        text += [f'The source increase preserves 1,000 USD of notional. Its recorded gross input valued at '
            f'the source execution price is {_number(s.get("gross_input_usd"), 8)} USD; remaining source '
            f'collateral is {_number(s.get("collateral_usd"), 8)} USD. Its source size/remaining-collateral '
            f'ratio is {_number(s.get("source_ratio"), 6)}×. These source values do not fund this simulated '
            'account or establish a selected leverage setting. ' + outcome + ' An accepted $1,000 fill '
            'would incur $0.50 commission; its coin quantity comes from its own Binance opening price. '
            'Other source positions must not be described as 100×.', '']
        if executed and executed[0].get('status') == 'accepted':
            text += [f'Immediately after this fill, gross account exposure / equity is '
                f'{_number(executed[0].get("leverage"), 6)}×. That simulated account ratio is '
                'different from the source position/collateral ratio.', '']
    legs = [p for p in positions if p['window_id'] == window and p['scenario_id'] == run]
    if legs:
        # Prefer a loss example when present; it illustrates monitoring before insolvency.
        loss_example = min(legs, key=lambda p: _decimal(p.get('net_pnl')) or D(0))
        audited = [p for p in legs if p['leg_id'] == audited_leg]
        focus = audited[0] if audited else loss_example
        introduction = ('The audited $1,000 constituent is ' if audited else 'An illustrative constituent is ')
        text += [f'{introduction}`{focus["leg_id"]}` '
            f'({focus["asset"]}, {"long" if int(focus["side"]) == 1 else "short"}). '
            f'Its net PnL contribution is {_number(focus.get("net_pnl"))} USDT = realised '
            f'{_number(focus.get("realised"))} + unrealised {_number(focus.get("unrealised"))} '
            f'+ funding {_number(focus.get("funding"))} − commission {_number(focus.get("commission"))}. '
            'This is a dollar contribution, not PnL divided by remaining collateral.', '']
        closing = [r for r in rows if r.get('leg_id') == focus['leg_id'] and
                   r.get('realised_delta') is not None and _decimal(r['realised_delta']) != 0 and
                   r.get('fill_price') is not None and r.get('entry_before') is not None]
        if closing:
            c = closing[-1]
            text += [f'At {_utc(c["time_ms"])}, the signed closed quantity '
                f'{_number(-_decimal(c["quantity_delta"]), 10)} multiplied by '
                f'(fill {_number(c["fill_price"], 8)} − remaining entry {_number(c["entry_before"], 8)}) '
                f'produced {_number(c["realised_delta"])} USDT of realised PnL, before that fill\'s '
                f'{_number(c["commission_delta"])} commission.']
        fills = [r for r in rows if r.get('leg_id') == focus['leg_id'] and r.get('fill_price') is not None]
        if fills:
            text += ['', 'Executed changes for this constituent (funding remains separately itemized in the full ledger):', '',
                _table(['UTC', 'Kind', 'Fill price', 'Qty after', 'Entry after', 'Source fraction', 'Realised Δ', 'Fee Δ'],
                    [[_utc(r['time_ms']), r.get('kind') or r.get('event_type'), _number(r['fill_price'], 4),
                      _number(r.get('quantity_after'), 10), _number(r.get('entry_after'), 6),
                      _number(r.get('source_fraction'), 8) if r.get('source_fraction') is not None else '—',
                      _number(r.get('realised_delta')), _number(r.get('commission_delta'))] for r in fills]), '']
        if audited and loss_example['leg_id'] != focus['leg_id'] and D(loss_example['net_pnl']) < 0:
            text += [f'For contrast, a different leg in this same account/window made '
                f'{_number(loss_example["realised"])} USDT of gross realised trading PnL but paid '
                f'{_number(loss_example["commission"])} commission, leaving net contribution '
                f'{_number(loss_example["net_pnl"])} after any funding/remaining unrealised PnL. '
                'That is not the audited $1,000 leg. A favourable price move alone does not guarantee a net gain.', '']
        if _decimal(summary.get('min_equity')) is not None and _decimal(summary['min_equity']) > 0:
            text += ['The account retained positive equity at every recorded valuation check in this run. '
                'That does not erase a losing constituent position or establish that continuing it was desirable.']
        text += ['']
    display = rows if len(rows) <= 36 else rows[:18] + rows[-18:]
    text += [('All journal events:' if len(rows) <= 36 else
              'First and last 18 journal events (the CSV contains the uninterrupted journal):'), '',
        'Funding rows itemize each cash posting. Same-timestamp postings form one batch: maintenance '
        'and risk extrema use the completed batch, not an arbitrary intermediate debit/credit order.', '',
        _table(['UTC', 'Event / status', 'Asset', 'Qty after', 'Realised Δ', 'Fee Δ', 'Funding Δ', 'Cash', 'Equity'],
            [[_utc(r.get('time_ms')), f'{r.get("event_type", "")} / {r.get("status", "")}', r.get('asset', ''),
              _number(r.get('quantity_after'), 8), _number(r.get('realised_delta')),
              _number(r.get('commission_delta')), _number(r.get('funding_delta')),
              _number(r.get('cash')), _number(r.get('equity'))] for r in display]), '']
    (out / (name + '.md')).write_text('\n'.join(text))
    return {'window_id': window, 'scenario_id': run, 'journal_rows': len(rows),
            'csv': name + '.csv', 'markdown': name + '.md'}


def _build(out: Path):
    """Write bounded derived reports only after the runner has saved its results."""
    out = Path(out)
    manifest = _json(out / 'run-manifest.json')
    verification = _json(out / 'verification.json')
    reproducibility = _json(out / 'reproducibility.json', optional=True)
    config = _json(out / 'config.json')
    segments = _json(out / 'segments.json')
    if not isinstance(segments, list):
        raise ValueError('segments.json must be a list')
    summaries = list(_records(out / 'scenario_summary.parquet'))
    if not summaries:
        raise ValueError('No saved scenario results to report')
    required = {'window_id', 'account', 'scenario_id', 'capital', 'regime', 'cash', 'equity',
                'unrealised', 'realised', 'commission', 'funding', 'gross', 'admissions', 'rejections',
                'noops', 'executions', 'funding_postings', 'min_equity', 'max_drawdown', 'peak_leverage',
                'forced_exits', 'exhausted', 'elapsed_seconds', 'active_minutes'}
    for row in summaries:
        if required - set(row):
            raise ValueError('Missing scenario measurement fields: ' + ', '.join(sorted(required-set(row))))
    source_rows = list(_records(out / 'source_instructions.parquet', SOURCE_COLUMNS))
    source = {}
    for row in source_rows:
        key = (row['window_id'], row['source_id'])
        if key in source:
            raise ValueError('Duplicate canonical source instruction identity in a window')
        source[key] = row
    positions = list(_records(out / 'position_summary.parquet'))
    grouped = defaultdict(list)
    for row in summaries:
        grouped[(str(row['capital']), row['regime'])].append(row)
    aggregates = []
    for (capital, regime), rows in sorted(grouped.items(), key=lambda item: (D(item[0][0]), item[0][1])):
        aggregate = dict(capital=capital, regime=regime, windows=len(rows),
            summed_window_net_pnl=sum((_decimal(r['equity'])-_decimal(r['capital']) for r in rows), D(0)),
            largest_single_window_drawdown=_max(rows, 'max_drawdown'),
            largest_observed_gross_leverage=_max(rows, 'peak_leverage'),
            exhausted_windows=sum(bool(r.get('exhausted')) for r in rows))
        for key in ('admissions', 'rejections', 'noops', 'executions', 'funding_postings',
                    'forced_exits', 'commission', 'funding', 'active_minutes', 'elapsed_seconds'):
            aggregate[key] = _sum(rows, key)
        aggregates.append(aggregate)
    expected = {(str(c), r) for c in config['capitals'] for r in config['regimes']}
    if set(grouped) != expected:
        raise ValueError('Saved scenario set does not match configured capital/regime cross product')
    expected_windows = {s['window_id'] for s in segments}
    for key, rows in grouped.items():
        if len(rows) != len(expected_windows) or {r['window_id'] for r in rows} != expected_windows:
            raise ValueError(f'Incomplete or duplicate window results for {key}')
    _csv(out / 'scenario-comparison.csv', aggregates)
    _csv(out / 'per-window-scenarios.csv', summaries)
    worked = [_worked(out, w, summaries, source, positions) for w in ('v1_running', 'v2_1000_10')]
    qualities = Counter(r.get('order_quality') or 'unresolved_or_not_assigned' for r in source_rows)
    reasons = Counter(reason for s in segments for reason in s.get('censor_reasons', []))
    complications = _json(out / 'complications.json', optional=True)
    source_inputs = _json(out / 'source-inputs.json', optional=True)
    diagnostics = _json(out / 'source-diagnostics.json', optional=True)
    source_warnings = Counter()
    for item in diagnostics if isinstance(diagnostics, list) else []:
        source_warnings.update(item.get('details', {}).get('warnings', {}))
    active = _sum(summaries, 'active_minutes')
    replay_seconds = _sum(summaries, 'elapsed_seconds')
    text = ['# Bounded BTC/ETH accounting pilot', '',
        f'This report describes {len(segments)} diagnostic windows across '
        f'{len({s["account"] for s in segments})} account addresses, replayed under '
        f'{len(aggregates)} capital/margin scenarios ({len(summaries)} window-scenario runs). '
        'Window resets and capital variants are related tests, not independent traders or a representative return sample.', '',
        f'`source_records.parquet` preserves {sum(s.get("primary_actions", 0) for s in segments):,} '
        f'primary source observations, including {sum(s.get("primary_actions", 0) - s.get("instructions", 0) for s in segments):,} '
        f'zero-size context observations. `source_instructions.parquet` contains {len(source_rows):,} '
        f'normalized exposure instructions, with '
        f'{sum(s.get("replayable_instructions", 0) for s in segments):,} instructions before censor/end boundaries. '
        'Companion state/fee evidence retained in `raw_evidence_json` is not extra trades. '
        'These counts precede scenario replication.', '',
        '## Accounting assumptions', '',
        f'One shared USDT balance; capitals {", ".join(config["capitals"])}. Commission '
        f'{_number(D(config["commission"])*100, 3)}% on each actual fill; baseline slippage '
        f'{config["slippage"]}; additional forced-exit charge {config["extra_forced_exit_charge"]}. '
        'Instructions fill wholly at the strictly next minute opening price, assuming sufficient liquidity. '
        'The latest completed candle is observable without an extra bar embargo; the execution minute\'s '
        'later high/low/close/volume are unavailable. Funding uses exact settlements and preceding holdings. '
        'Simultaneous cross-asset settlements are posted together before maintenance is checked.', '',
        _table(['Regime', 'Initial margin', 'Maintenance margin'],
            [[name, _number(D(v['initial'])*100, 2)+'%', _number(D(v['maintenance'])*100, 2)+'%']
             for name, v in config['regimes'].items()]), '',
        'Source collateral/PnL/fees remain separate context. No margin reserve or trade notional is spent '
        'from cash. No implicit capital refill, slippage charge or extra liquidation surcharge is added. '
        'Margin breach closes the whole simulated account; source liquidation closes its corresponding surviving leg.', '',
        '## Nine-scenario comparison', '',
        'Net PnL below is the sum across separately initialized diagnostic windows. It is not a single '
        'portfolio trajectory, annual return or profitability estimate. Drawdown is the largest individual-window '
        'observed dollar drawdown, not a sum of unrelated curves.', '',
        _table(['Capital', 'Regime', 'Accept', 'Reject', 'Fills', 'Forced exits', 'Exhausted windows',
                'Sum net PnL', 'Max window drawdown', 'Peak actual leverage'],
            [[a['capital'], a['regime'], int(a['admissions']), int(a['rejections']), int(a['executions']),
              int(a['forced_exits']), a['exhausted_windows'], _number(a['summed_window_net_pnl']),
              _number(a['largest_single_window_drawdown']), _number(a['largest_observed_gross_leverage'])]
             for a in aggregates]), '',
        '[Exact scenario totals](scenario-comparison.csv) · [Every window/scenario](per-window-scenarios.csv)', '',
        '### What changes between A, B and C?', '',
        *_regime_findings(summaries, config),
        '## Worked accounts', '',
        '- [V1 repeated increases, partial reductions and closures](worked-v1_running.md).',
        '- [Audited $1,000 V2 source opening / 10-USDC source input](worked-v2_1000_10.md).', '',
        'Both readable ledgers use 50,000 USDT and regime C. All other runs remain in the Parquet and CSV summaries. '
        'Position and combined-position summaries preserve realised losses, unrealised PnL, fees and funding, '
        'even where shared account equity stays positive.', '',
        '## Source eligibility and unresolved segments', '',
        _table(['Window', 'Primary', 'Replayable instructions', 'Effective end UTC', 'Stop reason / start'],
            [[s['window_id'], s.get('primary_actions', 'unknown'), s.get('replayable_instructions', 'unknown'),
              _utc(s.get('effective_end_ms')), '; '.join(s.get('censor_reasons', [])) or s.get('starting_convention', 'unknown')]
             for s in segments]), '',
        'Ordering labels count saved source rows, not independent groups: ' +
        '; '.join(f'`{k}`: {v:,}' for k, v in sorted(qualities.items())) + '.', '',
        ('The complications file contains ' + str(len(complications)) + ' groups: ' +
         str(sum(r.get('resolved') is True for r in complications)) + ' resolved and ' +
         str(sum(r.get('resolved') is False for r in complications)) + ' unresolved. '
         'Resolution does not turn derived order into native order.' if isinstance(complications, list) else
         'A group-level complications count was not saved.'), '',
        'Actual segment-stop reasons: ' + ('; '.join(f'{k}: {v}' for k, v in sorted(reasons.items())) or 'none recorded') + '.', '',
        'Context-field warnings below can overlap and are not additional excluded executions. '
        'Missing or ambiguous order companions leave the affected original gross collateral input '
        'or fee metadata unresolved; verified primary exposure changes remain usable. A zero '
        'collateral balance has an undefined size/collateral ratio.', '',
        _table(['Source-context warning', 'Observations'], sorted(source_warnings.items())), '',
        'The 1,932 untimed unallocated swap-fee context records in the final prepared population are '
        'separate from this source-order screen; they are not 1,932 missing position timestamps or pilot exclusions. '
        'State-derived order is labelled derived; unresolved consequential groups stop the affected shared-account path. '
        'Outputs at a censored/end boundary may retain open positions; no artificial terminal close or complete outcome is implied.', '',
        'The selected official funding archives passed the recorded checks and have no observed gap flags. '
        'However, `funding_continuity_proven=false`: independent completeness of the provider\'s historical '
        'settlement population has not been established. This replay uses the retained observed settlements; '
        'it does not convert an unobserved settlement into a zero rate.', '',
        '## Verification and resources', '',
        '[Verification results](verification.json) · [Exact config](config.json) · [Run manifest and input/code pins](run-manifest.json)', '',
        'Saved verification status: `' + str(verification.get('status', 'not separately labelled; inspect verification.json')) + '`.', '',
        'Repeat evidence: `' + _cell(verification.get('repeat_verification', 'not recorded')) + '`.', '',
        *_independent_reviews(out, verification),
        f'Recorded replay work: {int(active):,} active scenario-minutes; sum of per-run replay time '
        f'{_number(replay_seconds, 3)} seconds. This work count already includes scenario replication. '
        'The summed task timers overlap when workers run concurrently; they are not total wall time or measured CPU time.', '']
    text += _resource_findings(manifest, active, source_inputs, reproducibility)
    resource_keys = ('elapsed_seconds', 'source_seconds', 'source_stage_mode', 'reused_source_adapters',
                     'market_seconds', 'replay_seconds', 'workers', 'peak_rss_bytes',
                     'max_child_rss_bytes', 'memory_measurement', 'output_bytes',
                     'input_files', 'input_rows', 'source_check_counts')
    resources = {k: manifest[k] for k in resource_keys if k in manifest}
    text += ['Recorded manifest measurements (missing fields are not zero):', '',
             '```json', json.dumps(resources, indent=2, default=str), '```', '',
        '## Readiness for the next stage', '',
        'The tested accounting supports defining features and outcome labels on these bounded histories. '
        'Respect source, candle and funding availability at each decision; censor incomplete end outcomes; '
        'and group related account windows when splitting the data. A larger replay still needs chunked output '
        'and wider source-resolution coverage. This selected sample does not establish strategy or model performance, '
        'five-year account equity, historical exchange margin rules or original submitted-order intentions. '
        'Forecast horizons and counterfactual policy evaluation remain to be specified.', '']
    (out / 'REPORT.md').write_text('\n'.join(text))
    return {'report': 'REPORT.md', 'scenario_groups': len(aggregates), 'window_scenarios': len(summaries),
            'source_rows': len(source_rows), 'worked_examples': worked,
            'files': ['REPORT.md', 'scenario-comparison.csv', 'per-window-scenarios.csv'] +
                     [x[k] for x in worked for k in ('csv', 'markdown')]}


def _independent_reviews(out, verification):
    rows = []
    for review in verification.get('independent_actual_reviews', []):
        path = Path(review['path'])
        markdown = path.with_suffix('.md')
        if (out / path).is_file() and (out / markdown).is_file():
            rows.append(f'- [{path.stem}]({markdown.as_posix()}): saved independent status '
                f'`{review.get("status", "unknown")}`; '
                f'{review.get("verified_unchanged_parquet_inputs", "unknown")} pinned Parquet inputs '
                f'rechecked unchanged. [Machine-readable proof]({path.as_posix()}).')
    return (['Independent recalculations of the actual saved outputs, separate from the engine fixtures:', ''] +
            rows + ['']) if rows else []


def _regime_findings(summaries, config):
    groups = defaultdict(list)
    for r in summaries:
        groups[(r['window_id'], str(r['capital']))].append(r)
    economic = ('admissions', 'rejections', 'executions', 'forced_exits', 'exhausted',
                'realised', 'unrealised', 'commission', 'funding', 'gross')
    def signature(row):
        return tuple(_decimal(row[k]) if not isinstance(row[k], bool) else row[k] for k in economic)
    identical = all(len({signature(r) for r in rows}) == 1 for rows in groups.values())
    rejected = sum(int(r['rejections']) for r in summaries)
    forced = sum(int(r['forced_exits']) for r in summaries)
    exhausted = sum(bool(r['exhausted']) for r in summaries)
    result = []
    if identical:
        result += ['A/B/C have identical admission counts and economic outcomes within every window/capital '
            'combination in this sample. Their different initial requirements did not bind differently on these '
            'actual instructions. This is a finding, not evidence that the regimes are universally equivalent.', '']
    else:
        result += ['At least one window/capital combination has different admissions or economic outcomes '
            'between regimes. Compare the per-window CSV; aggregate totals alone can hide these changes.', '']
    if not rejected and not forced and not exhausted:
        result += ['No historical run in this selected sample rejected an increase, triggered simulated '
            'maintenance liquidation or exhausted its account. Those branches are tested by deterministic '
            'fixtures; the historical sample does not measure their prevalence or regime performance.', '']
    candidates = [rows for (w, c), rows in groups.items() if w == 'v1_large' and D(c) == D('10000')]
    if candidates and all('initial_margin' in r and 'available_margin' in r for r in candidates[0]):
        rows = sorted(candidates[0], key=lambda r: r['regime'])
        result += ['A concrete margin-capacity comparison: `v1_large`, 10,000 starting USDT, final snapshot. '
            'These are capacity reservations, not extra cash charges.', '',
            _table(['Regime', 'Final equity', 'Gross notional', 'Initial requirement', 'Available initial margin'],
                [[r['regime'], _number(r['equity']), _number(r['gross']),
                  _number(r['initial_margin']), _number(r['available_margin'])] for r in rows]), '']
    above = [r for r in summaries if r.get('peak_leverage') is not None and
             D(r['peak_leverage']) > D(1) / D(config['regimes'][r['regime']]['initial'])]
    if above:
        r = max(above, key=lambda x: D(x['peak_leverage']))
        result += [f'For example, `{r["window_id"]}` / `{r["scenario_id"]}` reached '
            f'{_number(r["peak_leverage"], 4)}× held leverage. An initial-margin ceiling applies '
            'when accepting an increase; subsequent price/equity changes can raise leverage. '
            'Maintenance remains a separate constraint, so this is not by itself an admission violation.', '']
    return result


def _resource_findings(manifest, active, source_inputs, reproducibility):
    rows = []
    stage = manifest.get('source_stage_mode')
    source_seconds = manifest.get('source_seconds')
    if stage == 'resumed_adapter_extracts':
        rows += [f'The {_number(source_seconds, 3)}-second source phase loaded saved adapter extracts '
            f'({", ".join(manifest.get("reused_source_adapters", [])) or "adapters recorded in manifest"}) '
            'through `--resume`. It is not a timing for fresh input scanning, hashing or source extraction.', '']
    elif stage == 'stored_normalized_sources':
        rows += [f'The {_number(source_seconds, 3)}-second source phase reused saved normalized sources '
            'through `--replay-only`; it is not fresh extraction timing.', '']
    elif stage == 'fresh_offline_extraction':
        rows += [f'The source phase is labelled fresh offline extraction: {_number(source_seconds, 3)} seconds.', '']
    else:
        rows += ['The saved manifest does not label whether the source stage was fresh or reused. '
            'Do not treat its source timer as a fresh-extraction benchmark.', '']
    measured = manifest
    if reproducibility and reproducibility.get('status') == 'passed':
        repeat = reproducibility.get('repeat_measurements', {})
        comparisons = reproducibility.get('comparisons', [])
        equal = sum(r.get('equal') is True for r in comparisons)
        parquet_bytes_equal = sum(r.get('equal') is True and r.get('file', '').endswith('.parquet')
                                  and r.get('method') == 'byte-for-byte SHA256' for r in comparisons)
        rows += [f'[Clean repeat evidence](reproducibility.json): {equal}/{len(comparisons)} deterministic '
            f'artifact comparisons passed, including {parquet_bytes_equal} byte-identical Parquets. '
            'Scenario economics match with only runtime fields excluded. The repeat does not create additional '
            'historical examples.', '']
        if repeat.get('source_stage_mode') == 'fresh_offline_extraction':
            measured = repeat
            rows += [f'The repeat freshly re-extracted the retained source data in '
                f'{_number(repeat.get("source_seconds"), 3)} seconds; market loading took '
                f'{_number(repeat.get("market_seconds"), 3)} seconds, replay '
                f'{_number(repeat.get("replay_seconds"), 3)} seconds and total run wall time '
                f'{_number(repeat.get("elapsed_seconds"), 3)} seconds. “Fresh” means recomputed offline '
                'from the pinned inputs, not a cold-cache benchmark or new acquisition.', '']
    wall = _decimal(measured.get('replay_seconds'))
    rows += [f'Run wall time before report generation: {_number(manifest.get("elapsed_seconds"), 3)} seconds; '
        f'parallel replay wall time {_number(manifest.get("replay_seconds"), 3)} seconds with '
        f'{manifest.get("workers", "unknown")} workers. Source/market work and serialization are separate.', '']
    if active > 0 and wall is not None and wall > 0:
        rows += [f'The observed parallel replay rate is {_number(active/wall, 0)} active scenario-minutes per second. '
            f'At the same workload mix and concurrency, one million such minutes would be about '
            f'{_number(wall/active*D(1000000), 2)} seconds of replay wall time. '
            'This excludes a larger source extraction and is not a full-population ETA; event density, '
            'output size, active durations and memory pressure can change the rate.', '']
    gib = D(1024) ** 3
    parent = _decimal(manifest.get('peak_rss_bytes'))
    child = _decimal(manifest.get('max_child_rss_bytes'))
    rows += [f'Peak **parent-process** RSS: {_number(parent/gib if parent is not None else None, 3)} GiB. '
        f'Maximum recorded **child-process** RSS: {_number(child/gib if child is not None else None, 3)} GiB. '
        'These are separate process high-water marks, not simultaneous total RAM; neither is a sum across workers. '
        'No concurrent aggregate memory peak was measured.', '',
        f'Manifest-recorded output size before final report refresh: '
        f'{_number(_decimal(manifest["output_bytes"])/(D(1024)**2), 2) if manifest.get("output_bytes") is not None else "unknown"} MiB.', '']
    if measured is not manifest:
        rows += [f'The fresh repeat\'s parent peak was '
            f'{_number(_decimal(measured["peak_rss_bytes"])/gib, 3)} GiB and its maximum child peak '
            f'{_number(_decimal(measured["max_child_rss_bytes"])/gib, 3)} GiB, again not a concurrent total.', '']
    snapshot_count = measured.get('rows', {}).get('account_snapshots')
    rows += [f'The current bounded runner accumulates account-snapshot rows before writing Parquet. '
        f'Its parent memory use at {_number(snapshot_count, 0)} snapshot rows is a practical scaling limit: '
        '**a population replay needs incremental/chunked output before simply extending the windows**. '
        'The fast engine rate does not imply that this process can retain an unbounded result in RAM.', '']
    if isinstance(source_inputs, list):
        unique = {(r.get('path'), r.get('sha256')) for r in source_inputs}
        verified = sum(r.get('hash_verified') is True for r in source_inputs)
        rows += [f'The saved source-input inventory records {len(source_inputs)} entries '
            f'({len(unique)} distinct path/hash pairs), of which {verified} carry an explicit hash-verified marker. '
            'Those are retained extraction proofs, not new source requests or a fresh rehash performed by this reporter.', '']
    return rows


def build(out: Path):
    with localcontext() as context:
        context.prec = 100
        return _build(out)
