"""One bounded, past-only monitor state from existing saved accounting output.

This is journal state restoration, not an economic replay. No engine imports,
new fills, controller actions, external requests, or full-history features.
"""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import json
from pathlib import Path
import re

import pyarrow.parquet as pq

from .data import save_json, serial, sha
from .validation_report import Tables

D = Decimal
TOL = D('1e-18')
ALLOWANCES = ('0.10', '0.15', '0.20')
ACCOUNT_FIELDS = ('cash', 'equity', 'unrealised', 'realised', 'commission', 'funding',
                  'gross', 'initial_margin', 'maintenance_margin', 'available_margin',
                  'maintenance_headroom', 'leverage', 'forced_exits', 'exhausted',
                  'long_notional', 'short_notional', 'net_notional',
                  'btc_long_notional', 'btc_short_notional', 'eth_long_notional', 'eth_short_notional')
SOURCE_FIELDS = ('source_id', 'source_time_ms', 'source_sequence', 'protocol', 'asset',
                 'side', 'leg_id', 'position_lifecycle_id', 'slot', 'transaction_hash',
                 'block', 'block_hash', 'log_index', 'tx_index', 'order_quality',
                 'payload_sha256', 'collateral_token', 'collateral_unit',
                 'source_pre_collateral_raw', 'source_post_collateral_raw',
                 'collateral_usd', 'gross_input_usd')


def utc(t):
    return datetime.fromtimestamp(t / 1000, timezone.utc).isoformat()


def number(v):
    return D(str(v)) if v is not None else D(0)


def _equal(name, a, b):
    if abs(number(a) - number(b)) > TOL:
        raise ArithmeticError(f'{name} does not reconcile: {a} versus {b}')


def restore_holdings(journal, cutoff, time_ms):
    """Apply already-recorded deltas through an inclusive native journal sequence."""
    legs = {}
    rows = sorted((r for r in journal if r['event_sequence'] <= cutoff),
                  key=lambda r: r['event_sequence'])
    if len({r['event_sequence'] for r in rows}) != len(rows):
        raise ValueError('Duplicate journal sequence')
    if rows and [r['event_sequence'] for r in rows] != list(range(rows[-1]['event_sequence'] + 1)):
        raise ValueError('Missing earlier journal events')
    last_time = -1
    for row in rows:
        if row['time_ms'] > time_ms or row['time_ms'] < last_time:
            raise ValueError('Future or nonchronological journal event')
        last_time = row['time_ms']
        key = row.get('leg_id')
        if key is None:
            continue
        leg = legs.setdefault(key, dict(leg_id=key, asset=row['asset'], side=int(row['side']),
            qty=D(0), entry=D(0), realised=D(0), commission=D(0), funding=D(0),
            opened_at_ms=None, first_opened_at_ms=None, source_ids=[], source_actions=[], journal_sequences=[]))
        if leg['asset'] != row['asset'] or leg['side'] != int(row['side']):
            raise ValueError('Constituent identity changes')
        before = leg['qty']
        if row.get('quantity_before') is not None:
            _equal('journal quantity continuity', before, row['quantity_before'])
        if row.get('entry_before') is not None:
            _equal('journal entry continuity', leg['entry'], row['entry_before'])
        if row.get('quantity_after') is not None:
            leg['qty'] = number(row['quantity_after'])
        if row.get('entry_after') is not None:
            leg['entry'] = number(row['entry_after'])
        if not before and leg['qty']:
            leg['opened_at_ms'] = row['time_ms']
            if leg['first_opened_at_ms'] is None:
                leg['first_opened_at_ms'] = row['time_ms']
        if before and not leg['qty']:
            leg['opened_at_ms'] = None
        for total, delta in (('realised', 'realised_delta'), ('commission', 'commission_delta'), ('funding', 'funding_delta')):
            leg[total] += number(row.get(delta))
        leg['journal_sequences'].append(row['event_sequence'])
        if row['event_type'] == 'instruction' and row.get('source_id'):
            if row.get('source_time_ms') is None or row['source_time_ms'] > time_ms:
                raise ValueError('Source reference is unavailable at monitor time')
            leg['source_ids'].append(row['source_id'])
            leg['source_actions'].append({k:row.get(k) for k in ('event_sequence','time_ms','kind','status','reason','quantity_before','quantity_after','commission_delta')})
    return legs


