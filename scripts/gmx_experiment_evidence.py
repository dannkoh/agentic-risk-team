#!/usr/bin/env python3
"""Build an offline experiment evidence inventory from the verified GMX audit.

This does not train a model or imply that the selected audit episodes form a
representative cohort. Request-time fields and eventual outcomes are separate.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / '.local/gmx-audit/v2'
OUT = ROOT / '.local/gmx-recovery/experiment'


def dump(value):
    return json.dumps(value, indent=2, sort_keys=True) + '\n'


def usd(raw):
    with localcontext() as context:
        context.prec = 100
        return format(Decimal(str(raw)) / Decimal(10**30), 'f')


def source(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(ROOT)), 'bytes': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest()}


def earlier_account_inventory(cohort):
    inventories = []
    for label in ('closed_2023', 'liquidated_2024'):
        path = ROOT / '.local/gmx-recovery/earlier-accounts' / (label + '-positions.json')
        collection = json.loads(path.read_text())
        rows = sorted(collection['rows'], key=lambda row: (row['block'], row['id']))
        assert collection['complete_indexed_query']
        assert collection['before_count'] == collection['after_count'] == len(rows)
        assert collection['page_lengths'][-1] == 0
        assert len({(r['positionKey'], r['block']) for r in rows}) == len(rows), 'Native ordering needed for a tie'
        cutoff = min(r['timestamp'] for r in cohort[label])
        assert not any(r['timestamp'] == cutoff for r in rows), 'Resolve request-time boundary ties'
        states, before_states, openings, closures = {}, {}, 0, 0
        for row in rows:
            prior = states.get(row['positionKey'])
            before = int(prior['sizeInUsd']) if prior else 0
            assert row['type'] in ('increase', 'decrease')
            after = int(row['sizeInUsd'])
            assert before + int(row['sizeDeltaUsd']) * (1 if row['type'] == 'increase' else -1) == after
            assert after >= 0
            if prior is None:
                assert row['type'] == 'increase' and after == int(row['sizeDeltaUsd'])
            openings += before == 0 and after > 0
            closures += before > 0 and after == 0
            states[row['positionKey']] = row
            if row['timestamp'] < cutoff:
                before_states[row['positionKey']] = row
        selected = lambda values: [row for _, row in sorted(values.items()) if int(row['sizeInUsd']) > 0]
        inventories.append({
            'episode_id': label, 'account': collection['account'],
            'account_scope': 'Arbitrum GMX V2 indexed positions only',
            'history_from_utc': datetime.fromtimestamp(rows[0]['timestamp'], timezone.utc).isoformat(),
            'history_through_utc': datetime.fromtimestamp(rows[-1]['timestamp'], timezone.utc).isoformat(),
            'position_change_rows': len(rows), 'position_keys': len(states),
            'inferred_openings': openings, 'inferred_closures': closures,
            'integer_size_transitions_passed': len(rows),
            'complete_indexed_query': True, 'native_order_ties': 0,
            'before_order_open_positions': selected(before_states),
            'after_episode_open_positions': selected(states),
            'full_account_equity_verified': False, 'source': source(path),
        })
    return inventories


def position_history():
    locations = [
        ('eth', ROOT / '.local/gmx-recovery/earlier-accounts/closed_2023-positions.json'),
        ('avax', ROOT / '.local/gmx-recovery/earlier-accounts/liquidated_2024-positions.json'),
        ('pepe', ROOT / '.local/gmx-recovery/accounts/pepe-positions.json'),
        ('btc', ROOT / '.local/gmx-recovery/accounts/btc-positions.json'),
    ]
    receipt_paths = [AUDIT / 'receipts.json'] + [
        ROOT / '.local/gmx-recovery/accounts' / name
        for name in ('anchor-receipts.json', 'extra-receipts.json')]
    receipts = {}
    for path in receipt_paths:
        for item in json.loads(path.read_text()):
            receipt = item.get('result', item)
            if receipt and receipt.get('transactionHash'):
                receipts[receipt['transactionHash']] = receipt
    rows_out = []
    keys, accounts, lifecycle_total = set(), set(), 0
    fields = ('id type orderKey positionKey account market collateralToken isLong sizeInUsd '
              'sizeInTokens sizeDeltaUsd sizeDeltaInTokens collateralAmount collateralTokenPriceMin '
              'collateralDeltaAmount executionPrice basePnlUsd feesAmount block timestamp').split()
    for case, path in locations:
        collection = json.loads(path.read_text())
        assert collection.get('complete', collection.get('complete_indexed_query'))
        rows = collection['rows']
        assert collection['before_count'] == collection['after_count'] == len(rows)
        ties = Counter((r['positionKey'], r['block']) for r in rows)
        for row in rows:
            if ties[row['positionKey'], row['block']] > 1:
                assert row['id'] in receipts, 'Receipt order required for a same-position block tie'
        def order(row):
            receipt = receipts.get(row['id'])
            return (row['block'], int(receipt['transactionIndex'], 16) if receipt else -1, row['id'])
        last, lifecycle = {}, {}
        for row in sorted(rows, key=order):
            key = row['positionKey']
            before = int(last[key]['sizeInUsd']) if key in last else 0
            after = int(row['sizeInUsd'])
            assert row['type'] in ('increase', 'decrease')
            assert before + int(row['sizeDeltaUsd']) * (1 if row['type'] == 'increase' else -1) == after
            if before == 0 and after > 0:
                lifecycle[key] = key + ':' + row['orderKey']
                lifecycle_total += 1
            receipt = receipts.get(row['id'])
            result = {
                'recovery_account_case': case,
                'utc': datetime.fromtimestamp(row['timestamp'], timezone.utc).isoformat(),
                'inferred_lifecycle_id': lifecycle.get(key),
                'native_transaction_index': int(receipt['transactionIndex'], 16) if receipt else None,
                'same_position_same_block_tie': ties[key, row['block']] > 1,
            }
            result.update({field: row[field] for field in fields})
            rows_out.append(result)
            last[key] = row
            keys.add(key)
            accounts.add(row['account'].lower())
    assert len(rows_out) == len({row['id'] for row in rows_out}) == 8069
    assert len(keys) == 96 and len(accounts) == 4 and lifecycle_total == 3427
    notes = {
        'rows': len(rows_out), 'accounts': len(accounts), 'position_keys': len(keys),
        'inferred_lifecycles': lifecycle_total, 'integer_size_transitions_verified': len(rows_out),
        'scope': 'Four Arbitrum GMX V2 addresses through their different selected episode end times',
        'units': {
            'USD fields': 'Native integer strings, 30 decimal places',
            'token amounts': 'Native integers; token decimals are required',
            'executionPrice and collateralTokenPriceMin': 'Native GMX price scaling; not human USD prices',
            'timestamp': 'Unix seconds',
        },
        'ordering': 'Per-account block order; all same-position/same-block ties use observed transaction indices. Other absent receipt indices remain null. This is not a claim of full native ordering for unrelated changes within a block.',
        'usage': 'Raw historical state changes, not a model feature table. Executed prices, resulting states and PnL must not become earlier decision inputs.',
        'liquidation_labels': 'A decrease or zero size alone does not identify a liquidation; order/event evidence is required.',
        'sources': [source(path) for _, path in locations] + [source(path) for path in receipt_paths],
    }
    return rows_out, notes


def describe_history(rows):
    groups = {}
    for row in rows:
        groups.setdefault(row['inferred_lifecycle_id'], []).append(row)
    lifecycles = []
    for identifier, events in groups.items():
        opening = events[0]
        terminal = next((r for r in events if int(r['sizeInUsd']) == 0), None)
        collateral_usd = None
        leverage = None
        if opening['collateralTokenPriceMin'] is not None:
            collateral_raw = int(opening['collateralAmount']) * int(opening['collateralTokenPriceMin'])
            collateral_usd = usd(collateral_raw)
            if collateral_raw > 0:
                with localcontext() as context:
                    context.prec = 50
                    leverage = format(Decimal(opening['sizeInUsd']) / Decimal(collateral_raw), 'f')
        lifecycles.append({
            'inferred_lifecycle_id': identifier,
            'recovery_account_case': opening['recovery_account_case'],
            'account': opening['account'], 'market': opening['market'],
            'position_key': opening['positionKey'], 'is_long': opening['isLong'],
            'opened_timestamp': opening['timestamp'],
            'closed_timestamp': terminal['timestamp'] if terminal else None,
            'observed_closed': terminal is not None,
            'observed_duration_seconds': terminal['timestamp'] - opening['timestamp'] if terminal else None,
            'opening_stored_size_usd': usd(opening['sizeInUsd']),
            'opening_collateral_usd_at_recorded_min_price': collateral_usd,
            'opening_stored_size_to_collateral_ratio': leverage,
            'position_change_rows': len(events),
            'liquidation_label': None,
            'scope': 'Indexed lifecycle reconstruction; no individual full-settlement or model-eligibility certification',
        })
    descriptive = []
    for case in ('eth', 'avax', 'pepe', 'btc'):
        items = [x for x in lifecycles if x['recovery_account_case'] == case]
        closed = [x for x in items if x['observed_closed']]
        durations = [x['observed_duration_seconds'] for x in closed]
        assert all(x >= 0 for x in durations)
        descriptive.append({
            'recovery_account_case': case,
            'position_change_rows': sum(x['position_change_rows'] for x in items),
            'inferred_lifecycles': len(items), 'observed_closed': len(closed),
            'still_open_at_case_cutoff': len(items) - len(closed),
            'median_closed_duration_seconds': statistics.median(durations),
            'maximum_closed_duration_seconds': max(durations),
            'distinct_markets': len({x['market'] for x in items}),
        })
    assert len(lifecycles) == 3427 and sum(x['observed_closed'] for x in lifecycles) == 3422
    return lifecycles, descriptive


def build():
    cohort = json.loads((AUDIT / 'cohort.json').read_text())['data']
    audit = json.loads((AUDIT / 'analysis.json').read_text())
    assert audit['checks']['failed'] == []
    candidates, episodes = [], []
    for episode in audit['episodes']:
        if not episode['is_crypto']:
            continue
        actions = cohort[episode['episode']]
        by_order = {}
        for row in actions:
            by_order.setdefault(row['orderKey'], []).append(row)
        last_state = None
        count = 0
        terminal_rows = [r for r in actions if r['eventName'] == 'OrderExecuted']
        terminal = max(terminal_rows, key=lambda row: row['timestamp'])
        for position_event in episode['cycle']:
            event_rows = by_order[position_event['order_key']]
            executions = [r for r in event_rows if r['eventName'] == 'OrderExecuted']
            assert len(executions) == 1
            execution = executions[0]
            if position_event['event'] == 'PositionIncrease':
                creations = [r for r in event_rows if r['eventName'] == 'OrderCreated']
                assert len(creations) == 1
                request = creations[0]
                # These seven audit orders have no intervening amendment. Do not
                # silently reuse this rule for the full population of orders.
                assert not any(r['eventName'] == 'OrderUpdated' for r in event_rows)
                assert request['timestamp'] < execution['timestamp']
                raw_position = position_event['raw_position']
                assert int(raw_position['sizeDeltaUsd']) > 0
                before = (str(last_state['raw_position']['sizeInUsd'])
                          if last_state else '0')
                assert (int(before) + int(raw_position['sizeDeltaUsd'])
                        == int(raw_position['sizeInUsd']))
                assert request['sizeDeltaUsd'] == raw_position['sizeDeltaUsd']
                if last_state:
                    previous_execution = next(
                        row for row in by_order[last_state['order_key']]
                        if row['eventName'] == 'OrderExecuted')
                    assert previous_execution['timestamp'] < request['timestamp']
                candidate = {
                    'decision_id': execution['orderKey'],
                    'episode_id': episode['episode'],
                    'account': request['account'],
                    'market': request['marketAddress'],
                    'index_symbol': episode['index_symbol'],
                    'inputs': {
                        'information_cutoff_timestamp': request['timestamp'],
                        'direction': 'long' if request['isLong'] else 'short',
                        'requested_size_delta_usd': usd(request['sizeDeltaUsd']),
                        'requested_collateral_delta_raw': request['initialCollateralDeltaAmount'],
                        'collateral_token': request['initialCollateralTokenAddress'],
                        'existing_selected_position_notional_usd': usd(before),
                        'order_type': request['orderType'],
                    },
                    'observed_outcome': {
                        'definition': 'selected position lifecycle outcome under observed subsequent actions',
                        'assessment_timestamp': terminal['timestamp'],
                        'position_liquidated': episode['liquidated'],
                        'seconds_from_execution_to_terminal_event':
                            terminal['timestamp'] - execution['timestamp'],
                        'counterfactual_outcome': None,
                    },
                    'provenance': {
                        'request_event_id': request['id'],
                        'execution_event_id': execution['id'],
                        'observed_execution_timestamp': execution['timestamp'],
                        'terminal_event_id': terminal['id'],
                        'prior_position_event_transaction': last_state['tx'] if last_state else None,
                        'selected_position_opening_basis':
                            'prior observed state' if last_state else 'audited complete position opening',
                    },
                    'eligibility': {
                        'audit_case_only': True,
                        'representative_training_cohort': False,
                        'full_experiment_ready': False,
                        'input_scope': 'request plus selected-position notional; market and account inputs require recovery joins',
                        'outcome_scope': 'observed lifecycle; no fixed forecast horizon or independent account return',
                    },
                }
                assert candidate['observed_outcome']['assessment_timestamp'] > request['timestamp']
                candidates.append(candidate)
                count += 1
            last_state = position_event
        episodes.append({
            'episode_id': episode['episode'], 'account': episode['account'],
            'index_symbol': episode['index_symbol'], 'market': episode['market'],
            'opened_utc': episode['opened_utc'], 'closed_utc': episode['closed_utc'],
            'duration_seconds': episode['duration_seconds'],
            'observed_executions': episode['executions'],
            'gate_candidate_count': count, 'observed_liquidation': episode['liquidated'],
            'settlement_scope': 'see original audit; claimable funding and custody remain separate',
            'representative_training_cohort': False,
        })
    assert len(candidates) == len({r['decision_id'] for r in candidates}) == 7
    assert len(episodes) == 4
    assert sum(e['observed_liquidation'] for e in episodes) == 2
    forbidden = {'executionPrice', 'pnlUsd', 'position_liquidated', 'max_observed_leverage'}
    assert not any(forbidden.intersection(row['inputs']) for row in candidates)
    summary = {
        'evidence_type': 'selected observed audit cases, not a trained experiment',
        'crypto_episodes': len(episodes), 'distinct_audited_accounts': len({e['account'] for e in episodes}),
        'observed_executions': sum(e['observed_executions'] for e in episodes),
        'exposure_increase_candidates': len(candidates),
        'lifecycle_groups': len(episodes),
        'observed_liquidations': sum(e['observed_liquidation'] for e in episodes),
        'full_experiment_ready': False,
        'trained_models': 0, 'policy_performance_estimates': 0,
        'sources': [source(AUDIT / 'cohort.json'), source(AUDIT / 'analysis.json')],
        'limitations': [
            'Auditor-selected cases are enriched for particular outcomes and are not representative.',
            'Repeated increases share one lifecycle outcome and cannot be treated as independent episodes.',
            'The request cutoff precedes execution; no execution price or realised outcome is an input.',
            'Inputs require complete concurrent exposure, historical market and applicable charge/rule joins.',
            'Observed lifecycle outcomes include subsequent trader actions and are not intervention outcomes.',
            'No forecast horizon, monitor cadence, model or threshold is selected from these four cases.',
        ],
    }
    earlier = earlier_account_inventory(cohort)
    summary['earlier_account_size_transitions_passed'] = sum(row['integer_size_transitions_passed'] for row in earlier)
    return {'gate-candidates.json': candidates, 'episodes.json': episodes,
            'earlier-account-inventory.json': earlier, 'summary.json': summary}


def outputs():
    values = build()
    payloads = {name: dump(value) for name, value in values.items()}
    import io
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=list(values['episodes.json'][0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(values['episodes.json'])
    payloads['episodes.csv'] = stream.getvalue()
    history, notes = position_history()
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=list(history[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(history)
    payloads['position-history.csv'] = stream.getvalue()
    payloads['position-history-notes.json'] = dump(notes)
    lifecycles, descriptive = describe_history(history)
    payloads['inferred-lifecycles.json'] = dump(lifecycles)
    payloads['descriptive-summary.json'] = dump(descriptive)
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=list(descriptive[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(descriptive)
    payloads['descriptive-summary.csv'] = stream.getvalue()
    return payloads


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify existing outputs without writing or network access')
    args = parser.parse_args()
    payloads = outputs()
    if args.check:
        for name, expected in payloads.items():
            assert (OUT / name).read_text() == expected, 'Output differs: ' + name
    else:
        OUT.mkdir(parents=True, exist_ok=True)
        for name, data in payloads.items():
            (OUT / name).write_text(data)
    print(('Verified' if args.check else 'Built') + ' 8,069 history rows and 7 audit candidate decisions; no model or replay results.')


if __name__ == '__main__':
    main()
