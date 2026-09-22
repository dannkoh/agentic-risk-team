"""Offline archive audit and observed-price integration of the execution adapter.

This driver consumes authenticated completed outputs; it never acquires data.
Test intervention times/quantities are deterministic software checks, not a policy.
"""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
import resource
import shlex
import time

import duckdb
import pyarrow.parquet as pq

from .data import Market, save_json, serial, sha
from .engine import Engine
from .accounting_context import accounting_context

D = Decimal
DAY = 86400000
BASE = Path('/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx')
DATA = Path('/Users/daniel/Datasets/gmx-arbitrum')
START = 1631491200000
NUM = re.compile(r'^-?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?$')


def utc(ms):
    return datetime.fromtimestamp(ms/1000, timezone.utc).isoformat(timespec='milliseconds')


def rows(con, sql, args=()):
    cur = con.execute(sql, args)
    return [dict(zip([d[0] for d in cur.description], row)) for row in cur.fetchall()]


def verify_file(path, expected):
    actual = sha(path)
    if actual != expected:
        raise ValueError(f'Input checksum mismatch: {path}')
    return dict(path=str(path), sha256=actual, bytes=Path(path).stat().st_size)


def numeric_equal(left, right):
    """Exact Decimal equality; only insignificant decimal-text zeroes differ."""
    if isinstance(left, str) and isinstance(right, str) and NUM.fullmatch(left) and NUM.fullmatch(right):
        return D(left) == D(right)
    return left == right


def compare_records(actual, expected):
    """Compare every engine-emitted field with the authenticated saved row."""
    issues = []
    if len(actual) != len(expected):
        issues.append(dict(kind='count', actual=len(actual), expected=len(expected)))
    compared = 0
    for i, (a, b) in enumerate(zip(actual, expected)):
        for k, v in serial(a).items():
            if k not in b or not numeric_equal(v, b[k]):
                issues.append(dict(row=i, field=k, actual=v, expected=b.get(k)))
            compared += 1
    return dict(pass_=not issues, rows=len(actual), fields_compared=compared, differences=issues[:20])