def position_state(legs, prices, account, capital, initial, maintenance, time_ms, sources):
    """Mark restored quantities at saved-state quotes and reconcile saved totals."""
    constituents = []
    groups = {}
    for leg in legs.values():
        if not leg['qty']:
            continue
        price = number(prices[leg['asset']])
        if price <= 0:
            raise ValueError('Nonpositive reference price')
        qty, entry = leg['qty'], leg['entry']
        entry_notional, marked = abs(qty) * entry, abs(qty) * price
        u = qty * (price - entry)
        links = []
        for sid,action in zip(leg['source_ids'],leg['source_actions']):
            s = sources[sid]
            if s['source_time_ms'] > time_ms:
                raise ValueError('Future source constituent')
            links.append(dict({k: s.get(k) for k in SOURCE_FIELDS}, saved_simulated_action=action))
        c = dict(leg_id=leg['leg_id'], asset=leg['asset'], direction='long' if leg['side'] == 1 else 'short',
            side=leg['side'], signed_quantity=qty, entry_price=entry, reference_price=price,
            entry_notional=entry_notional, dollar_size=marked, unrealised_pnl=u,
            price_return_fraction=u / entry_notional if entry_notional else None,
            realised_pnl_to_date=leg['realised'], commission_to_date=leg['commission'],
            signed_funding_to_date=leg['funding'], net_contribution_to_date=leg['realised']+u+leg['funding']-leg['commission'],
            opened_at_ms=leg['opened_at_ms'], age_ms=time_ms-leg['opened_at_ms'],
            initial_margin=initial*marked, maintenance_margin=maintenance*marked,
            source_constituents=links, applied_journal_sequences=leg['journal_sequences'])
        constituents.append(c)
        key = (leg['asset'], leg['side'])
        g = groups.setdefault(key, dict(asset=key[0], direction=c['direction'], signed_quantity=D(0),
            dollar_size=D(0), entry_notional=D(0), unrealised_pnl=D(0), realised_pnl_to_date=D(0),
            commission_to_date=D(0), signed_funding_to_date=D(0), net_contribution_to_date=D(0),
            initial_margin=D(0), maintenance_margin=D(0), constituent_leg_ids=[]))
        for field in ('signed_quantity', 'dollar_size', 'entry_notional', 'unrealised_pnl',
                      'realised_pnl_to_date', 'commission_to_date', 'signed_funding_to_date',
                      'net_contribution_to_date', 'initial_margin', 'maintenance_margin'):
            g[field] += c[field]
        g['constituent_leg_ids'].append(c['leg_id'])
    for g in groups.values():
        g['entry_price'] = g['entry_notional'] / abs(g['signed_quantity'])
        g['reference_price'] = number(prices[g['asset']])
        g['price_return_fraction'] = g['unrealised_pnl'] / g['entry_notional']
    _equal('gross', sum((c['dollar_size'] for c in constituents), D(0)), account['gross'])
    _equal('unrealised', sum((c['unrealised_pnl'] for c in constituents), D(0)), account['unrealised'])
    for field in ('realised', 'commission', 'funding'):
        _equal(field, sum((l[field] for l in legs.values()), D(0)), account[field])
    _equal('cash', capital+number(account['realised'])+number(account['funding'])-number(account['commission']), account['cash'])
    _equal('equity', number(account['cash'])+number(account['unrealised']), account['equity'])
    _equal('initial margin', initial*number(account['gross']), account['initial_margin'])
    _equal('maintenance margin', maintenance*number(account['gross']), account['maintenance_margin'])
    _equal('available margin', number(account['equity'])-number(account['initial_margin']), account['available_margin'])
    _equal('maintenance headroom', number(account['equity'])-number(account['maintenance_margin']), account['maintenance_headroom'])
    return sorted(groups.values(), key=lambda x: (x['asset'], x['direction'])), sorted(constituents, key=lambda x: x['leg_id'])


