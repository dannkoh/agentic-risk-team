"""Results of the final test (job_final.sbatch): the three agent arms against the rule-based monitor and no monitor.

Same conventions as data_scale/tables.py: each episode weighted min(1, 10 / the trader's episodes), 95% intervals
from 200 paired whole-trader bootstrap draws (seed 0). Every arm is replayed on the same episodes, so differences are
paired. Writes <res>/results.md and <res>/results.json.
  python analyze_final.py --res /nfs-stor/<you>/final_test/llm_monitor
"""
import argparse
import collections
import glob
import json

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import zlib

DRAWS = 200
COLS = ['account', 'episode', 'arm', 'start_ms', 'destroyed', 'posted', 'liq_events', 'exposure', 'ledger_net',
        'policy_trims', 'policy_closes', 'mon_reviews', 'mon_asked', 'mon_agent_legs', 'mon_fallback_legs']
DM = 'dm_g0.05_120'


def pid(*parts):                       # as run_monitor.pid
    return '%08x' % zlib.crc32('|'.join(map(str, parts)).encode())


def read(pattern):
    files = [p for p in sorted(glob.glob(pattern)) if pq.read_metadata(p).num_rows]
    assert files, pattern
    return pd.concat([pd.read_parquet(p, columns=[c for c in COLS if c in pq.read_schema(p).names]) for p in files],
                     ignore_index=True)


def ci(v):
    return [float(np.nanpercentile(v, 2.5)), float(np.nanpercentile(v, 97.5))]