def inventory(root):
    """Stream all 5.3m originals once; retain a bounded 34-minute ETH tape only."""
    from gmx_binance_finer import archive_rows, HEADERS
    from .execution_tool import AggregateTradeTape
    manifest = root/'_control/reports/binance-finer-summary.json'
    summary = json.loads(manifest.read_text())
    pins = [dict(path=str(manifest), sha256=sha(manifest), bytes=manifest.stat().st_size)]
    reports = []
    # Historical requests only need these intervals. All retained rows in each
    # interval are passed to the tape, so a sparse selection is never called coverage.
    selected_intervals = [(START+2*3600000, START+(2*60+31)*60000),
                          (START+(15*60+59)*60000, START+(16*60+2)*60000)]
    tape_records, coverage, observed_queries = [], [], []
    for day in summary['days']:
        task = day['task']
        if task['product'] != 'binance_usdm_perpetual' or '/futures/um/' not in task['url']:
            raise ValueError('Finer source is not the declared USD-M perpetual archive')
        files = {Path(f['path']).suffix: f for f in day['files']}
        for f in day['files']:
            pins.append(verify_file(root/f['path'], f['sha256']))
        raw = files['.zip']
        checksum = (root/files['.CHECKSUM']['path']).read_text().split()[0]
        if checksum != raw['sha256']:
            raise ValueError('Official CHECKSUM does not match authenticated archive')
        prior = first = last = None
        count = ties = gaps = missing_ids = observed_seconds = 0
        last_second = None
        max_gap_ms = 0
        quiet_example = None
        # One bounded observed query per symbol-day, independent of account tests.
        effective = task['start_ms']+12345
        chosen, at_or_before = None, None
        query_records = []
        query_start, query_end = task['start_ms']+10000, task['start_ms']+20000
        for r in archive_rows(root/raw['path'], task):
            count += 1
            if first is None:
                first = r
            if prior is not None:
                if r['id'] <= prior['id'] or r['time_ms'] < prior['time_ms']:
                    raise ValueError('Archive ID/timestamp order failure')
                ties += r['time_ms'] == prior['time_ms']
                gap = r['id']-prior['id']-1
                gaps += gap > 0
                missing_ids += gap
                interval = r['time_ms']-prior['time_ms']
                max_gap_ms = max(max_gap_ms, interval)
                if quiet_example is None and interval > 1000 and not gap:
                    quiet_example = dict(previous_id=prior['id'], next_id=r['id'],
                        previous_time_ms=prior['time_ms'], next_time_ms=r['time_ms'],
                        elapsed_ms=interval, basis='consecutive native aggregate IDs within authenticated archive')
            if r['time_ms']//1000 != last_second:
                observed_seconds += 1
                last_second = r['time_ms']//1000
            rec = dict(asset=task['symbol'].removesuffix('USDT'), time_ms=r['time_ms'],
                       aggregate_id=r['id'], price=r['price_raw'], archive_csv_line=r['line'],
                       source_id=f"{raw['sha256']}:{r['id']}")
            if r['time_ms'] <= effective:
                at_or_before = rec
            elif chosen is None:
                chosen = rec
            if query_start <= r['time_ms'] < query_end:
                query_records.append(rec)
            if task['symbol'] == 'ETHUSDT' and task['start_ms'] == START:
                if any(lo <= r['time_ms'] < hi for lo, hi in selected_intervals):
                    tape_records.append(rec)
            prior = last = r
        stats = day['stats']
        expected = dict(aggregate_records=count, observed_seconds=observed_seconds,
            timestamp_ties=ties, agg_id_gap_count=gaps, missing_aggregate_ids=missing_ids,
            first_timestamp_ms=first['time_ms'], last_timestamp_ms=last['time_ms'])
        if any(stats[k] != v for k, v in expected.items()):
            raise ValueError('Current archive scan disagrees with completed inventory')
        table = pq.ParquetFile(root/day['parquet_ref'])
        derived = table.read(columns=['aggregate_record_count','open_time_ms']).to_pydict()
        if sum(derived['aggregate_record_count']) != count or table.metadata.num_rows != observed_seconds:
            raise ValueError('Derived second table record totals disagree')
        if any(b <= a for a, b in zip(derived['open_time_ms'],derived['open_time_ms'][1:])):
            raise ValueError('Derived seconds not strictly chronological')
        reports.append(dict(symbol=task['symbol'], date=task['date'], product=task['product'],
            archive=raw['path'], archive_sha256=raw['sha256'], source_url=task['url'],
            timestamp_unit='milliseconds since UTC Unix epoch; every record checked against exact UTC day',
            raw_columns=list(HEADERS), raw_schema='native integer IDs/timestamp; exact decimal price and base quantity; buyer-maker boolean',
            derived_schema=str(table.schema_arrow), derived_rows=table.metadata.num_rows,
            no_observation_seconds=86400-observed_seconds, maximum_consecutive_record_gap_ms=max_gap_ms,
            quiet_interval_example=quiet_example, archive_count_and_order_reverified=True,
            derived_ohlc_status='hash-authenticated prior exact archive-to-row replay; current aggregate-count/order checks',
            first_aggregate_id=first['id'], last_aggregate_id=last['id'], **expected))
        query_tape = AggregateTradeTape(query_records,[dict(asset=task['symbol'].removesuffix('USDT'),
            start_ms=query_start,end_ms=query_end,verified=True,source_id=raw['sha256'])])
        selected = query_tape.first_after(task['symbol'].removesuffix('USDT'),effective)
        if not all(selected[k]==(D(chosen[k]) if k=='price' else chosen[k]) for k in ('time_ms','aggregate_id','price')):
            raise AssertionError('Adapter price lookup disagrees with full raw archive scan')
        tied_effective = chosen['time_ms']
        tied_expected = next(r for r in query_records if r['time_ms']>tied_effective)
        tied_selected = query_tape.first_after(task['symbol'].removesuffix('USDT'),tied_effective)
        if tied_selected['aggregate_id'] != tied_expected['aggregate_id']:
            raise AssertionError('Strict-after lookup did not skip every equal-timestamp trade')
        observed_queries.append(dict(symbol=task['symbol'], effective_time_ms=effective,
            prior_record=at_or_before, first_strictly_later_record=chosen,
            result='verified by full ordered raw archive scan',
            adapter_lookup_matches_raw_scan=True,equal_timestamp_effective_ms=tied_effective,
            equal_timestamp_strictly_later_record=tied_expected,equal_timestamp_lookup_matches=True,
            no_future_price_in_decision=True))
        if task['symbol'] == 'ETHUSDT' and task['start_ms'] == START:
            if gaps:
                raise ValueError('Historical tape native aggregate-ID gaps require explicit segmentation')
            coverage += [dict(asset='ETH',start_ms=lo,end_ms=hi,verified=True,
                source_id=raw['sha256']) for lo, hi in selected_intervals]
    return dict(days=reports,input_files=pins,source_records=sum(d['aggregate_records'] for d in reports),
        second_bars=sum(d['derived_rows'] for d in reports),no_observation_seconds=sum(d['no_observation_seconds'] for d in reports),
        observed_queries=observed_queries, retained_tape_records=len(tape_records),retained_coverage=coverage,
        limitations=['Only two UTC dates per symbol; the 2026 day is follow-up outside the study.',
          'Consecutive native aggregate IDs verify no skipped aggregate records inside the retained archive; this is not an independent external-feed completeness guarantee.',
          'No price substitution or assumed continuity across sample days, partition boundaries or flagged gaps.',
          'Seconds with no observations do not create zero-volume/price candles; interval continuity is separately established by native IDs.']), tape_records, coverage