def completed_history(candles, funding, time_ms, candle_minutes=60, funding_hours=24):
    """Filter before serializing; an unfinished candle never contributes H/L/C/V."""
    out = {}
    for asset in ('BTC', 'ETH'):
        symbol = asset + 'USDT'
        rows = [r for r in candles if r['symbol'] == symbol and
                time_ms-candle_minutes*60000 <= r['open_time_ms'] and r['completed_at_ms'] <= time_ms]
        rows.sort(key=lambda r: r['open_time_ms'])
        if len({r['open_time_ms'] for r in rows}) != len(rows):
            raise ValueError('Duplicate completed candle')
        selected = [{k: r.get(k) for k in ('symbol', 'open_time_ms', 'close_time_ms', 'completed_at_ms',
            'open_raw', 'high_raw', 'low_raw', 'close_raw', 'base_volume_raw', 'quote_volume_raw',
            'trade_count', 'taker_buy_base_volume_raw', 'taker_buy_quote_volume_raw', 'source_id',
            'source_ref', 'source_sha256')} for r in rows]
        rates = [r for r in funding if r['symbol'] == symbol and
                 time_ms-funding_hours*3600000 <= r['settlement_time_ms'] < time_ms]
        rates.sort(key=lambda r: r['settlement_time_ms'])
        if len({r['settlement_time_ms'] for r in rates}) != len(rates):
            raise ValueError('Duplicate funding settlement')
        out[asset] = dict(completed_candles=selected, completed_candle_count=len(selected),
            expected_candle_count=candle_minutes, missing_candle_count=max(0, candle_minutes-len(selected)),
            past_funding_count=len(rates),
            signed_past_funding=[{k: r.get(k) for k in ('symbol', 'settlement_time_ms', 'funding_rate_raw',
                'funding_interval_hours_raw', 'source_id', 'source_ref', 'source_sha256')} for r in rates])
    return dict(candle_lookback_minutes=candle_minutes, funding_lookback_hours=funding_hours,
        interval_convention='Candles: open_time >= review minus lookback and completed_at <= review; funding: [review minus lookback, review).',
        availability_convention='Completed candle at completion time and settled rate at settlement are existing replay conventions; actual archival publication/transport latency is not recorded.',
        missing_fields=['Tick/order-book path, bid/ask spread and executable depth are unavailable here.',
            'Funding associated price is absent in these selected archive rows; existing accounting used the preceding completed candle close.',
            'No current unfinished-candle high, low, close or volume; no forward funding estimate.'], assets=out)


