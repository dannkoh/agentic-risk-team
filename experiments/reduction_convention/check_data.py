"""Data checks for the reduction-convention experiment (development episodes only).

For every recorded reduction ('decrease' or 'source_liquidation') in the development episodes:
- does the notional field equal delta_size_raw / 1e30?
- does fraction_numerator_raw / fraction_denominator_raw equal delta_size_raw / pre_size_raw?
- is full_close consistent with post_size_raw == 0?
- how many decreases are partial (full_close False), i.e. the only orders where the two conventions can differ?
- how many partial decreases hit a leg whose opening increase is not in the episode's items, or whose first
  order in the episode finds a GMX position already open (pre_size_raw > 0): a carried-in leg, which the replay
  starts from zero although GMX already held it (the previous episode ended 'idle' with the position open)?
Writes data_checks.json and episode_flags.parquet (one row per episode: number of partial decreases).

Usage: python -B check_data.py EPISODES_DIR OUT_DIR [N_SHARDS]
"""
import glob, json, pickle, sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
import pandas as pd

USD = 10 ** 30


def _shard(path):
    c = Counter()
    worst_notional = worst_fraction = 0.0
    flags = []
    for e in pickle.load(open(path, 'rb')):
        opened = set()
        first_pre = {}
        partial = carried = 0
        for r in e['items']:
            if not r['fill_eligible']:
                c['not_fill_eligible'] += 1
                continue
            kind = r['kind']
            c[f'kind={kind}'] += 1
            first_pre.setdefault(r['leg_id'], int(r['pre_size_raw']))
            if kind == 'increase':
                opened.add(r['leg_id'])
                d = int(r['delta_size_raw'])
                rel = abs(float(r['notional']) - d / USD) / max(d / USD, 1e-12)
                c['increase_notional_mismatch_1e-9'] += rel > 1e-9
                continue
            pre, post, delta = int(r['pre_size_raw']), int(r['post_size_raw']), int(r['delta_size_raw'])
            num, den = int(r['fraction_numerator_raw']), int(r['fraction_denominator_raw'])
            rel = abs(float(r['notional']) - delta / USD) / max(delta / USD, 1e-12)
            worst_notional = max(worst_notional, rel)
            c[f'{kind}_notional_mismatch_1e-9'] += rel > 1e-9
            c[f'{kind}_pre_minus_delta_ne_post'] += (pre - delta != post)
            if den:
                same = Fraction(num, den) == (Fraction(delta, pre) if pre else None)
                c[f'{kind}_fraction_ne_delta_over_pre'] += not same
                if pre and not same:
                    worst_fraction = max(worst_fraction, abs(num / den - delta / pre))
                c[f'{kind}_fraction_ge_1'] += num >= den
            else:
                c[f'{kind}_fraction_den_zero'] += 1
            full = bool(r.get('full_close'))
            c[f'{kind}_full_close={full}'] += 1
            c[f'{kind}_full_close_but_post_nonzero'] += full and post != 0
            c[f'{kind}_partial_but_post_zero'] += (not full) and post == 0
            if kind == 'decrease' and not full:
                partial += 1
                c[f'partial_decrease_protocol={r["protocol"]}'] += 1
                c[f'partial_decrease_order_type={r.get("source_order_type")}'] += 1
                c['partial_decrease_carried_in_leg'] += r['leg_id'] not in opened
                c['partial_decrease_on_leg_open_before_episode'] += first_pre[r['leg_id']] > 0
                carried += first_pre[r['leg_id']] > 0
                c['partial_decrease_usd'] += delta / USD
            if kind == 'decrease' and full:
                c['full_decrease_carried_in_leg'] += r['leg_id'] not in opened
        c['legs'] += len(first_pre)
        c['legs_open_before_episode'] += sum(v > 0 for v in first_pre.values())
        c['episodes_with_leg_open_before_episode'] += any(v > 0 for v in first_pre.values())
        flags.append(dict(account=e['account'], episode=e['episode'], partial_decreases=partial,
                          partial_on_carried_legs=carried))
    return c, worst_notional, worst_fraction, flags


if __name__ == '__main__':
    paths = sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl'))
    if len(sys.argv) > 3:
        paths = paths[:int(sys.argv[3])]
    total, wn, wf, flags = Counter(), 0.0, 0.0, []
    with ProcessPoolExecutor(2) as pool:
        for c, a, b, f in pool.map(_shard, paths):
            total.update(c); wn = max(wn, a); wf = max(wf, b); flags += f
    f = pd.DataFrame(flags)
    out = dict(shards=len(paths), episodes=len(f), episodes_with_partial_decrease=int((f.partial_decreases > 0).sum()),
               episodes_with_partial_on_carried_leg=int((f.partial_on_carried_legs > 0).sum()),
               worst_relative_notional_vs_delta=wn, worst_abs_fraction_vs_delta_over_pre=wf,
               counts={k: (float(v) if isinstance(v, float) else int(v)) for k, v in sorted(total.items())})
    pd.DataFrame(flags).to_parquet(sys.argv[2] + '/episode_flags.parquet')
    (open(sys.argv[2] + '/data_checks.json', 'w')).write(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))