def ordinary_events(window, segment, instructions, market):
    """Preserve minute/funding/source clocks; no aggregate trade becomes a mark."""
    start, stop = window['start_ms'], segment['effective_end_ms']
    events = [dict(time_ms=t,kind='mark',prices=market.opens(t)) for t in range(start,stop,60000)]
    funding = defaultdict(list)
    for e in market.funding:
        if start <= e['time_ms'] < stop:
            funding[e['time_ms']].append(dict(e,valuation_price=str(market.completed(e['asset'],e['time_ms'])['close'])))
    events += [dict(time_ms=t,kind='funding',events=batch) for t,batch in funding.items()]
    events += [dict(time_ms=r['decision_time_ms'],kind='source',instruction=r,source_sequence=r['source_sequence'])
               for r in instructions if r['fill_eligible'] and start <= r['decision_time_ms'] < stop]
    return events


def authenticated_saved_rows(con, expanded, manifest, table, window, scenario, pins):
    order = (' ORDER BY time_ms' if table == 'account_snapshots' else
             '' if table == 'scenario_summary' else ' ORDER BY event_sequence')
    result = rows(con, f"SELECT *,filename FROM read_parquet(?,filename=true,union_by_name=true) WHERE window_id=? AND scenario_id=?"+order,
                  [str(expanded/table/'*.parquet'),window,scenario])
    expected = {str(expanded/f['path']):f for f in manifest['tables'][table]}
    for path in sorted({r.pop('filename') for r in result}):
        pin = verify_file(path,expected[path]['sha256'])
        if pin not in pins:
            pins.append(pin)
    return result


@accounting_context
def verify_historical_receipt(case, request, before, receipt, selected, funding_rows):
    """Independent arithmetic, reading receipt values without calling Engine."""
    checks = {}
    effective = request['submission_time_ms']+request['additional_execution_delay_ms']
    checks['elapsed_counted_once'] = (request['submission_time_ms'] == request['observation_time_ms']+request['decision_tool_elapsed_ms']
                                     and receipt['effective_submission_time_ms'] == effective)
    if case['id'] == 'source_closes_while_pending':
        checks['source_close_revalidated'] = (receipt['status']=='rejected' and receipt['error_code']=='position_closed_while_pending'
            and D(receipt['filled_quantity'])==0 and D(receipt['remaining_position']['qty'])==0)
    else:
        checks['filled_at_first_strictly_later_record'] = (receipt['status']=='filled'
            and receipt['execution_time_ms']>effective and receipt['execution_time_ms']==selected['time_ms']
            and receipt['aggregate_id']==selected['aggregate_id'] and D(receipt['execution_price'])==selected['price'])
        qty, price = D(receipt['filled_quantity']),D(receipt['execution_price'])
        old, remaining = receipt['position_before_execution'],receipt['remaining_position']
        signed = D(old['side'])*qty
        checks['quantity_conservation'] = D(old['qty'])-signed == D(remaining['qty'])
        checks['realised_pnl'] = signed*(price-D(old['entry'])) == D(receipt['realised_pnl'])
        checks['commission'] = qty*price*D('.0005') == D(receipt['fee'])
        checks['residual_entry'] = D(remaining['entry']) == (D(old['entry']) if D(remaining['qty']) else D(0))
        if request.get('full_close'):
            checks['full_close_revalidated_quantity'] = qty==abs(D(old['qty'])) and D(remaining['qty'])==0
        else:
            checks['explicit_quantity_rounding_within_original_tolerance'] = abs(qty-D(request['quantity']))<=D('1e-18')
    account = receipt['account_state']
    checks['cash_identity'] = abs(D(account['cash'])-(D('10000')+D(account['realised'])+D(account['funding'])-D(account['commission'])))<=D('1e-18')
    checks['equity_identity'] = D(account['equity'])==D(account['cash'])+D(account['unrealised'])
    checks['initial_margin'] = D(account['initial_margin'])==D(account['gross'])*D('.10')
    checks['maintenance_margin'] = D(account['maintenance_margin'])==D(account['gross'])*D('.005')
    if case['id']=='funding_during_decision_elapsed':
        checks['one_funding_posting_while_pending'] = (len(funding_rows)==1 and
            request['observation_time_ms'] < funding_rows[0]['time_ms'] < receipt['execution_time_ms'])
        checks['funding_from_preexecution_holding'] = all(
            -D(r['quantity_before'])*D(r['funding_valuation_price'])*D(r['funding_rate'])==D(r['funding_delta'])
            and D(r['quantity_before'])==D(before['position']['qty']) for r in funding_rows)
    if not all(checks.values()):
        raise AssertionError(f'Historical receipt failed independent checks: {case["id"]}: {checks}')
    return checks