def known_state(selection, config, journal, prices, sources, history):
    """Whitelist fields: selection criteria and later outcomes cannot leak through."""
    with localcontext() as ctx:
        ctx.prec = 90
        account = {k: selection['account'][k] for k in ACCOUNT_FIELDS if k in selection['account']}
        t = selection['time_ms']
        if selection['valuation_time_ms'] > t:
            raise ValueError('Future reference quote')
        peak, equity = number(selection['running_peak']), number(account['equity'])
        if peak <= 0 or equity > peak:
            raise ValueError('Invalid running peak')
        drawdown = (peak-equity)/peak
        if drawdown > D('0.10'):
            raise ValueError('Monitor state is already beyond main allowance')
        regime = selection['scenario_id'].split('_', 1)[0]
        capital = number(selection['scenario_id'].split('_', 1)[1])
        rates = config['regimes'][regime]
        legs = restore_holdings(journal, selection['applied_through_event_sequence'], t)
        groups, constituents = position_state(legs, prices, account, capital, number(rates['initial']),
            number(rates['maintenance']), t, sources)
        if not constituents:
            raise ValueError('Selected monitor state has no open holdings')
        return dict(schema_version=1, purpose='Illustrative monitor observation; no pending trade or action is proposed.',
            episode=dict(window_id=selection['window_id'], scenario_id=selection['scenario_id'],
                account_address=selection['account_address'], starting_capital=capital,
                starting_convention='Independent existing flat-reset pilot window; no assumed external cash flows.'),
            observation=dict(time_ms=t, utc=utc(t), observation_index=selection.get('observation_index'),
                kind=selection['observation_kind'], event_sequence=selection.get('event_sequence'),
                applied_through_event_sequence=selection['applied_through_event_sequence'],
                native_key=selection.get('native_key'), valuation_time_ms=selection['valuation_time_ms'],
                saved_state_location=selection.get('saved_state_location'),
                convention=selection['observation_convention']),
            account=account, drawdown_monitor=dict(running_peak=peak, drawdown_fraction=drawdown,
                allowances=[dict(allowance_fraction=D(a), boundary=(1-D(a))*peak,
                    signed_remaining_headroom=equity-(1-D(a))*peak,
                    strictly_breached=drawdown>D(a), exactly_exhausted=drawdown==D(a)) for a in ALLOWANCES]),
            existing_accounting_rules=dict(initial_margin_fraction=rates['initial'],
                maintenance_margin_fraction=rates['maintenance'], commission_per_actual_fill=config['commission'],
                slippage=config['slippage'], reference='Existing account backing requirements; separate from drawdown allowances.'),
            current_reference_prices={a: str(prices[a]) for a in ('BTC', 'ETH')},
            grouped_open_positions=groups, underlying_open_constituents=constituents,
            source_context_convention='Original GMX collateral fields remain source observations, not simulated cash or trader account capital. Grouping retains separate long/short exposure and constituent identities.',
            recent_market_history=history)


def _run_rows(tables, name, window, scenario):
    rows, pins = [], []
    entries = {e['path']: e for e in tables.manifest['tables'][name]}
    for path in tables.paths(name):
        f = pq.ParquetFile(path)
        # Metadata pruning is only a read optimization; surviving rows are filtered.
        def might_match(group):
            for field, wanted in (('window_id', window), ('scenario_id', scenario)):
                stats=group.column(f.schema_arrow.get_field_index(field)).statistics
                if stats is not None and stats.has_min_max and not stats.min <= wanted <= stats.max:
                    return False
            return True
        if not any(might_match(f.metadata.row_group(i)) for i in range(f.metadata.num_row_groups)):
            continue
        ids = f.read(columns=['window_id', 'scenario_id']).to_pylist()
        if not any(r['window_id'] == window and r['scenario_id'] == scenario for r in ids):
            continue
        actual = sha(path)
        entry = entries[str(path.relative_to(tables.root))]
        if actual != entry['sha256']:
            raise ValueError('Selected saved journal part hash mismatch')
        rows.extend(dict(r, _saved_part=str(path), _saved_row_index=i)
                    for i,r in enumerate(f.read().to_pylist())
                    if r['window_id'] == window and r['scenario_id'] == scenario)
        pins.append(dict(path=str(path), sha256=actual, rows=entry['rows']))
    return rows, pins



