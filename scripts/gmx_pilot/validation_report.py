"""Readable, bounded summaries of completed partitioned accounting validation runs.

No source acquisition or economic replay. Financial sums use Decimal; example
holdings are reconstructed from the saved journal, never inferred from outcomes.
"""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path

import pyarrow.parquet as pq

from .report import _csv, _number, _table, _utc

D = Decimal
ORIGINAL = frozenset(('10000', '50000', '250000'))
LOWER = frozenset(('500', '2500'))
IDS = ('window_id', 'scenario_id')
TOL = D('1e-18')


def decimal(value):
    return D(str(value)) if value is not None else D(0)


def serial(value):
    if isinstance(value, D):
        return str(value)
    if isinstance(value, dict):
        return {k: serial(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serial(v) for v in value]
    return value


def save(path, value):
    path.write_text(json.dumps(serial(value), sort_keys=True, indent=2) + '\n')


def read_json(path, default=None):
    return json.loads(path.read_text()) if path.is_file() else default


def cohort(capital):
    value = str(D(str(capital)).normalize())
    # Decimal.normalize may choose scientific notation; membership is numeric.
    if D(value) in {D(x) for x in ORIGINAL}:
        return 'original_nine'
    if D(value) in {D(x) for x in LOWER}:
        return 'additional_six'
    raise ValueError(f'Unexpected capital {capital}')


class Tables:
    """Known completed-run table paths only; never recursively glob old runs."""
    def __init__(self, root):
        self.root = Path(root)
        self._paths = {}
        self.manifest = read_json(self.root / 'run-manifest.json')
        if not self.manifest or self.manifest.get('status') != 'complete':
            raise ValueError(f'Run has no complete manifest: {self.root}')

    def paths(self, name, required=True):
        if name in self._paths:
            return self._paths[name]
        inventory = self.manifest.get('tables')
        if inventory is not None and name in inventory:
            files = []
            for entry in inventory.get(name, []):
                relative = entry['path'] if isinstance(entry, dict) else entry
                path = self.root / relative
                if Path(relative).is_absolute() or self.root.resolve() not in path.resolve().parents:
                    raise ValueError('Output part escapes its completed run directory')
                if not path.is_file():
                    raise ValueError(f'Missing manifest-listed output part {relative}')
                if isinstance(entry, dict) and 'rows' in entry and pq.ParquetFile(path).metadata.num_rows != entry['rows']:
                    raise ValueError(f'Output part row count changed: {relative}')
                if isinstance(entry, dict) and 'bytes' in entry and path.stat().st_size != entry['bytes']:
                    raise ValueError(f'Output part byte count changed: {relative}')
                files.append(path)
            if len(set(files)) != len(files):
                raise ValueError('Duplicate manifest-listed output part')
            if required and not files:
                raise ValueError(f'Missing completed output table {name}')
            self._paths[name] = files
            return files
        direct = self.root / (name + '.parquet')
        folder = self.root / name
        if direct.is_file() and folder.exists():
            raise ValueError(f'Ambiguous flat and partitioned table: {name}')
        files = [direct] if direct.is_file() else sorted(folder.glob('part-*.parquet'))
        if not files and required:
            raise ValueError(f'Missing completed output table {name}')
        self._paths[name] = files
        return files

    def rows(self, name, columns=None, required=True):
        for path in self.paths(name, required):
            reader = pq.ParquetFile(path)
            selected = None if columns is None else [x for x in columns if x in reader.schema_arrow.names]
            for batch in reader.iter_batches(batch_size=4096, columns=selected):
                yield from batch.to_pylist()

    def count(self, name):
        return sum(pq.ParquetFile(p).metadata.num_rows for p in self.paths(name))


def aggregate_scenarios(summaries):
    """One row per capital/regime, preserving window-reset denominators."""
    grouped = defaultdict(list)
    seen = set()
    for row in summaries:
        key = (row['window_id'], row['scenario_id'])
        if key in seen:
            raise ValueError(f'Duplicate window/scenario summary: {key}')
        seen.add(key)
        grouped[(str(row['capital']), row['regime'])].append(row)
    result = []
    for (capital, regime), rows in sorted(grouped.items(), key=lambda kv: (D(kv[0][0]), kv[0][1])):
        r = dict(capital=capital, regime=regime, scenario_id=rows[0]['scenario_id'],
            scenario_cohort=cohort(capital), window_scenarios=len(rows),
            distinct_account_addresses=len({x['account'] for x in rows}),
            censored_window_scenarios=sum(bool(x.get('censored')) for x in rows),
            exhausted_window_scenarios=sum(bool(x.get('exhausted')) for x in rows))
        for name in ('admissions', 'rejections', 'noops', 'executions', 'funding_postings',
                     'increase_requests', 'executed_reductions', 'source_liquidation_instructions',
                     'forced_exits', 'active_minutes', 'commission', 'funding', 'realised', 'unrealised'):
            r[name] = sum((decimal(x.get(name)) for x in rows), D(0))
        r['summed_reset_window_equity_change'] = sum((decimal(x['equity'])-D(capital) for x in rows), D(0))
        r['largest_single_window_drawdown'] = max(decimal(x.get('max_drawdown')) for x in rows)
        r['peak_observed_account_leverage'] = max((decimal(x['peak_leverage']) for x in rows if x.get('peak_leverage') is not None), default=None)
        r['lowest_window_equity'] = min(decimal(x['min_equity']) for x in rows)
        r['lowest_final_initial_headroom'] = min(decimal(x['available_margin']) for x in rows)
        r['lowest_final_maintenance_headroom'] = min(decimal(x['maintenance_headroom']) for x in rows)
        result.append(r)
    return result


JOURNAL_SCAN = ['window_id', 'scenario_id', 'capital', 'regime', 'account', 'event_type', 'kind',
                'status', 'reason', 'source_id', 'time_ms', 'source_time_ms', 'leg_id', 'asset',
                'side', 'requested_notional', 'fill_price', 'event_sequence', 'available_margin',
                'maintenance_headroom', 'equity', 'gross']


def journal_statistics(tables, scenario_ids):
    stats = defaultdict(Counter)
    reasons = Counter()
    candidates = {}
    scenario_bit = {s: 1 << i for i, s in enumerate(sorted(scenario_ids))}
    first_accept = first_reject = None
    for row in tables.rows('execution_journal', JOURNAL_SCAN):
        sid = row['scenario_id']
        if sid not in scenario_bit:
            raise ValueError('Journal scenario missing from summary')
        counter = stats[sid]
        counter['journal_rows'] += 1
        if row['event_type'] == 'margin_breach':
            counter['simulated_maintenance_events'] += 1
        if row['event_type'] == 'forced_exit':
            counter['forced_exit_leg_fills'] += 1
        if row['event_type'] != 'instruction':
            continue
        counter['instructions_reached'] += 1
        kind, status = row.get('kind'), row.get('status')
        counter[f'{kind}_{status}'] += 1
        reasons[(sid, kind, status, row.get('reason'))] += 1
        if kind == 'increase':
            counter['increase_requests'] += 1
            if status == 'accepted' and first_accept is None:
                first_accept = row
            if status == 'rejected' and first_reject is None:
                first_reject = row
            key = (row['window_id'], row['source_id'])
            item = candidates.setdefault(key, dict(window_id=key[0], source_id=key[1],
                source_time_ms=row.get('source_time_ms'), asset=row.get('asset'),
                side=row.get('side'), requested_notional=row.get('requested_notional'), accepted=0, rejected=0))
            if status in ('accepted', 'rejected'):
                item[status] |= scenario_bit[sid]
    differences = []
    for item in candidates.values():
        if item['accepted'] and item['rejected']:
            differences.append({**{k:v for k,v in item.items() if k not in ('accepted','rejected')},
                'accepted_scenarios': [s for s,b in scenario_bit.items() if item['accepted'] & b],
                'rejected_scenarios': [s for s,b in scenario_bit.items() if item['rejected'] & b]})
    differences.sort(key=lambda x: (x['source_time_ms'] or 0, x['window_id'], x['source_id']))
    return stats, [dict(scenario_id=k[0], kind=k[1], status=k[2], reason=k[3], count=v)
                   for k,v in sorted(reasons.items(), key=lambda x: str(x[0]))], differences, first_accept, first_reject


def position_statistics(tables, summaries):
    by_run = {(x['window_id'], x['scenario_id']): x for x in summaries}
    stats = defaultdict(Counter)
    loss = None
    for row in tables.rows('position_summary'):
        key = (row['window_id'], row['scenario_id'])
        summary = by_run[key]
        if not int(row.get('fills') or 0):
            stats[row['scenario_id']]['never_filled_constituent_rows'] += 1
            continue
        s = stats[row['scenario_id']]
        s['traded_constituent_rows'] += 1
        gross = decimal(row['realised'])+decimal(row['unrealised'])
        net = decimal(row['net_pnl'])
        s['gross_positive_constituents'] += gross > 0
        s['gross_negative_constituents'] += gross < 0
        s['net_positive_constituents'] += net > 0
        s['net_negative_constituents'] += net < 0
        s['open_at_boundary_constituents'] += decimal(row['qty']) != 0
        s['gross_trading_pnl'] += gross
        for field in ('commission', 'funding', 'net_pnl'):
            s[field] += decimal(row[field])
        if net < 0 and decimal(summary['min_equity']) > 0 and not int(summary.get('forced_exits') or 0):
            s['net_loss_constituents_account_solvent_at_recorded_checks'] += 1
            if loss is None or (decimal(row['capital']),-net) > (decimal(loss['capital']),-decimal(loss['net_pnl'])):
                loss = row
    return [dict(scenario_id=sid, **dict(c)) for sid,c in sorted(stats.items())], loss


def _pre(row):
    raw = row.get('pre_decision_json')
    if not raw:
        return None
    value = json.loads(raw) if isinstance(raw, str) else raw
    account = value.get('account', value.get('snapshot'))
    prices = value.get('prices')
    if not isinstance(account, dict) or not isinstance(prices, dict):
        raise ValueError('pre_decision_json requires account snapshot and prices')
    return dict(value, account=account, prices=prices)


def _positions(legs, prices):
    result = []
    for leg in sorted(legs.values(), key=lambda x: x['leg_id']):
        if not leg['qty']:
            continue
        if leg['asset'] not in prices:
            raise ValueError('Missing known valuation for held constituent')
        price = decimal(prices[leg['asset']])
        result.append(dict(leg, price=price, marked_notional=abs(leg['qty'])*price,
            unrealised=leg['qty']*(price-leg['entry']),
            net_pnl=leg['realised']+leg['qty']*(price-leg['entry'])+leg['funding']-leg['commission']))
    return result


def decision_example(row, legs, config, source=None):
    """Known state and hypothetical acceptance separated from later outcomes."""
    pre = _pre(row)
    if pre is None:
        return None
    account = pre['account']
    positions = _positions(legs, pre['prices'])
    gross = sum((x['marked_notional'] for x in positions), D(0))
    unrealised = sum((x['unrealised'] for x in positions), D(0))
    if abs(gross-decimal(account['gross'])) > TOL or abs(unrealised-decimal(account['unrealised'])) > TOL:
        raise ArithmeticError('Example holdings do not match saved pre-decision account')
    if abs(decimal(account['equity'])-decimal(account['cash'])-unrealised) > TOL:
        raise ArithmeticError('Pre-decision equity does not reconcile')
    time_ms = row['time_ms']
    valuation = pre.get('valuation_time_ms', row.get('valuation_time_ms'))
    if valuation is None or valuation > time_ms:
        raise ValueError('Example valuation is missing or in the future')
    if row.get('source_time_ms') is None or row['source_time_ms'] >= time_ms:
        raise ValueError('Source execution must precede its simulated decision')
    if row.get('latest_completed_at_ms') is not None and row['latest_completed_at_ms'] > time_ms:
        raise ValueError('Example includes a future completed candle')
    known = dict(time_ms=time_ms, utc=_utc(time_ms), valuation_time_ms=valuation,
        window_id=row['window_id'], scenario_id=row['scenario_id'], account_address=row['account'],
        capital=row['capital'], regime=row['regime'], account=account, prices=pre['prices'],
        existing_positions=positions,
        instruction={k:row.get(k) for k in ('source_id','source_time_ms','leg_id','asset','side','kind','requested_notional','order_quality','source_sequence')},
        ambiguity='Use the saved source ordering audit; derived order is not native proof.')
    if source:
        known['instruction'].update(source_size_change_usd=source.get('notional'),
            source_reduction_fraction=row.get('source_fraction',source.get('fraction')),
            full_close=source.get('full_close'))
        known['source_context_not_simulated_cash'] = {k:source.get(k) for k in
            ('source_id','source_time_ms','block','block_hash','transaction_hash','log_index','tx_index',
             'order_quality','protocol','pre_size_raw','post_size_raw','fraction','collateral_unit',
             'source_pre_collateral_raw','source_post_collateral_raw','gross_input_usd','collateral_usd',
             )}
        # Executed-source post-state is known only after source execution, before delayed simulation.
        known['source_context_availability'] = 'Executed-source observation at source_time_ms; not a backdated submitted order.'
    calculation = None
    if row.get('kind') == 'increase':
        n = decimal(row['requested_notional'])
        fee = n * D(config['commission'])
        price = decimal(pre['prices'][row['asset']])
        equity = decimal(account['equity'])-fee
        newgross = gross+n
        im = D(config['regimes'][row['regime']]['initial'])*newgross
        mm = D(config['regimes'][row['regime']]['maintenance'])*newgross
        existing=legs.get(row['leg_id'],{})
        before_qty=decimal(existing.get('qty'))
        before_entry=decimal(existing.get('entry'))
        proposed_qty=D(row['side'])*n/price
        after_qty=before_qty+proposed_qty
        after_entry=(abs(before_qty)*before_entry+n)/abs(after_qty)
        for field, expected in [('candidate_equity',equity), ('candidate_initial_margin',im)]:
            if row.get(field) is not None and abs(decimal(row[field])-expected)>TOL:
                raise ArithmeticError(f'Incorrect saved {field}')
        calculation = dict(requested_notional=n, assumed_fill_price=price,
            proposed_signed_quantity=proposed_qty, quantity_before=before_qty,
            entry_before=before_entry, quantity_after_if_accepted=after_qty,
            entry_after_if_accepted=after_entry, commission_if_accepted=fee,
            cash_if_accepted=decimal(account['cash'])-fee, equity_if_accepted=equity,
            gross_if_accepted=newgross, initial_margin_if_accepted=im,
            maintenance_margin_if_accepted=mm, initial_headroom_if_accepted=equity-im,
            maintenance_headroom_if_accepted=equity-mm,
            hard_constraint_pass=(not bool(account.get('exhausted')) and equity>=im),
            assumption='Entire requested increase at known opening quote, zero added slippage; no candidate source PnL or collateral added.')
    return dict(known_at_decision=known, calculated_from_known=calculation,
        source_provenance_not_feature_columns=dict(source_id=source.get('source_id'),
            raw_evidence_json=source.get('raw_evidence_json')) if source else None,
        observed_decision=dict(status=row.get('status'),reason=row.get('reason'),
            commission_charged=row.get('commission_delta'), event_sequence=row['event_sequence']),
        happened_later=None)


def _apply(legs, row):
    key = row.get('leg_id')
    if key is None:
        return
    leg = legs.setdefault(key, dict(leg_id=key, asset=row['asset'], side=int(row['side']),
        qty=D(0), entry=D(0), realised=D(0), commission=D(0), funding=D(0)))
    if leg['asset'] != row['asset'] or leg['side'] != int(row['side']):
        raise ValueError('Constituent identity changed in journal')
    if row.get('quantity_before') is not None and abs(leg['qty']-decimal(row['quantity_before']))>TOL:
        raise ArithmeticError('Noncontiguous constituent quantity in example journal')
    if row.get('quantity_after') is not None:
        leg['qty'] = decimal(row['quantity_after'])
    if row.get('entry_after') is not None:
        leg['entry'] = decimal(row['entry_after'])
    for total, delta in [('realised','realised_delta'), ('commission','commission_delta'), ('funding','funding_delta')]:
        leg[total] += decimal(row.get(delta))


def build_examples(tables, config, summaries, differences, first_accept, first_reject, loss):
    selected = {}
    if differences:
        added={w['id'] for w in config['windows'] if w.get('cohort')=='additional'}
        preferred=[d for d in differences if d['window_id'] in added] or differences
        d = preferred[0]
        pairs=[(a,r) for a in d['accepted_scenarios'] for r in d['rejected_scenarios']
               if a.split('_',1)[1]==r.split('_',1)[1]]
        if pairs:
            accepted,rejected=min(pairs,key=lambda p:(D(p[0].split('_',1)[1]),p))
        else:
            accepted,rejected=d['accepted_scenarios'][0],d['rejected_scenarios'][0]
        selected['proposed_increase'] = (d['window_id'], accepted, d['source_id'])
        selected['admission_rejection'] = (d['window_id'], rejected, d['source_id'])
    elif first_accept:
        selected['proposed_increase'] = (first_accept['window_id'],first_accept['scenario_id'],first_accept['source_id'])
    if 'admission_rejection' not in selected and first_reject:
        selected['admission_rejection'] = (first_reject['window_id'],first_reject['scenario_id'],first_reject['source_id'])
    runs = {v[:2] for v in selected.values()}
    if loss:
        runs.add((loss['window_id'],loss['scenario_id']))
    journals = defaultdict(list)
    for row in tables.rows('execution_journal'):
        key = (row['window_id'],row['scenario_id'])
        if key in runs:
            journals[key].append(row)
    needed_sources = {(r['window_id'],r['source_id']) for rows in journals.values()
                      for r in rows if r['event_type']=='instruction'}
    source = {(r['window_id'],r['source_id']):r for r in tables.rows('source_instructions')
              if (r['window_id'],r['source_id']) in needed_sources}
    summary_map = {(x['window_id'],x['scenario_id']):x for x in summaries}
    examples = {}
    later = None
    loss_observation = None
    proposal_key = selected.get('proposed_increase')
    for key, rows in sorted(journals.items()):
        rows.sort(key=lambda r:r['event_sequence'])
        if len({r['event_sequence'] for r in rows}) != len(rows):
            raise ValueError('Duplicate event sequence in selected scenario')
        legs = {}
        proposal_time = None
        proposal_leg = None
        for row in rows:
            if row['event_type']=='instruction' and _pre(row):
                example = decision_example(row,legs,config,source.get((row['window_id'],row['source_id'])))
                example['known_at_decision']['starting_convention']=summary_map[key].get('starting_convention')
                for label,wanted in selected.items():
                    if (key[0],key[1],row['source_id'])==wanted:
                        examples[label]=example
                positions=example['known_at_decision']['existing_positions']
                if positions and proposal_time is not None and row['time_ms']>proposal_time and later is None and any(p['leg_id']==proposal_leg for p in positions):
                    later=example
                if loss and key==(loss['window_id'],loss['scenario_id']) and positions and decimal(example['known_at_decision']['account']['equity'])>0 and decimal(example['known_at_decision']['account']['maintenance_headroom'])>0:
                    worst=min(positions,key=lambda p:p['net_pnl'])
                    if worst['net_pnl']<0 and (loss_observation is None or worst['net_pnl']<loss_observation['observed_position']['net_pnl']):
                        loss_observation=dict(example,observed_position=worst,
                            selection='Most negative observed constituent contribution in a selected solvent high-capital example journal; actual equity and headroom shown, no ML loss threshold defined.')
            if proposal_key and (key[0],key[1],row.get('source_id'))==proposal_key and row.get('status')=='accepted':
                proposal_time=row['time_ms']
                proposal_leg=row['leg_id']
            _apply(legs,row)
        for example in list(examples.values())+[x for x in (later,loss_observation) if x]:
            known=example['known_at_decision']
            if (known['window_id'],known['scenario_id'])==key:
                summary=summary_map[key]
                example['happened_later']={k:summary.get(k) for k in
                    ('end_ms','censored','starting_convention','equity','realised','unrealised','commission','funding','min_equity','max_drawdown','forced_exits','exhausted')}
                example['happened_later']['warning']='End-of-window outcome, not an input available at the earlier decision and not a chosen prediction horizon.'
    if later:
        examples['later_open_position']=later
    if loss_observation:
        examples['loss_with_positive_backing']=loss_observation
    missing={label:'No qualifying saved pre-decision observation; absence is not a fabricated example.'
             for label in ('proposed_increase','admission_rejection','later_open_position','loss_with_positive_backing') if label not in examples}
    return dict(examples=examples,missing=missing,
        purpose='Discussion material only; no final ML observation unit, label, horizon, threshold or policy.',
        selected_journal_runs=[dict(window_id=k[0],scenario_id=k[1],rows=len(v)) for k,v in sorted(journals.items())])


def render_example(name, example):
    known=example['known_at_decision']; account=known['account']; instruction=known['instruction']
    asset_direction=f'{instruction.get("asset")} {"long" if instruction.get("side")==1 else "short"}'
    if instruction.get('kind')=='increase':
        action=f'Proposed increase: {asset_direction}; requested increase notional {_number(instruction.get("requested_notional"))} USDT.'
    elif instruction.get('kind')=='source_liquidation':
        action=f'Observed source liquidation: {asset_direction}. The instruction closes its corresponding surviving simulated leg in full; '
        action+='a flat corresponding leg is a no-op. This is separate from simulated account-wide maintenance liquidation.'
    else:
        action=f'Observed source reduction: {asset_direction}; source dollar size change {_number(instruction.get("source_size_change_usd"))} USD. '
        action+=('It fully closes its corresponding surviving simulated leg.' if instruction.get('full_close') else
            f'Its source reduction fraction {_number(instruction.get("source_reduction_fraction"),8)} applies to that leg’s surviving simulated quantity.')
    rows=['# '+name.replace('_',' '),'',
        f'Window `{known["window_id"]}`, scenario `{known["scenario_id"]}`, account `{known["account_address"]}`. '
        f'Decision {_utc(known["time_ms"])}; valuation {_utc(known["valuation_time_ms"])}.', '',
        '## Known at that decision','',
        action+' '+
        f'Source execution {_utc(instruction.get("source_time_ms"))}; source `{instruction.get("source_id")}`.', '',
        'Known valuation quotes: '+', '.join(f'{asset} {_number(price,6)}' for asset,price in known['prices'].items())+
        '. Starting convention: `'+str(known.get('starting_convention','not recorded'))+'`.','',
        _table(['Cash','Equity','Gross','Initial margin','Maintenance margin','Initial headroom','Maintenance headroom'],
            [[_number(account.get(k)) for k in ('cash','equity','gross','initial_margin','maintenance_margin','available_margin','maintenance_headroom')]]),'',
        f'Existing simulated constituents: {len(known["existing_positions"])} open. '
        'The table shows at most 12 largest marked positions; all exact holdings remain in examples.json. '
        'Source collateral is not account cash.','',
        _table(['Leg','Asset/side','Quantity','Entry','Current price','Unrealised','Realised','Commission','Funding'],
            [[p['leg_id'],f'{p["asset"]}/{p["side"]}',_number(p['qty'],10),_number(p['entry'],6),
              _number(p['price'],6),_number(p['unrealised']),_number(p['realised']),
              _number(p['commission']),_number(p['funding'])] for p in sorted(known['existing_positions'],key=lambda p:p['marked_notional'],reverse=True)[:12]]),'',
        f'Saved instruction order quality: `{instruction.get("order_quality")}`. '+known['ambiguity'],'']
    source=known.get('source_context_not_simulated_cash',{})
    if source:
        rows += [f'Source context for this contemporaneous instruction: collateral unit `{source.get("collateral_unit")}`; '
            f'reported remaining source collateral valued in USD {_number(source.get("collateral_usd"),6)}, '
            f'gross source input valued in USD {_number(source.get("gross_input_usd"),6)}. '
            'These describe the executed GMX source leg, not deposits, available backing or fees in this '
            'simulation; raw pre/post amounts and native references remain in examples.json.','']
    if name=='later_open_position':
        rows += ['This is the surviving position immediately before a later source instruction. It provides '
            'an actual known-state observation for discussing hold/reduce/close; no alternative policy '
            'or outcome horizon is evaluated here.','']
    rows += ['## Calculated from known information','']
    calculation=example['calculated_from_known']
    if calculation:
        rows += [_table(['Quantity if accepted','Fee','Equity after fee','Gross after','Initial required','Initial headroom','Pass'],
            [[_number(calculation[k],10 if k=='proposed_signed_quantity' else 4) for k in
              ('proposed_signed_quantity','commission_if_accepted','equity_if_accepted','gross_if_accepted','initial_margin_if_accepted','initial_headroom_if_accepted')]+[str(calculation['hard_constraint_pass'])]]), '',
            f'The mapped constituent would have quantity {_number(calculation["quantity_after_if_accepted"],10)} '
            f'and weighted entry {_number(calculation["entry_after_if_accepted"],6)} after acceptance. '+
            ('This rejected candidate is hypothetical; no such fill occurred.' if example['observed_decision']['status']=='rejected' else
             'The accepted fill records this calculated change; it is not an additional trade.'), '',
            calculation['assumption'], '']
    else:
        rows += ['This observation is not an increase; no hypothetical admission calculation is added.', '']
    rows += [f'Observed decision: `{example["observed_decision"]["status"]}` / `{example["observed_decision"]["reason"]}`. '
             f'Actual commission charged: {_number(example["observed_decision"].get("commission_charged"))}.','',
        '## Later outcome — unavailable at the earlier decision','',
        '```json',json.dumps(serial(example['happened_later']),indent=2),'```','',
        'Exact values, complete source evidence and any source-collateral context are in `examples.json`. '
        'No prediction horizon or loss threshold is selected by this illustration.','']
    if example.get('observed_position'):
        p=example['observed_position']
        rows[2:2]=[f'At this observation, constituent `{p["leg_id"]}` contributes {_number(p["net_pnl"])} USDT '
            'including realised/unrealised PnL, funding and commission while the account retains positive '
            'equity and positive maintenance headroom. Read the actual backing amounts below; no arbitrary '
            '“ample” threshold is imposed.','']
    return '\n'.join(rows)


def build(out):
    with localcontext() as context:
        context.prec=100
        return _build(Path(out))


def _build(out):
    run=out/'expanded' if (out/'expanded').is_dir() else out
    tables=Tables(run)
    config=read_json(run/'config.json')
    segments=read_json(run/'segments.json',[])
    summaries=list(tables.rows('scenario_summary'))
    aggregates=aggregate_scenarios(summaries)
    expected={(str(c),r) for c in config['capitals'] for r in config['regimes']}
    if {(a['capital'],a['regime']) for a in aggregates} != expected:
        raise ValueError('Scenario cross product incomplete')
    expected_windows={s['window_id'] for s in segments}
    for a in aggregates:
        rows=[s for s in summaries if s['scenario_id']==a['scenario_id']]
        if {s['window_id'] for s in rows} != expected_windows:
            raise ValueError('Scenario missing selected/censored window records')
    stats,reasons,differences,first_accept,first_reject=journal_statistics(tables,{a['scenario_id'] for a in aggregates})
    for a in aggregates:
        a.update(stats[a['scenario_id']])
        for field in ('simulated_maintenance_events','forced_exit_leg_fills','decrease_filled',
                      'decrease_noop','source_liquidation_filled','source_liquidation_noop'):
            a.setdefault(field,0)
        if a.get('increase_accepted',0)!=a['admissions'] or a.get('increase_rejected',0)!=a['rejections']:
            raise ArithmeticError('Journal and summary admissions differ')
    position_stats,loss=position_statistics(tables,summaries)
    _csv(out/'scenario-summary.csv',aggregates)
    _csv(out/'per-window-scenarios.csv',summaries)
    window_cohorts={w['id']:w.get('cohort','original') for w in config['windows']}
    window_accounts={w['id']:w['account'] for w in config['windows']}
    _csv(out/'segment-eligibility.csv',[dict(s,window_cohort=window_cohorts[s['window_id']],
        account=window_accounts[s['window_id']]) for s in segments])
    cohort_rows=[]
    for label in sorted(set(window_cohorts.values())):
        for row in aggregate_scenarios([s for s in summaries if window_cohorts[s['window_id']]==label]):
            cohort_rows.append(dict(window_cohort=label,**row))
    _csv(out/'scenario-summary-by-window-cohort.csv',cohort_rows)
    _csv(out/'position-account-summary.csv',position_stats)
    _csv(out/'instruction-reasons.csv',reasons)
    _csv(out/'admission-differences.csv',differences, ['window_id','source_id','source_time_ms','asset','side','requested_notional','accepted_scenarios','rejected_scenarios'])
    pack=build_examples(tables,config,summaries,differences,first_accept,first_reject,loss)
    packroot=out/'example-pack';packroot.mkdir(exist_ok=True)
    save(packroot/'examples.json',pack)
    for name,example in pack['examples'].items():
        (packroot/(name+'.md')).write_text(render_example(name,example))
    (packroot/'README.md').write_text('# Actual validation examples\n\n'+pack['purpose']+'\n\n'+
        '\n'.join(f'- [{name.replace("_"," ")}]({name}.md)' for name in pack['examples'])+'\n\n'+
        '\n'.join(f'- {name}: {reason}' for name,reason in pack['missing'].items())+'\n\n'+
        'Known state, hypothetical post-cost calculations and later outcomes are separate in each example. '
        'See [exact values and provenance](examples.json). Selected examples are illustrative and outcome-aware; '
        'they are not the outcome-blind historical sample selection.\n')
    kinds=Counter();source_cohorts=Counter()
    for row in tables.rows('source_records',['kind','window_id']):
        kinds[row.get('kind')]+=1
        source_cohorts[window_cohorts[row['window_id']]]+=1
    instruction_cohorts=Counter();replayable_cohorts=Counter()
    for row in tables.rows('source_instructions',['window_id','fill_eligible']):
        label=window_cohorts[row['window_id']]
        instruction_cohorts[label]+=1
        replayable_cohorts[label]+=bool(row.get('fill_eligible'))
    instruction_count=tables.count('source_instructions')
    nonzero_count=sum(kinds.values())-kinds.get('context',0)
    excluded_nonzero=nonzero_count-instruction_count
    excluded_primary=sum(s.get('excluded_source_records',0) for s in segments)
    manifest=tables.manifest
    regression=read_json(out/'regression/comparison.json',{})
    text=['# Expanded GMX/Binance accounting validation','',
        f'The completed expanded run contains {len(expected_windows):,} separately reset windows across '
        f'{len({s["account"] for s in summaries}):,} distinct account addresses, '
        f'{instruction_count:,} source exposure instructions and {len(summaries):,} window/scenario runs. '
        'Accounts, source instructions, scenario variants and minute observations are different units. '
        'Related windows are not independent training examples.','',
        f'Backing now changes actual decisions: {len(differences):,} distinct source increases are accepted '
        'in some scenarios and rejected in others. The fixed accounting assumptions were not adjusted '
        'to obtain those differences. '+('The original nine-scenario regression remains equivalent.'
        if regression.get('status')=='passed' else 'See the saved original-run regression status below.'),'',
        'Window cohorts: '+ '; '.join(f'{label}: {sum(v==label for v in window_cohorts.values())} windows, '
            f'{source_cohorts[label]:,} primary observations, {replayable_cohorts[label]:,} normalized '
            'instructions retained for replay'
            for label in sorted(set(window_cohorts.values())))+'. '
        '[Financial summaries separated by original/additional windows](scenario-summary-by-window-cohort.csv).','',
        'Accounting assumptions are unchanged: original GMX executed sizes; Binance trade prices; strictly '
        'next-minute opening fills; 0.05% commission per actual fill; zero added slippage/surcharge; observed '
        'exact-time funding. Source collateral/PnL/fees do not enter simulated cash.','',
        '## Scenario results','',
        'Every row aggregates separately reset windows. Summed dollar equity change is neither a continuous '
        'portfolio curve nor an annual return. Drawdown is the largest individual-window drawdown.','']
    for label,title in [('original_nine','Original nine capital/margin scenarios'),('additional_six','Six additional lower-capital scenarios')]:
        chosen=[a for a in aggregates if a['scenario_cohort']==label]
        text += ['### '+title,'',_table(['Capital','Regime','Increase requests','Admit','Reject','Reduction fills','Flat no-ops','Source liquidation instructions','Maintenance events','Exhausted windows','Sum equity Δ','Max window drawdown'],
            [[a['capital'],a['regime'],a.get('increase_requests',0),int(a['admissions']),int(a['rejections']),
              a.get('decrease_filled',0),int(a['noops']),sum(a.get('source_liquidation_'+s,0) for s in ('filled','noop')),
              a.get('simulated_maintenance_events',0),a['exhausted_window_scenarios'],
              _number(a['summed_reset_window_equity_change']),_number(a['largest_single_window_drawdown'])] for a in chosen]),'']
    text += ['Table units: source-liquidation instructions include filled and flat no-op cases; the flat-no-op '
        'column includes both ordinary reductions and source liquidations. Maintenance events count account '
        f'breaches ({sum(a["simulated_maintenance_events"] for a in aggregates):,} across all variants), '
        f'not forced leg fills ({sum(a["forced_exit_leg_fills"] for a in aggregates):,}).','',
        f'{len(differences):,} distinct source increases have both an admission and a rejection across '
        'the saved scenarios. [Exact instruction comparison](admission-differences.csv). '
        'This reports actual differences without changing the requested sizes or refilling accounts.','',
        '[All scenario metrics](scenario-summary.csv) · [Every window](per-window-scenarios.csv) · '
        '[Position gains/losses and costs](position-account-summary.csv) · [Instruction/no-op reasons](instruction-reasons.csv)','',
        '## Counts and limits','',
        f'Before scenario replication: {sum(kinds.values()):,} primary observations − '
        f'{kinds.get("context",0):,} zero-size context observations = {nonzero_count:,} nonzero observations; '
        f'excluding {excluded_nonzero:,} nonzero observations in censored suffixes leaves '
        f'{instruction_count:,} normalized instructions. '
        f'{sum(bool(s.get("censor_reasons")) for s in segments):,} selected windows are censored. '
        f'Their {excluded_primary:,} excluded primary observations include '
        f'{excluded_primary-excluded_nonzero:,} context observations already counted above, so they are not subtracted twice. '
        'Scenario fills also depend on flat reductions, rejected increases and maintenance exits; they are '
        'not interchangeable with source instructions. Open boundary positions have incomplete outcomes. '
        '[Every selected account/window and its eligibility or censor reason](segment-eligibility.csv).','',
        'Position summaries count simulated source constituents separately in each window/scenario. '
        'Gross trading PnL is realised plus remaining unrealised PnL; net contribution adds signed funding '
        'and subtracts commission once. Positive account equity does not erase a losing constituent. '
        'The CSV distinguishes never-filled source legs, open boundary legs, and losing legs in accounts '
        'that remained solvent at the recorded checks.','',
        '## Readable examples','',
        '[Example pack](example-pack/README.md) separates known pre-decision holdings/account state, '
        'post-cost arithmetic and later outcomes. Positive backing is shown numerically rather than '
        'turned into a new loss limit or label threshold. Missing example types are stated explicitly.','',
        *_example_highlights(pack),
        '## Original-pilot verification','',
        *_focused_findings(out),
        '## Performance and verification','']
    memory=manifest.get('memory',{})
    if memory.get('peak_simultaneous_tree_rss_bytes') is not None:
        text += [f'Total run {_number(manifest.get("elapsed_seconds"),2)} seconds; replay '
            f'{_number(manifest.get("replay_seconds"),2)} seconds with {manifest.get("workers")} workers. '
            f'The sampled simultaneous process-RSS sum peaked at '
            f'{_number(D(memory["peak_simultaneous_tree_rss_bytes"])/(D(1024)**3),2)} GiB; '
            f'memory-pressure levels recorded: {memory.get("pressure_levels")}'
            +(' (normal)' if memory.get('pressure_levels')==[1] else '')+'. '
            'The RSS sum conservatively includes shared pages counted in multiple processes. '
            f'The run wrote {manifest.get("rows",{}).get("account_snapshots",0):,} account snapshots and '
            f'{_number(D(manifest.get("output_bytes",0))/D(10**9),2)} GB of output.','']
    manifest_link=str((run/'run-manifest.json').relative_to(out))
    text += [f'[Complete timings, buffers, output size and memory samples]({manifest_link}). '
        'Use simultaneous sampled process memory for a job-wide observation; separate parent/child '
        'high-water marks cannot be added into a measured simultaneous peak. Sampling may miss short peaks.','']
    independent=read_json(out/'expanded-verification/verification.json')
    if independent:
        text += [f'Independent expanded verification: `{independent.get("status")}`; '
            f'{len(independent.get("input_files",[])):,} input files, '
            f'{len(independent.get("output_parts",[])):,} output parts, '
            f'{len(independent.get("all_row_checks",[]))} whole-table checks and '
            f'{len(independent.get("exact_decimal_samples",[])):,} sampled Decimal-90 recalculations. '
            'Whole-table money-identity screens use the documented numerical tolerances; this is not '
            'an independent exact-Decimal replay of every minute. '
            '[Scope and results](expanded-verification/REPORT.md).','']
    active=decimal(manifest.get('active_account_scenario_minutes'))
    wall=decimal(manifest.get('replay_seconds'))
    if active>0 and wall>0:
        text += [f'At this measured workload mix, one million active scenario-minutes scales to '
            f'{_number(wall/active*D(1000000),2)} seconds of replay wall time. This is conditional engine/output '
            'work, not a population ETA: source resolution, event density, held legs, output volume, '
            'cache state and memory pressure can change it.','']
        text += [f'A ten-times illustration at the same mix would be about {len(expected_windows)*10:,} '
            f'windows, {len(summaries)*10:,} window/scenario runs and {int(active)*10:,} active scenario-minutes: '
            f'roughly {_number(wall*10/D(60),1)} minutes of replay and '
            f'{_number(D(manifest.get("output_bytes",0))*10/D(10**9),1)} GB of output. '
            'This excludes separate verification and is not a full-population ETA or authorization to run it. '
            'Broader source/market caches may exceed the 128-GiB job ceiling even with incremental output; '
            'a next run would need cohort batching and fresh memory/throughput measurement.','']
    support=[]
    for folder in (out,run,out/'regression',out/'focused-verification',out/'selection/frozen',out/'benchmarks',out/'expanded-verification'):
        if folder.exists():
            for name in ('verification.json','comparison.json','regression-comparison.json','input-verification.json','ordering-review.json',
                         'selection.json','selection-report.json','selected-windows.json','count-reconciliation.json','large-v1-example.md',
                         'configuration-clarification.json','summary.json','REPORT.md',
                         'expanded-ordering-ambiguities.md','preservation.json','tests.json'):
                p=folder/name
                if p.is_file() and p!=out/'REPORT.md':
                    target=p.relative_to(out)
                    if str(target) not in support:support.append(str(target))
    text += ['Supporting evidence: '+(' · '.join(f'[{p}]({p})' for p in support) or
        'No optional verification report was found by this reporter; inspect the completion manifest.'), '',
        'The original pilot and its outputs remain separate. Partition/file-byte changes are acceptable '
        'only when the regression comparison establishes source and economic record equivalence; any '
        'intentional ordering correction needs its own explicit changed-result explanation.','',
        'This is accounting validation, not model training or strategy performance. Source/account ordering '
        'uncertainty remains distinct from equal final outcomes; incomplete outcomes stay censored. '
        'The retained observed funding archives do not independently establish the provider’s complete '
        'historical settlement population. Choosing an ML observation unit, horizon, labels, split and '
        'controller policy remains the next discussion.','']
    (out/'REPORT.md').write_text('\n'.join(text))
    result=dict(status='reports_complete',expanded_run=str(run),scenario_rows=len(aggregates),
        window_scenarios=len(summaries),admission_difference_source_increases=len(differences),
        example_names=list(pack['examples']),missing_examples=pack['missing'],
        report_code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    save(out/'report-manifest.json',result)
    return result


def _example_highlights(pack):
    result=[]
    examples=pack['examples']
    accepted=examples.get('proposed_increase');rejected=examples.get('admission_rejection')
    if accepted and rejected:
        a=accepted['known_at_decision'];r=rejected['known_at_decision']
        if a['instruction']['source_id']==r['instruction']['source_id'] and a['window_id']==r['window_id']:
            result += [f'The example proposal requests {_number(a["instruction"]["requested_notional"],2)} USDT '
                f'of {a["instruction"]["asset"]} exposure: accepted in `{a["scenario_id"]}`, '
                f'rejected in `{r["scenario_id"]}`. The rejected scenario pays no fill commission; '
                'its hypothetical fee is shown only in the candidate calculation.','']
    loss=examples.get('loss_with_positive_backing')
    if loss:
        account=loss['known_at_decision']['account'];p=loss['observed_position']
        result += [f'At the selected open-position observation, one constituent contributes '
            f'{_number(p["net_pnl"],2)} USDT after funding/commission, while account equity is '
            f'{_number(account["equity"],2)} and maintenance headroom '
            f'{_number(account["maintenance_headroom"],2)} USDT. This is an actual loss alongside '
            'solvent backing, not a proposed loss-limit rule.','']
    return result


def _focused_findings(out):
    folder=out/'focused-verification'
    verified=read_json(folder/'verification-summary.json')
    rows=[]
    regression=read_json(out/'regression/comparison.json')
    if regression:
        rows += [f'Original ten-window/nine-scenario regression: `{regression.get("status")}`, '
            f'{sum(x.get("equal") is True for x in regression.get("tables",[]))}/'
            f'{len(regression.get("tables",[]))} source/economic tables equivalent. '
            'The comparison includes source/event identities and order; only runtime and insignificant '
            'trailing decimal zeros are excluded. [Exact comparison](regression/comparison.json).','']
    if verified:
        counts=read_json(folder/'count-reconciliation.json',{})
        inputs=read_json(folder/'input-verification.json',{})
        rows += [f'Focused original-run checks: `{verified.get("status")}`. '
            f'{verified.get("original_ordering_groups")} ordering groups, '
            f'{verified.get("groups_with_other_changing_positions_in_same_block")} groups with another '
            'changing position at the same block, and '
            f'{verified.get("unresolved_account_wide_sequences_in_original_groups")} unresolved account-wide sequences '
            'in those original groups. This proves supported derived order for those groups only.','',
            f'Original count reconciliation: {counts.get("primary_observations")} primary observations minus '
            f'{len(counts.get("zero_size_context",[]))} zero-size context observations = '
            f'{counts.get("exposure_instructions")} instructions; '
            f'{len(counts.get("same_six_noops_all_nine_scenarios",[]))} flat carry-in no-ops per scenario '
            'explain the instruction/fill difference. They are zero-fee no-ops, not rejected increases.','',
            f'Input coverage: {inputs.get("source_path_hash_pairs")} source path/hash pairs, '
            f'{inputs.get("prior_explicit_markers")} prior explicit markers; '
            f'{verified.get("independent_input_hashes_verified")} total source/market/manifest files independently '
            'rehashed. The missing serialized marker was not evidence that the V2 adapter skipped hash checks.','',
            '[Readable verification answers and large V1 admission/leverage/drawdown table](focused-verification/REPORT.md). '
            'The large drawdown is a decline from an earlier equity peak, not a loss of that amount from starting capital.','']
    if not rows:
        rows=['Original-pilot comparison/focused audit has not been supplied in this output root; no passed claim is inferred.','']
    return rows


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path)
    print(json.dumps(build(parser.parse_args().output),indent=2))