@accounting_context
def historical_checks(expanded, root, tape_records, coverage, out):
    from .execution_tool import AggregateTradeTape, ExecutionTool
    manifest = json.loads((expanded/'run-manifest.json').read_text())
    pins = [dict(path=str(expanded/'run-manifest.json'),sha256=sha(expanded/'run-manifest.json'))]
    for f in manifest['source_artifacts']:
        if f['path'] in ('config.json','source_instructions.parquet','segments.json'):
            pins.append(verify_file(expanded/f['path'],f['sha256']))
    config = json.loads((expanded/'config.json').read_text())
    if (config['commission'],config['slippage'],config['extra_forced_exit_charge']) != ('0.0005','0','0'):
        raise ValueError('Completed costs differ from agreed baseline')
    window = next(w for w in config['windows'] if w['id'] == 'carry_in')
    segment = next(s for s in json.loads((expanded/'segments.json').read_text()) if s['window_id'] == window['id'])
    if segment['censor_reasons']:
        raise ValueError('Historical integration window is censored')
    con = duckdb.connect()
    instructions = rows(con,'SELECT * FROM read_parquet(?) WHERE window_id=? ORDER BY source_sequence',
                        [str(expanded/'source_instructions.parquet'),window['id']])
    market = Market.load(root,[window])
    pins += [dict(p,path=str(root/p['path']) if not Path(p['path']).is_absolute() else p['path']) for p in market.inputs]
    events = ordinary_events(window,segment,instructions,market)
    tape = AggregateTradeTape(tape_records,coverage)
    links = defaultdict(list)
    for r in instructions:
        # Initial identity is already observed by the time this leg exists.
        # Future instruction identities/counts must not enter decision receipts.
        if not links[r['leg_id']]:
            links[r['leg_id']].append(r['source_id'])
    def tool_for(capital='10000', regime='A', run_suffix='baseline'):
        rates = config['regimes'][regime]
        engine = Engine(capital,rates['initial'],rates['maintenance'],config['commission'])
        return ExecutionTool(engine,account=window['account'],run_id=window['id']+'/'+regime+'_'+capital+'/'+run_suffix,
            tape=tape,start_ms=window['start_ms'],end_ms=segment['effective_end_ms'],events=events,source_links=dict(links))
    regressions = []
    for capital, regime in [('10000','A'),('2500','C')]:
        tool = tool_for(capital,regime)
        scenario = regime+'_'+capital
        saved_accounts = authenticated_saved_rows(con,expanded,manifest,'account_snapshots',window['id'],scenario,pins)
        actual_accounts = []
        for saved_account in saved_accounts:
            tool.advance_to(saved_account['time_ms'])
            actual_accounts.append(dict(time_ms=tool.current_time_ms,**tool.engine.snapshot()))
        tool.advance_to(segment['effective_end_ms']-1)
        journal = authenticated_saved_rows(con,expanded,manifest,'execution_journal',window['id'],scenario,pins)
        fills = authenticated_saved_rows(con,expanded,manifest,'simulated_fills',window['id'],scenario,pins)
        saved = authenticated_saved_rows(con,expanded,manifest,'scenario_summary',window['id'],scenario,pins)[0]
        metrics = dict(tool.engine.snapshot(),peak_equity=tool.engine.peak_equity,min_equity=tool.engine.min_equity,
            max_drawdown=tool.engine.max_drawdown,peak_gross=tool.engine.peak_gross,peak_leverage=tool.engine.peak_leverage,
            peak_initial=tool.engine.peak_initial,max_reconciliation_error=tool.engine.max_reconciliation_error)
        checks = dict(journal=compare_records(tool.engine.journal,journal),fills=compare_records(tool.engine.fills,fills),
                      accounts=compare_records(actual_accounts,saved_accounts),
                      final_state_and_extrema=compare_records([metrics],[saved]))
        regressions.append(dict(scenario_id=scenario,window_id=window['id'],checks=checks,
            pass_=all(c['pass_'] for c in checks.values()),
            comparison='Every engine-emitted journal/fill field, every saved account observation and final accounting/peak metric versus authenticated saved expanded outputs; exact Decimal equality, no numeric tolerance.',
            flat_minute_note='All minute marks are supplied; the adapter skips isolated flat minute marks exactly as the baseline optimization. Counterfactual active holdings retain every ordinary minute mark.'))
    save_json(out/'no-intervention-equivalence.json',regressions)
    if not all(r['pass_'] for r in regressions):
        raise AssertionError('No-intervention replay differs from authenticated saved results')
    first_open = next(r for r in instructions if r['kind']=='increase')
    third_open = next(r for r in instructions if r['kind']=='increase' and r['decision_time_ms']==START+(14*60+27)*60000)
    cases = [dict(id='observed_partial_zero_extra_delay',observation=first_open['decision_time_ms']+10000,
                   elapsed=1500,delay=0,leg_id=first_open['leg_id'],fraction='0.37'),
             dict(id='observed_close_nonzero_extra_delay',observation=first_open['decision_time_ms']+10000,
                   elapsed=1500,delay=2500,leg_id=first_open['leg_id'],full_close=True),
             dict(id='source_closes_while_pending',observation=START+(2*60+28)*60000-500,
                   elapsed=1000,delay=0,leg_id=first_open['leg_id'],fraction='1'),
             dict(id='funding_during_decision_elapsed',observation=START+16*3600000-500,
                   elapsed=1000,delay=0,leg_id=third_open['leg_id'],full_close=True)]
    results = []
    for case in cases:
        tool = tool_for(run_suffix=case['id'])
        tool.advance_to(case['observation'])
        engine = tool.engine
        initial_journal = len(engine.journal)
        leg = engine.legs[case['leg_id']]
        before = dict(account=serial(engine.snapshot()),position=serial(leg),prices=serial(engine.prices),
                      valuation_time_ms=engine.price_time_ms,observation_time_ms=tool.current_time_ms)
        request = dict(request_id=case['id'],account=window['account'],run_id=tool.run_id,
            leg_id=case['leg_id'],observation_time_ms=case['observation'],
            submission_time_ms=case['observation']+case['elapsed'],decision_tool_elapsed_ms=case['elapsed'],
            additional_execution_delay_ms=case['delay'])
        if case.get('full_close'):
            request['full_close'] = True
        else:
            request['quantity'] = str(abs(leg['qty'])*D(case['fraction']))
        pending = tool.submit(**request)
        # Pending is part of the decision-side payload: it must not disclose the future tape.
        if any(pending.get(k) is not None for k in ('fill_price','fill_time_ms','execution_price','execution_time_ms','aggregate_id')):
            raise AssertionError('Future fill leaked into pending decision receipt')
        effective = request['submission_time_ms']+case['delay']
        tool.advance_to(effective+60000)
        receipt = tool.status(case['id'])
        receipt_journal = serial(engine.journal[initial_journal:])
        repeat = tool.submit(**request)
        if repeat != receipt:
            raise AssertionError('Duplicate request did not return stable existing result')
        fill_count_after_repeat = len(engine.fills)
        funding_rows = [r for r in engine.journal[initial_journal:] if r['event_type']=='funding']
        # Independent oracle: original streaming archive order, not the adapter's
        # bisect implementation. All preceding records in this covered interval
        # were read; equal timestamps retain increasing native aggregate IDs.
        selected = next(dict(r,price=D(r['price'])) for r in tape_records if r['time_ms']>effective)
        verification = verify_historical_receipt(case,request,before,receipt,selected,funding_rows)
        tool.advance_to(segment['effective_end_ms']-1)
        following = [dict(source_id=r.get('source_id'),time_ms=r['time_ms'],kind=r.get('kind'),status=r.get('status'),
            reason=r.get('reason'),quantity_before=serial(r.get('quantity_before')),
            quantity_delta=serial(r.get('quantity_delta')),quantity_after=serial(r.get('quantity_after')))
            for r in engine.journal[initial_journal:] if r['event_type']=='instruction']
        if case['id']=='observed_partial_zero_extra_delay':
            verification['later_source_close_clears_matching_remainder'] = (
                following[0]['status']=='filled' and D(following[0]['quantity_before'])==D(receipt['remaining_position']['qty'])
                and D(following[0]['quantity_after'])==0)
        if case['id'] in ('observed_close_nonzero_extra_delay','funding_during_decision_elapsed'):
            verification['later_flat_source_close_noops'] = following[0]['status']=='noop'
        verification['later_source_increase_still_uses_admission'] = any(r['kind']=='increase' and r['status'] in ('accepted','rejected') for r in following)
        if not all(verification.values()):
            raise AssertionError(f'Subsequent source handling failed: {case["id"]}')
        results.append(dict(case=case['id'],evidence_class='actual historical source account replay plus deterministic discretionary request',
            account=window['account'],window_id=window['id'],scenario_id='A_10000',
            request=request,decision_inputs=before,pending_receipt=pending,terminal_receipt=receipt,
            independently_expected_first_trade=selected,events_while_pending_and_first_minute=receipt_journal,
            independent_receipt_checks=verification,
            funding_rows_during_wait=funding_rows,duplicate_returns_existing_receipt=True,
            fills_count_after_duplicate=fill_count_after_repeat,subsequent_source_instructions=following,
            final_account=engine.snapshot(),final_peak_equity=engine.peak_equity))
        save_json(out/(case['id']+'.json'),results[-1])
    con.close()
    return dict(account=window['account'],window=window,segment=segment,
        assumptions=dict(commission=config['commission'],slippage=config['slippage'],extra_forced_exit_charge=config['extra_forced_exit_charge'],
                         capital='10000',regime='A',rates=config['regimes']['A']),
        baseline_regressions=regressions,historical_cases=results,input_files=pins,
        historical_source_instructions=len(instructions),historical_funding_events=len(market.funding),
        ordinary_event_count=len(events),all_baseline_comparisons_passed=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root',type=Path,default=DATA)
    parser.add_argument('--expanded',type=Path,default=BASE/'outputs/gmx-accounting-validation/expanded')
    parser.add_argument('--out',type=Path,default=BASE/'outputs/execution-verification')
    args = parser.parse_args(argv)
    args.data_root = args.data_root.resolve()
    args.expanded = args.expanded.resolve()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True,exist_ok=True)
    began = time.perf_counter()
    inv,tape,coverage = inventory(args.data_root)
    save_json(args.out/'finer-data-inventory.json',inv)
    print(json.dumps(dict(stage='inventory_verified',records=inv['source_records'],retained_tape_records=len(tape))),flush=True)
    history = historical_checks(args.expanded,args.data_root,tape,coverage,args.out)
    save_json(args.out/'historical-integration.json',history)
    code = [dict(path=str(p),sha256=sha(p)) for p in [Path(__file__),Path(__file__).with_name('execution_tool.py'),
        Path(__file__).with_name('engine.py'),Path(__file__).with_name('accounting_context.py'),
        Path(__file__).with_name('data.py'),Path(__file__).parents[1]/'gmx_binance_finer.py']]
    result = dict(status='complete',scope='offline archive verification and bounded historical execution integration',
        completed_at_utc=datetime.now(timezone.utc).isoformat(),
        elapsed_seconds=time.perf_counter()-began,peak_process_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        memory_basis='macOS process lifetime ru_maxrss in bytes; single process streaming raw archives and bounded retained tape',
        source_records=inv['source_records'],derived_second_bars=inv['second_bars'],code=code,
        historical_cases=len(history['historical_cases']),baseline_regressions=len(history['baseline_regressions']),
        input_files=inv['input_files']+history['input_files'],
        command='PYTHONPATH=scripts '+shlex.join([__import__('sys').executable,'-m','gmx_pilot.execution_verification',
            '--data-root',str(args.data_root),'--expanded',str(args.expanded),'--out',str(args.out)]),
        working_directory=str(Path(__file__).parents[2]))
    save_json(args.out/'integration-manifest.json',result)
    print(json.dumps({k:v for k,v in result.items() if k not in ('code','input_files')}),flush=True)


if __name__ == '__main__':
    main()