def authenticate_selected_state(tables, selection, journal, prices):
    """Locate the actual saved state; do not trust a hand-entered account vector."""
    kind=selection['observation_kind']; pins=[]
    if kind in ('journal', 'pre_instruction', 'journal_post', 'journal_pre'):
        rows=[r for r in journal if r['event_sequence']==selection['event_sequence']]
        if len(rows)!=1:raise ValueError('Selected native journal state is not unique')
        row=rows[0]
        if kind in ('pre_instruction','journal_pre'):
            pre=json.loads(row['pre_decision_json']); account=pre['account']
            if pre['valuation_time_ms']!=selection['valuation_time_ms']:raise ValueError('Selected prestate valuation differs')
            for asset in ('BTC','ETH'):_equal('prestate quote',prices[asset],pre['prices'][asset])
            expected_cutoff=row['event_sequence']-1
        else:
            account=row
            if row['valuation_time_ms']!=selection['valuation_time_ms']:raise ValueError('Selected journal valuation differs')
            expected_cutoff=row['event_sequence']
        table='execution_journal'
    elif kind=='snapshot':
        rows,pins=_run_rows(tables,'account_snapshots',selection['window_id'],selection['scenario_id'])
        rows=[r for r in rows if r['time_ms']==selection['time_ms']]
        if len(rows)!=1:raise ValueError('Selected saved snapshot is not unique')
        row=account=rows[0];table='account_snapshots'
        expected_cutoff=max((r['event_sequence'] for r in journal if r['time_ms']<=selection['time_ms']),default=-1)
    else:raise ValueError('A saved monitor state is required')
    if row['time_ms']!=selection['time_ms']:raise ValueError('Selected state timestamp differs')
    if selection['applied_through_event_sequence']!=expected_cutoff:raise ValueError('Incorrect native journal cutoff')
    for field in ACCOUNT_FIELDS:
        if field not in selection['account']:continue
        a,b=selection['account'][field],account.get(field)
        if isinstance(a,bool) or a is None or b is None:
            if a!=b:raise ValueError('Selected flag differs: '+field)
        else:_equal('selected '+field,a,b)
    selection=dict(selection,saved_state_location=dict(table=table,path=row['_saved_part'],
        row_index=row['_saved_row_index'],field='pre_decision_json.account' if kind in ('pre_instruction','journal_pre') else 'row'))
    return selection,pins


def _bounded_market(tables, config, t, valuation_time):
    entries = json.loads((tables.root/'market-inputs.json').read_text())
    root = Path(config['dataset_root'])
    lo, hi = min(t-86400000, valuation_time), t
    candles, funding, pins = [], [], []
    for entry in entries:
        relative = entry['path']
        if not relative.endswith('.parquet'):
            continue
        m = re.search(r'year=(\d+)/month=(\d+)', relative)
        if not m:
            continue
        y, mo = map(int, m.groups())
        start = int(datetime(y, mo, 1, tzinfo=timezone.utc).timestamp()*1000)
        end = int(datetime(y+(mo==12), 1 if mo==12 else mo+1, 1, tzinfo=timezone.utc).timestamp()*1000)
        if start > hi or end <= lo:
            continue
        path = root/relative
        actual = sha(path)
        if actual != entry['sha256']:
            raise ValueError('Selected market input hash mismatch')
        if relative.startswith('market_data/tables/candles/'):
            rows = pq.ParquetFile(path).read().to_pylist()
            candles.extend(r for r in rows if lo <= r['open_time_ms'] <= hi)
        elif relative.startswith('funding_and_fees/funding/tables/'):
            rows = pq.ParquetFile(path).read().to_pylist()
            funding.extend(r for r in rows if lo <= r['settlement_time_ms'] <= hi)
        else:
            continue
        pins.append(dict(path=str(path), sha256=actual))
    prices = {}
    quote_sources = {}
    for asset in ('BTC', 'ETH'):
        rows = [r for r in candles if r['symbol']==asset+'USDT' and r['open_time_ms']==valuation_time]
        if len(rows)!=1:
            raise ValueError(f'Missing/ambiguous saved valuation opening quote for {asset} at {valuation_time}')
        prices[asset] = rows[0]['open_raw']
        quote_sources[asset] = {k: rows[0][k] for k in ('source_id','open_time_ms','open_raw','source_ref','source_sha256')}
    return prices, completed_history(candles, funding, t), pins, quote_sources


