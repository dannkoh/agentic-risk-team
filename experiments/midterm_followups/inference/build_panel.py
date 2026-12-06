"""Per-episode panel of every arm the inference needs, from the existing per-shard arm outputs (read only).

Arms: R0, the builder's 9 caps + the verifier's 5 extra caps (dense 14-point cap frontier), G1 at its 8 thresholds,
the distance monitor alone, the 9 + 5 cap + monitor arms (dense team frontier), G1 + monitor at its 8 thresholds.
Every arm must cover all 19,421 test-quarter episodes (asserted). Same weights as analyze.py:
w = min(1, 10 / the trader's test-quarter episodes); day = start_ms // 86,400,000 (calendar day of episode start, UTC).

python -B build_panel.py -> work/panel.npz
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import glob
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
POL = REPO_ROOT + '/experiments/liquidation_policy'
DAY = 86_400_000
LV = ['0.03', '0.06', '0.1', '0.15', '0.22', '0.3', '0.45', '0.6']
CAPS_B = [100, 75, 50, 30, 20, 15, 10, 7, 5]
CAPS_X = [60, 40, 25, 17, 12]
CAPS_D = sorted(CAPS_B + CAPS_X, reverse=True)
ARMS = (['R0'] + [f'cap_N{n}' for n in CAPS_D] + [f'g1_q{q}' for q in LV] + ['mon_m5_15'] + [f'capmon_N{n}' for n in CAPS_D]
        + [f'g1mon_q{q}' for q in LV])
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'destroyed', 'posted', 'liq_events', 'cut_orders', 'cut_notional',
        'increase_orders', 'increase_notional']


def load(pattern):
    files = sorted(glob.glob(pattern))
    assert len(files) == 107, (pattern, len(files))
    d = pd.concat([pd.read_parquet(p, columns=COLS) for p in files], ignore_index=True)
    return d[d.arm.isin(ARMS)]


if __name__ == '__main__':
    df = pd.concat([load(f'{POL}/work/arms_main-*.parquet'), load(f'{POL}/work/arms_team-*.parquet'),
                    load(f'{POL}/verify/work/arms_extra-*.parquet'), load(f'{POL}/verify/work/arms_capmonx-*.parquet')], ignore_index=True)
    assert (df.seed == -1).all()
    assert set(df.arm) == set(ARMS), set(ARMS) - set(df.arm)
    ep = df[df.arm == 'R0'][['account', 'episode', 'start_ms']].sort_values(['account', 'episode']).reset_index(drop=True)
    n = len(ep)
    assert n == 19_421, n
    key = pd.MultiIndex.from_frame(ep[['account', 'episode']])
    out = {}
    for c in ['liq_events', 'destroyed', 'posted', 'cut_orders', 'cut_notional', 'increase_orders', 'increase_notional']:
        p = df.pivot(index=['account', 'episode'], columns='arm', values=c).reindex(key)[ARMS]
        assert p.notna().all().all(), c
        out[c] = p.to_numpy(float)
    acc, tcode = np.unique(ep.account.to_numpy(), return_inverse=True)
    day0 = int(ep.start_ms.min() // DAY)
    dcode = (ep.start_ms.to_numpy() // DAY - day0).astype(int)
    n_tr = np.bincount(tcode)
    w = np.minimum(1.0, 10.0 / n_tr[tcode])
    half = ((out['destroyed'] >= 0.5 * out['posted']) & (out['posted'] > 0)).astype(float)
    np.savez_compressed(f'{HERE}/work/panel.npz', arms=np.array(ARMS), tcode=tcode, dcode=dcode, day0=day0, w=w,
                        start_ms=ep.start_ms.to_numpy(), liq=out['liq_events'], dest=out['destroyed'], half=half,
                        cut_o=out['cut_orders'], cut_n=out['cut_notional'], inc_o=out['increase_orders'][:, 0],
                        inc_n=out['increase_notional'][:, 0])
    print('episodes', n, 'traders', len(acc), 'days with an episode start', len(np.unique(dcode)), 'day span', dcode.max() + 1,
          'first day', pd.to_datetime(day0 * DAY, unit='ms').date(), 'last day', pd.to_datetime((day0 + dcode.max()) * DAY, unit='ms').date())
    print('arms', len(ARMS))
