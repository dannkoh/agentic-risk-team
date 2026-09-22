#!/usr/bin/env python3
"""Verify two independently executed offline pilot runs and save the evidence."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

import pyarrow.parquet as pq

from gmx_pilot.data import save_json, sha, write_parquet
from gmx_pilot.engine import Engine, D


def intervention_fixture(out):
    """Synthetic early-close test, never included in historical pilot totals."""
    engine=Engine('100', '.1', '.005')
    engine.mark(0, {'BTC':'100','ETH':'50'})
    def row(identity, **extra):
        return dict(source_id=identity, leg_id='synthetic_btc_long', asset='BTC', side=1,
                    kind='increase', notional='100', source_time_ms=1, **extra)
    engine.instruction(row('open'), 60000)
    engine.mark(120000, {'BTC':'110','ETH':'50'})
    engine.close_leg('synthetic_btc_long', 120000, reason='synthetic_monitor_close')
    before=engine.snapshot()
    partial=row('later_source_partial')
    partial.update(kind='decrease', fraction='.5')
    engine.instruction(partial, 180000)
    assert engine.snapshot()==before
    fresh=row('later_source_increase')
    fresh['notional']='50'
    engine.instruction(fresh, 240000)
    close=row('later_source_full_close')
    close.update(kind='decrease', full_close=True)
    engine.instruction(close, 300000)
    final=engine.snapshot()
    assert final['cash']==D('109.845') and final['gross']==0
    assert final['realised']==10 and final['commission']==D('.155')
    assert len(engine.fills)==4
    folder=out/'synthetic-intervention-test'
    folder.mkdir(exist_ok=True)
    write_parquet(folder/'journal.parquet', engine.journal)
    save_json(folder/'result.json', dict(status='passed', synthetic=True,
        historical_example=False, final=final, fills=len(engine.fills)))
    (folder/'README.md').write_text(
        '# Synthetic intervention test\n\n'
        'This deterministic test is not an additional historical account. Start with 100 USDT; '
        'buy 100 USDT at 100 (1 BTC, 0.05 commission). Close early at 110: realise 10 and pay 0.055. '
        'The later source half-reduction is a no-op with no fee. A fresh 50 USDT increase at 110 '
        'opens a new simulated holding within the same source lifecycle, then closes at 110. '
        'Those two fills cost 0.025 each. Final cash 109.845 = 100 + 10 − 0.155; quantity is exactly zero. '
        'The unit suite separately verifies rejection, funding timing, forced exits and exhaustion.\n')


def verify(first, second, preservation=None):
    if first.resolve()==second.resolve():
        raise ValueError('Repeat must be a separate independently executed run')
    began=time.perf_counter()
    run_a=json.loads((first/'run-manifest.json').read_text())
    run_b=json.loads((second/'run-manifest.json').read_text())
    if run_a['status']!='complete' or run_b['status']!='complete':
        raise ValueError('Both runs must be complete')
    comparisons=[]
    stable=['config.json','economic-digests.json','segments.json','complications.json',
            'source-anchors.json','source-inputs.json','market-inputs.json']
    stable += [p.name for p in sorted(first.glob('*.parquet')) if p.name!='scenario_summary.parquet']
    for name in stable:
        a,b=sha(first/name),sha(second/name)
        comparisons.append(dict(file=name, sha256=a, repeat_sha256=b, equal=a==b,
                                method='byte-for-byte SHA256'))
    def economic_rows(folder):
        return [{k:v for k,v in r.items() if k!='elapsed_seconds'}
                for r in pq.read_table(folder/'scenario_summary.parquet').to_pylist()]
    comparisons.append(dict(file='scenario_summary.parquet',
        equal=economic_rows(first)==economic_rows(second),
        method='all ordered rows/columns equal excluding elapsed_seconds only'))
    code_a={Path(p['path']).name:p['sha256'] for p in run_a['code']}
    code_b={Path(p['path']).name:p['sha256'] for p in run_b['code']}
    changed_code={k:dict(first=code_a.get(k),repeat=code_b.get(k))
                  for k in code_a.keys()|code_b.keys() if code_a.get(k)!=code_b.get(k)}
    preserved=[]
    if preservation:
        for entry in json.loads(preservation.read_text())['files']:
            current=sha(entry['path'])
            preserved.append(dict(path=entry['path'], expected=entry['sha256'],
                                  actual=current, unchanged=current==entry['sha256']))
    repeat=dict(status='passed' if all(r['equal'] for r in comparisons) else 'failed',
        first_run=str(first), repeat_run=str(second), comparisons=comparisons,
        code_pin_differences=changed_code, repeat_measurements=run_b,
        preservation_inventory=str(preservation) if preservation else None,
        preserved_files=preserved,
        scope='Deterministic source and economic outputs; runtime metadata is not expected to match.')
    save_json(first/'reproducibility.json', repeat)
    if repeat['status']!='passed' or not all(p['unchanged'] for p in preserved):
        raise AssertionError('Repeat or preservation check failed; see reproducibility.json')
    repo=Path(__file__).resolve().parents[1]
    proc=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests',
                         '-p','test_gmx*pilot*.py','-v'],cwd=repo,text=True,capture_output=True)
    (first/'unit-tests.log').write_text(proc.stdout+proc.stderr)
    if proc.returncode:
        raise AssertionError('Unit/integration test failure; see unit-tests.log')
    intervention_fixture(first)
    result=json.loads((first/'verification.json').read_text())
    result.update(repeat_verification='passed',
        repeat_details='reproducibility.json', unit_tests='passed; see unit-tests.log',
        synthetic_intervention='passed; see synthetic-intervention-test/',
        preserved_inventory_files=len(preserved),
        verification_elapsed_seconds=time.perf_counter()-began,
        verification_code=dict(path=str(Path(__file__)),sha256=sha(Path(__file__))),
        test_files=[dict(path=str(p),sha256=sha(p)) for p in sorted((repo/'tests').glob('test_gmx*pilot*.py'))])
    result['checks'].update(repeat_source_and_economic_outputs_identical=True,
        preserved_prior_evidence_unchanged=bool(preserved) and all(p['unchanged'] for p in preserved),
        unit_and_integration_tests_passed=True, synthetic_intervention_passed=True)
    if not preserved:
        del result['checks']['preserved_prior_evidence_unchanged']
    save_json(first/'verification.json', result)
    print(json.dumps(dict(status='passed', deterministic_artifacts=len(comparisons),
                          preserved_files=len(preserved), changed_code=changed_code),indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--repeat',type=Path,required=True)
    parser.add_argument('--preservation-inventory',type=Path)
    args=parser.parse_args()
    verify(args.run.resolve(),args.repeat.resolve(),args.preservation_inventory)