def render(state, outcomes):
    a=state['account']; d=state['drawdown_monitor']; o=state['observation']; e=state['episode']
    def fmt(x): return f'{number(x):,.4f}'
    lines=['# Monitor decision example', '',
        'This example was selected with hindsight for discussion. The decision JSON is restricted to information available at its saved observation; the later-outcome JSON is separate. No action was simulated.', '',
        '## Information available at the review', '',
        f"`{e['window_id']}` / `{e['scenario_id']}`, {o['utc']}. {o['convention']} Native observation index `{o['observation_index']}`; journal applied through sequence `{o['applied_through_event_sequence']}`. Quote valuation: {utc(o['valuation_time_ms'])}.", '',
        f"Cash **{fmt(a['cash'])} USDT**, unrealised PnL **{fmt(a['unrealised'])}**, equity **{fmt(a['equity'])}**. Running peak **{fmt(d['running_peak'])}**; current drawdown **{number(d['drawdown_fraction'])*100:.6f}%**.", '',
        '| Allowance | Boundary (USDT) | Signed remaining room (USDT) |',
        '|---|---:|---:|']
    for r in d['allowances']:
        lines.append(f"| {number(r['allowance_fraction'])*100:.0f}% | {fmt(r['boundary'])} | {fmt(r['signed_remaining_headroom'])} |")
    lines += ['', f"Existing initial margin **{fmt(a['initial_margin'])}**, maintenance **{fmt(a['maintenance_margin'])}**, available initial backing **{fmt(a['available_margin'])}**, maintenance headroom **{fmt(a['maintenance_headroom'])}**. These are the existing account constraints, distinct from the drawdown monitor.", '',
        '| Asset / direction | Signed quantity | Dollar size | Entry | Reference | Unrealised PnL |',
        '|---|---:|---:|---:|---:|---:|']
    for p in state['grouped_open_positions']:
        lines.append(f"| {p['asset']} {p['direction']} | {fmt(p['signed_quantity'])} | {fmt(p['dollar_size'])} | {fmt(p['entry_price'])} | {fmt(p['reference_price'])} | {fmt(p['unrealised_pnl'])} |")
    h=state['recent_market_history']
    lines += ['', 'Underlying constituent IDs, known source executions, original collateral fields, position ages, costs and margin amounts remain individually available in [decision-state.json](decision-state.json). Per-minute position inventories were not saved. For this one state, holdings were restored from saved journal quantity/entry/delta fields and reconciled to the saved account state; no new trading replay was run.', '',
        f"Market context contains the preceding {h['candle_lookback_minutes']} minutes of completed one-minute BTC/ETH perpetual trade-price candles (including observed volume), and settled funding from the preceding {h['funding_lookback_hours']} hours. " + h['interval_convention'], '', h['availability_convention'], '',
        'There is no pending instruction in this monitor review. Unfinished-candle high/low/close/volume, future instructions, future funding and later outcomes are absent from its inputs. Tick prices, executable depth and actual historical feed latency are not recoverable from these inputs.', '',
        '## Later events and outcomes — excluded from decision inputs', '',
        'The following material belongs only to the separate [later-outcomes.json](later-outcomes.json) and is not available to the monitor above.', '']
    first=outcomes.get('first_observed_breach')
    if first:
        lines += [f"The next observed crossing was {first['utc']}: equity **{fmt(first['equity'])} USDT**, drawdown **{number(first['drawdown_fraction'])*100:.6f}%**, and signed room **{fmt(first['signed_headroom'])} USDT**. The saved review above is {outcomes['seconds_from_review_to_first_observed_breach']:g} seconds earlier; this does not locate an exact intraminute crossing.", '']
    if outcomes.get('first_return_within_allowance_time_ms'):
        lines += [f"The path first returned within 10% at {utc(outcomes['first_return_within_allowance_time_ms'])}. It recovered the earlier peak at {utc(outcomes['first_recovery_of_earlier_peak_time_ms'])}; those are different events.", '']
    if outcomes.get('maximum_observed_drawdown_fraction'):
        lines += [f"Maximum observed drawdown was **{number(outcomes['maximum_observed_drawdown_fraction'])*100:.6f}%**, at {utc(outcomes['maximum_drawdown_time_ms'])}. The original replay ended with equity **{fmt(outcomes['final_equity'])} USDT**, {outcomes['maintenance_events']} maintenance events, and exhaustion `{outcomes['exhausted']}`. The original path continued unchanged.", '']
    if outcomes.get('next_saved_accounting_events'):
        lines += ['The next saved accounting events are listed for traceability. They are later outcomes, not a pending trade available to the earlier monitor.', '',
                  '| Native sequence | Time (UTC) | Event | Asset | Status | Equity (USDT) |',
                  '|---:|---|---|---|---|---:|']
        for r in outcomes['next_saved_accounting_events']:
            lines.append(f"| {r['event_sequence']} | {utc(r['time_ms'])} | {r.get('kind') or r['event_type']} | {r.get('asset') or '—'} | {r.get('status') or '—'} | {fmt(r['equity'])} |")
        lines += ['']
    lines += ['The full outcome record also contains the hindsight selection rule. This observed path does not establish whether holding, reducing or closing would have been better, or whether a later recovery validates an earlier decision. No training label, horizon or monitor schedule is chosen.']
    return '\n'.join(lines)+'\n'


