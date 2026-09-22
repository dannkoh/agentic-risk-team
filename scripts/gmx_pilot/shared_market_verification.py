"""Generate real-source pre-trade/monitor examples through production consumers.

This inspection uses an ephemeral ledger and no model. It preserves every prior
result and does not assess policy returns or change simulation conventions.
"""
import argparse
from contextlib import ExitStack
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import resource
import time

from .data import save_json, serial
from .monitor_run import BASE, parser as runner_parser, prepare, pin
from .observations import ObservationService


def render_example(selected, catalog):
    """Readable comparison; exact decimals and full provenance stay in JSON."""
    pre, monitor = selected['pre_trade'], selected['monitor']
    market = monitor['market']
    observed = monitor['observation_time_ms']
    instant = datetime.fromtimestamp(observed/1000, timezone.utc).isoformat()
    definitions = {f['name']: f for f in catalog['features']}
    def number(value):
        return 'unavailable' if value is None else f'{float(value):,.8g}'
    def timestamp(at):
        return 'unavailable' if at is None else datetime.fromtimestamp(at/1000, timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    lines = [f'# Pre-trade and monitor examples: {instant}', '',
        'Both examples use an actual arriving GMX source instruction and the production observation service. No language model made a decision. The market description is identical; the pre-trade input adds the proposed instruction and a cloned-ledger hypothetical.', '',
        f'Shared observation: `{market["market_observation_id"]}`. Market: `{market["market"]}`. Source/spec identity: `{market["input_identity"]}`.', '',
        f'The payload supplies {market.get("feature_layout",{}).get("per_asset_vector_width","the declared")} feature slots per asset. This readable excerpt shows representative fields; the complete inputs and missingness are retained in JSON.', '',
        '| Market feature | BTC | ETH | Units |', '|---|---:|---:|---|']
    display={'close_1m','log_return_15m','log_return_24h','log_return_7d','log_return_365d',
        'distance_sma_50d','distance_sma_200d','distance_sma_52w','rsi_14_1d',
        'realized_variation_24h','range_location_24h','quote_volume_1h',
        'last_settled_funding_rate','settled_funding_sum_24h','settled_funding_sum_30d'}
    for cadence, row in market['assets']['BTC'].items():
        for name, value in row['values'].items():
            if name not in display:
                continue
            other = market['assets']['ETH'][cadence]['values'].get(name)
            lines.append(f'| {name} | {number(value)} | {number(other)} | {definitions[name]["unit"]} |')
    for row in market['cross_asset'].values():
        for name, value in row['values'].items():
            if name not in {'eth_btc_correlation_7d','eth_on_btc_beta_7d'}:
                continue
            lines.append(f'| {name} | {number(value)} | shared pair | {definitions[name]["unit"]} |')
    times = market['assets']['BTC']
    cadence_text='; '.join(f'{cadence}: {timestamp(row["observed_at_ms"])} UTC' for cadence,row in times.items() if cadence!='funding')
    lines += ['', f'Completed observation times — {cadence_text}. The latest BTC funding settlement is {timestamp(times["funding"].get("latest_settlement_ms"))} UTC; historical rate-window statistics are evaluated at the decision cutoff. Configured delay is an availability convention; measured historical publication latency is unknown.', '',
        f'Account: `{pre["account_id"]}`. Display values below are rounded; `examples.json` retains exact accounting decimals and full position/source identifiers.', '',
        '| Current account context, shared by both consumers | USDT or ratio |', '|---|---:|']
    for field in ('cash', 'equity', 'gross', 'initial_margin', 'maintenance_margin',
                  'available_margin', 'drawdown_dollars', 'remaining_room', 'leverage'):
        lines.append(f'| {field} | {number(monitor["account"][field])} |')
    lines += ['', '| Existing constituent | Direction | Quantity | Entry, USDT | Notional, USDT | PnL, USDT |',
              '|---|---|---:|---:|---:|---:|']
    for position in monitor['positions']:
        lines.append(f'| {position["asset"]} | {position["direction"]} | {number(position["qty"])} | {number(position["entry"])} | {number(position["marked_notional"])} | {number(position["unrealised"])} |')
    request = pre['source_instruction']
    delta = pre['hypothetical']['account_changes']
    lines += ['', '**Pre-trade assessment adds:**', '',
        f'- Proposed {request["kind"]}: {number(request["notional"])} USDT of {request["asset"]} {"long" if request["side"] == 1 else "short"}.',
        f'- Immediate accounting hypothetical accepted: {pre["hypothetical"]["accepted"]}; commission {number(delta["commission"])} USDT; initial-margin change {number(delta["initial_margin"])} USDT; equity change {number(delta["equity"])} USDT.',
        f'- Source identity: `{request["source_id"]}`; actual source execution {timestamp(request["source_time_ms"])} UTC, retrospective instruction arrival {instant}. Earlier intention is not observed.',
        '', '**Monitor assessment adds:** current individual positions, account equity/margin/drawdown, settled account payments, and review reason. The proposed instruction and its hypothetical belong to the pre-trade input. An initially flat simulation can receive a source reduction with no simulated position; that request remains visible rather than inventing a holding. Both consumers can retrieve feature history, completed-bar calculations, settled funding and eligible previous decisions through the same tools.', '',
        'Verification: the two market objects and observation references match exactly; their before-account states match; the hypothetical leaves the real ledger unchanged. Shared market storage contains no account or later-outcome data. Full observations and tool examples are in `examples.json`.']
    return '\n'.join(lines)+'\n'


def _check_market(market, definitions, expected_feature_count=None):
    """Assert actual delivered slots and time eligibility, including null slots."""
    declared={d['name'] for d in definitions if d.get('default')}
    layout=market['feature_layout']
    if expected_feature_count is not None and len(declared)!=expected_feature_count:
        raise AssertionError('The configured store does not declare the requested feature width.')
    pair={name:value for row in market['cross_asset'].values() for name,value in row['values'].items()}
    counts={}
    for asset,groups in market['assets'].items():
        values={name:value for row in groups.values() for name,value in row['values'].items()}
        if values.keys() & pair.keys() or set(values)|set(pair)!=declared:
            raise AssertionError('A consumer lost, duplicated or mixed per-asset and shared feature slots.')
        missing={name:reason for row in groups.values() for name,reason in row['missing'].items()}
        missing.update({name:reason for row in market['cross_asset'].values() for name,reason in row['missing'].items()})
        counts[asset]=dict(feature_slots=len(values)+len(pair),available=sum(v is not None for v in [*values.values(),*pair.values()]),
                           missing=len(missing),missing_reasons=missing)
    for group in [*market['cross_asset'].values(),*(row for groups in market['assets'].values() for row in groups.values())]:
        if group['available_at_ms'] is not None and group['available_at_ms']>market['observation_time_ms']:
            raise AssertionError('An unfinished or delayed observation escaped the boundary.')
        if group.get('latest_settlement_ms') is not None and group['latest_settlement_ms']+market['availability_delay_ms']>market['observation_time_ms']:
            raise AssertionError('An unavailable funding settlement escaped the boundary.')
    if layout['compact_distinct_values']!=sum(len(group['values']) for groups in market['assets'].values() for group in groups.values())+len(pair):
        raise AssertionError('The compact feature count does not match actual delivery.')
    return counts


def run(output, config, expected_feature_count=None, *, data_root=None,
        expanded=None, selection=None, coverage=None):
    output, config = Path(output).resolve(), Path(config).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output/'consumer-verification.json').exists():
        raise ValueError('Choose a new output directory; existing evidence is preserved.')
    began = time.perf_counter()
    arguments = ['--driver', 'fixture', '--out', str(output/'unused'), '--config', str(config)]
    for flag, value in [('data-root', data_root), ('expanded', expanded),
                        ('selection', selection), ('coverage', coverage)]:
        if value is not None:
            arguments.extend(['--'+flag, str(value)])
    args = runner_parser().parse_args(arguments)
    examples,starting_snapshots = [],[]
    with ExitStack() as stack:
        settings, _, factories, history, windows = prepare(args, stack)
        if history.shared_feature_reader is None:
            raise ValueError('This verification requires the shared market feature configuration.')
        catalog=history.feature_catalog()
        for factory, window in zip(factories, windows):
            tool = factory()
            observations = ObservationService(tool.engine, history, account=tool.account,
                run_id=tool.run_id, scenario=settings['scenario_id'], policy=settings['policy_id'], clock=tool)

            def capture(at, instruction):
                if any(example['window_id']==window['id'] for example in examples):
                    return
                prior = deepcopy(tool.engine.snapshot())
                pretrade = observations.pre_trade(instruction, at)
                monitor = observations.observe(at, review_reason={'purpose': 'same_time_consumer_inspection'})
                if pretrade['market'] != monitor['market']:
                    raise AssertionError('The two consumers received different shared market observations.')
                if pretrade['before']['account'] != monitor['account'] or tool.engine.snapshot() != prior:
                    raise AssertionError('A hypothetical changed the real ledger or used a different account state.')
                if not pretrade['market'].get('market_observation_id'):
                    raise AssertionError('The shared snapshot has no traceable observation identity.')
                delivered=_check_market(monitor['market'],catalog['features'],expected_feature_count)
                examples.append(dict(window_id=window['id'],evaluation_start_ms=window['start_ms'],
                    first_actual_instruction_ms=at,lag_from_evaluation_start_ms=at-window['start_ms'],
                    delivered_features=delivered,pre_trade=pretrade,monitor=monitor))

            tool.before_source = capture
            tool.advance_to(window['start_ms'])
            beginning=observations.observe(window['start_ms'],review_reason={'purpose':'evaluation_start_availability'})
            starting_snapshots.append(dict(window_id=window['id'],evaluation_start_ms=window['start_ms'],
                actual_source_instruction_at_start=any(e['kind']=='source' for e in tool._events.get(window['start_ms'],[])),
                delivered_features=_check_market(beginning['market'],catalog['features'],expected_feature_count),
                monitor=beginning,
                interpretation='Exact evaluation-start context. Later source instructions are excluded; paired pre-trade examples are captured only when an instruction actually arrives.'))
            times = [at for at, events in tool._events.items() if any(e['kind'] == 'source' for e in events)]
            for at in sorted(times):
                tool.advance_to(at)
                if any(example['window_id']==window['id'] for example in examples):
                    break
        if len(examples)!=len(windows):
            raise ValueError('A frozen development window has no eligible source instruction example.')
        selected = examples[0]
        observed = selected['monitor']['observation_time_ms']
        tools = dict(
            feature_catalog=catalog,
            selected_history=history.features('BTC', observation_time_ms=observed,
                start_ms=observed-24*3600000, end_ms=observed+24*3600000,
                columns=['log_return_15m', 'log_return_24h', 'distance_sma_50d']),
            settled_funding=history.funding_history('BTC', observed-24*3600000,
                                                    observed+24*3600000, observed))
        # The default feature summary is not a limit on supported investigation.
        # These use completed UTC daily closes, not 50/200 minute averages.
        daily = history.indicators('BTC', observed, 50*1440, interval_minutes=1440)
        stored_distance = selected['monitor']['market']['assets']['BTC']['day']['values']['distance_sma_50d']
        calculated_distance = daily['values']['close_to_mean_fraction']
        if (stored_distance is None or calculated_distance is None
                or abs(float(calculated_distance)-stored_distance) > 1e-10):
            raise AssertionError('Stored daily feature does not match an independent on-demand daily-close calculation.')
        later = windows[-1]['start_ms']
        two_hundred = history.indicators('BTC', later, 200*1440, interval_minutes=1440)
        if two_hundred['values']['sma_close'] is None:
            raise AssertionError('The later development window has sufficient source history for a 200-day calculation.')
        save_json(output/'on-demand-calculations.json', dict(
            at_example=dict(observation_time_ms=observed, completed_daily_50_bar=daily),
            separate_later_development_observation=dict(observation_time_ms=later,
                completed_daily_200_bar=two_hundred),
            interpretation='Two separate time-eligible investigations; the later calculation is not an input to the earlier decision. No parameter fitting or profitability evaluation.'))
        if any(row['time_ms'] > observed for row in tools['settled_funding']['rows']):
            raise AssertionError('A future funding settlement escaped the production tool boundary.')
        save_json(output/'examples.json', dict(examples=examples,tool_examples=tools))
        save_json(output/'t0-snapshots.json',dict(snapshots=starting_snapshots,
            interpretation='No future instruction is made available at evaluation start. Shared pair fields occur once per market snapshot and are referenced by both asset vectors.'))
        evidence = dict(status='passed', actual_model_calls=0,
            purpose='Exact evaluation-start availability plus production consumers at each first actual source instruction; no predictive or trading-quality evaluation.',
            checks=['same shared observation and reference at the same time',
                    'separate account state and proposed instruction/hypothetical context',
                    'hypothetical leaves actual ledger unchanged',
                    'all declared default feature slots delivered to both consumers with an explicit shared-pair mapping',
                    'actual t0 snapshot for every frozen evaluation window, with future instructions excluded',
                    'stored 50-day distance agrees with on-demand completed-daily calculation',
                    '200-day calculation works on a later development observation with sufficient history',
                    'market funding tool excludes future settlements'],
            window_id=selected['window_id'], observation_time_ms=observed,
            windows_checked=[dict(window_id=row['window_id'],evaluation_start_ms=row['evaluation_start_ms'],
                delivered_features=row['delivered_features']) for row in starting_snapshots],
            pre_trade_times=[dict(window_id=row['window_id'],first_actual_instruction_ms=row['first_actual_instruction_ms'],
                                 lag_from_evaluation_start_ms=row['lag_from_evaluation_start_ms']) for row in examples],
            feature_layout=selected['monitor']['market']['feature_layout'],
            market_observation_id=selected['monitor']['market']['market_observation_id'],
            source_instruction=selected['pre_trade']['source_instruction'],
            input_identity=settings['input_identity'], examples=pin(output/'examples.json'),starting_snapshots=pin(output/'t0-snapshots.json'),
            elapsed_seconds=time.perf_counter()-began,
            peak_process_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            code=pin(__file__))
        save_json(output/'consumer-verification.json', evidence)
        (output/'examples.md').write_text(render_example(selected, tools['feature_catalog']))
        for example in examples:
            (output/(example['window_id']+'-example.md')).write_text(render_example(example,catalog))
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--config', type=Path,
        default=Path(__file__).resolve().parents[2]/'configs/portfolio-monitor-shared-market.json')
    parser.add_argument('--expected-features',type=int,default=None,
                        help='Verify this many default slots per asset; older stores remain inspectable without an override.')
    parser.add_argument('--data-root', type=Path, help='Canonical dataset directory; defaults to the monitor runner setting.')
    parser.add_argument('--expanded', type=Path, help='Prepared accounting directory; defaults to the monitor runner setting.')
    parser.add_argument('--selection', type=Path, help='Frozen development-window selection JSON.')
    parser.add_argument('--coverage', type=Path, help='Finer execution-price coverage manifest JSON.')
    args = parser.parse_args()
    print(json.dumps(run(args.out, args.config, args.expected_features,
                         data_root=args.data_root, expanded=args.expanded,
                         selection=args.selection, coverage=args.coverage)))


if __name__ == '__main__':
    main()