def decisions(res, arm):
    act, agree, status = collections.Counter(), collections.Counter(), collections.Counter()
    for f in glob.glob(f'{res}/arm_{arm}/decisions-*.jsonl'):
        for line in open(f):
            d = json.loads(line)
            status[d['status']] += 1
            for r in d.get('decisions', []):
                if r['action'] is None:
                    continue
                k = r['deterministic_keep']
                rule = 'close' if k == 0 else ('reduce' if k < 1 else 'continue')
                act[r['action']] += 1
                agree[(rule, r['action'])] += 1
    usage = collections.Counter()
    for f in glob.glob(f'{res}/arm_{arm}/decisions-*.jsonl'):
        for line in open(f):
            d = json.loads(line)
            for k in ('requests', 'input_tokens', 'output_tokens'):
                usage[k] += (d.get('usage') or {}).get(k, 0)
    return dict(actions=dict(act), rule_vs_agent={f'{a}->{b}': n for (a, b), n in sorted(agree.items())},
                status=dict(status), usage=dict(usage))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--res', required=True)
    a = ap.parse_args()
    traders = json.load(open(f'{a.res}/traders.json'))

    arms = {m: read(f'{a.res}/arm_{m}/arms_run-*.parquet') for m in ('none', 'raw', 'reflected')}
    base = arms['none'][arms['none'].arm == 'R0'].sort_values(['account', 'episode']).reset_index(drop=True)
    key = pd.MultiIndex.from_frame(base[['account', 'episode']])
    get = lambda df, arm: df[df.arm == arm].set_index(['account', 'episode']).reindex(key)
    for m, df in arms.items():           # R0 and the rule are replayed in every arm's job: they must agree
        for ref in ('R0', DM):
            x, y = get(df, ref), get(arms['none'], ref)
            assert np.allclose(x.destroyed, y.destroyed, equal_nan=True) and np.allclose(x.exposure, y.exposure), (m, ref)

    rows = {'R0': ('No monitor', get(arms['none'], 'R0')), DM: ('Rule-based monitor (gamma 0.05, 120 min)', get(arms['none'], DM))}
    for m in arms:
        rows[m] = (f'Agent, memory: {m}', get(arms[m], f'agent_{m}_g0.05_120'))
    group = np.array([traders['group'][pid(acc)] for acc in base.account])
    acc, code = np.unique(base.account, return_inverse=True)
    w = np.minimum(1.0, 10 / np.bincount(code)[code])
    rng = np.random.default_rng(0)
    B = np.stack([np.bincount(rng.integers(0, len(acc), len(acc)), minlength=len(acc)) for _ in range(DRAWS)])[:, code]

    def table(mask):
        X = np.vstack([w[None], B * w]) * mask
        D0, L0, E0 = (base[c].to_numpy(float) for c in ('destroyed', 'liq_events', 'exposure'))
        Ddm, Ldm, Edm, Ndm = (rows[DM][1][c].to_numpy(float) for c in ('destroyed', 'liq_events', 'exposure', 'ledger_net'))
        out = dict(episodes=int(mask.sum()), traders=int(len(np.unique(code[mask.astype(bool)]))),
                   r0_lost_usd=float(X[0] @ D0), r0_liquidations=float(X[0] @ L0), rows={})
        for arm, (label, g) in rows.items():
            D, L, E, N = (g[c].to_numpy(float) for c in ('destroyed', 'liq_events', 'exposure', 'ledger_net'))
            assert not np.isnan(D).any(), arm
            liq, coll, expo = 1 - X @ L / (X @ L0), X @ D / (X @ D0), 1 - X @ E / (X @ E0)
            d_coll = (X @ D - X @ Ddm) / (X @ D0)             # vs the rule, in % of no-monitor loss
            d_liq = (X @ Ldm - X @ L) / (X @ L0)
            d_expo = (X @ Edm - X @ E) / (X @ E0)
            d_net = X @ N - X @ Ndm
            out['rows'][arm] = dict(label=label, liq_avoided=float(liq[0]), liq_ci=ci(liq[1:]), coll_lost=float(coll[0]),
                                    coll_ci=ci(coll[1:]), exposure_removed=float(expo[0]), exposure_ci=ci(expo[1:]),
                                    vs_rule_coll=float(d_coll[0]), vs_rule_coll_ci=ci(d_coll[1:]),
                                    vs_rule_liq=float(d_liq[0]), vs_rule_liq_ci=ci(d_liq[1:]),
                                    vs_rule_exposure=float(d_expo[0]), vs_rule_exposure_ci=ci(d_expo[1:]),
                                    vs_rule_net_usd=float(d_net[0]), vs_rule_net_ci=ci(d_net[1:]),
                                    asked=float(g['mon_asked'].sum()) if 'mon_asked' in g else None,
                                    fallback_legs=float(g['mon_fallback_legs'].sum()) if 'mon_fallback_legs' in g else None,
                                    agent_legs=float(g['mon_agent_legs'].sum()) if 'mon_agent_legs' in g else None)
        return out

    res = dict(all=table(np.ones(len(base))), returning=table((group == 'returning').astype(float)),
               new=table((group == 'new').astype(float)), decisions={m: decisions(a.res, m) for m in arms})
    json.dump(res, open(f'{a.res}/results.json', 'w'), indent=1)

    p = lambda v: f'{100 * v:.1f}%'
    pci = lambda v: f'[{100 * v[0]:.1f}, {100 * v[1]:.1f}]'
    md = ['# Final test: monitoring agent with episodic memory, January-August 2026', '',
          'Scored: every 2026 episode of a stratified trader sample (returning traders also traded in 2025; new traders did not). '
          'Memory: episodes starting in 2025. Model: Qwen (thinking off). Episodes weighted min(1, 10/trader episodes); '
          '95% intervals from 200 paired whole-trader bootstrap draws.', '']
    for name in ('all', 'returning', 'new'):
        t = res[name]
        md += [f'## {name.capitalize()} traders: {t["episodes"]} episodes, {t["traders"]} traders '
               f'(no monitor: ${t["r0_lost_usd"]:,.0f} collateral lost, {t["r0_liquidations"]:.0f} liquidations, weighted)', '',
               '| Arm | Liquidations avoided | Collateral lost (% of no monitor) | Exposure removed | Collateral lost vs rule (pp) | Liquidations avoided vs rule (pp) | Exposure removed vs rule (pp) | Net P&L vs rule (USD) |',
               '|---|---|---|---|---|---|---|---|']
        for arm, r in t['rows'].items():
            vs = arm not in ('R0', DM)
            md.append(f"| {r['label']} | {p(r['liq_avoided'])} {pci(r['liq_ci'])} | {p(r['coll_lost'])} {pci(r['coll_ci'])} | "
                      f"{p(r['exposure_removed'])} {pci(r['exposure_ci'])} | "
                      + (f"{100 * r['vs_rule_coll']:+.1f} {pci(r['vs_rule_coll_ci'])} | {100 * r['vs_rule_liq']:+.1f} {pci(r['vs_rule_liq_ci'])} | "
                         f"{100 * r['vs_rule_exposure']:+.1f} {pci(r['vs_rule_exposure_ci'])} | {r['vs_rule_net_usd']:+,.0f} [{r['vs_rule_net_ci'][0]:+,.0f}, {r['vs_rule_net_ci'][1]:+,.0f}] |"
                         if vs else '| | | |'))
        md.append('')
    md += ['## Agent decisions', '', '| Arm | Calls | Status | Actions | Rule -> agent | Qwen requests | Tokens in / out |', '|---|---|---|---|---|---|---|']
    for m, d in res['decisions'].items():
        calls = sum(n for s, n in d['status'].items() if s != 'screened')
        md.append(f"| {m} | {calls} | {d['status']} | {d['actions']} | {d['rule_vs_agent']} | {d['usage'].get('requests', 0):,} | "
                  f"{d['usage'].get('input_tokens', 0):,} / {d['usage'].get('output_tokens', 0):,} |")
    open(f'{a.res}/results.md', 'w').write('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