def export_decision(run_root, output_dir, selection, outcomes=None):
    tables=Tables(Path(run_root).resolve()); output=Path(output_dir).resolve(); output.mkdir(parents=True, exist_ok=True)
    expected={x['path']:x['sha256'] for x in tables.manifest['source_artifacts']}
    pins=[]
    for name in ('config.json','market-inputs.json','source_instructions.parquet'):
        path=tables.root/name; actual=sha(path)
        if actual!=expected[name]:raise ValueError('Saved input hash mismatch: '+name)
        pins.append(dict(path=str(path),sha256=actual))
    config=json.loads((tables.root/'config.json').read_text())
    journal,journal_pins=_run_rows(tables,'execution_journal',selection['window_id'],selection['scenario_id'])
    t=selection['time_ms']
    sources={r['source_id']:r for r in pq.ParquetFile(tables.root/'source_instructions.parquet').read(columns=['window_id', *SOURCE_FIELDS]).to_pylist()
             if r['window_id']==selection['window_id'] and r['source_time_ms']<=t}
    prices,history,market_pins,quote_sources=_bounded_market(tables,config,t,selection['valuation_time_ms'])
    selection,state_pins=authenticate_selected_state(tables,selection,journal,prices)
    state=known_state(selection,config,journal,prices,sources,history)
    state['current_reference_quote_sources']=quote_sources
    outcomes=dict(outcomes or {})
    outcomes['selection_warning']='Selected with hindsight; this file is excluded from monitor decision inputs.'
    save_json(output/'decision-state.json',state)
    save_json(output/'later-outcomes.json',outcomes)
    (output/'README.md').write_text(render(state,outcomes))
    checks=dict(status='pass', method='Restore saved quantity/entry and monetary deltas through the chosen native cutoff; mark with authenticated existing opening quotes and reconcile to saved account totals.',
        reconciliation_tolerance_usdt=str(TOL), selected_journal_rows=sum(r['event_sequence']<=selection['applied_through_event_sequence'] for r in journal),
        native_state=selection, # Audit sidecar, not a monitor input.
        input_manifest=dict(path=str(tables.root/'run-manifest.json'),sha256=sha(tables.root/'run-manifest.json')),
        input_files=pins+journal_pins+state_pins+market_pins,
        code_sha256=sha(Path(__file__)),
        outputs=[dict(path=str(output/name),sha256=sha(output/name)) for name in ('decision-state.json','later-outcomes.json','README.md')])
    save_json(output/'verification.json',checks)
    return state


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-root',required=True);p.add_argument('--output',required=True)
    p.add_argument('--selection',required=True);p.add_argument('--outcomes')
    a=p.parse_args()
    selection=json.loads(Path(a.selection).read_text())
    outcomes=json.loads(Path(a.outcomes).read_text()) if a.outcomes else None
    export_decision(a.run_root,a.output,selection,outcomes)


if __name__=='__main__':main()
