"""Verifier: where does arm (c)'s cap come from? For every episode, flag whether its recorded declared capital is the
cold-start value (the notional of the episode's first order, used when the trader had no episode ending in the
previous 30 days). For every capped episode under (c), find the anchor episode whose recorded capital set the cap
(the latest earlier episode, uncapped under (c), whose recorded capital equals the capped capital) and report how
much of (c)'s USD loss reduction comes from caps anchored on a cold-start capital."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
import sys

sys.path.insert(0, REPO_ROOT + '/experiments/wallet_chain')
from ids import trader_ids  # noqa: E402

CF = DATA_ROOT + '/cf'
HERE = REPO_ROOT + '/experiments/wallet_chain'


def _shard(path):
    ids = trader_ids()
    out = []
    for e in pickle.load(open(path, 'rb')):
        first = next(r for r in e['items'] if r['kind'] == 'increase')
        out.append((ids[e['account']], e['episode'], abs(e['capital'] - float(first['notional'])) <= 1e-9 * max(1.0, e['capital'])))
    return out


if __name__ == '__main__':
    with ProcessPoolExecutor(2) as pool:
        rows = [r for part in pool.map(_shard, sorted(glob.glob(CF + '/episodes/episodes-*.pkl'))) for r in part]
    cold = pd.DataFrame(rows, columns=['trader', 'episode', 'cold'])
    raw = pd.read_parquet(f'{HERE}/episode_arms.parquet')
    b = raw[raw.arm == 'stop'].sort_values(['trader', 'start_ms', 'episode']).reset_index(drop=True)
    c = raw[raw.arm == 'cap_loss'].sort_values(['trader', 'start_ms', 'episode']).reset_index(drop=True)
    b = b.merge(cold, on=['trader', 'episode'], how='left')
    print('episodes with cold-start capital: %.1f%%' % (100 * b.cold.mean()))
    lb, lc = (-b.pnl).clip(lower=0).to_numpy(), (-c.pnl).clip(lower=0).to_numpy()
    capped = (c.capital < c.recorded_capital - 1e-9).to_numpy()
    anchor_cold = np.zeros(len(c), bool)
    for idx in c.groupby('trader').indices.values():
        for j, i in enumerate(idx):
            if not capped[i]:
                continue
            for k in idx[:j][::-1]:
                if not capped[k] and abs(c.recorded_capital[k] - c.capital[i]) <= 1e-9 * c.capital[i]:
                    anchor_cold[i] = b.cold[k]
                    break
    red = lb - lc
    print('capped episodes', int(capped.sum()), 'anchored on a cold-start capital: %.1f%%' % (100 * anchor_cold[capped].mean()))
    print('share of (c) USD loss reduction from caps anchored on a cold-start capital: %.1f%%' % (100 * red[anchor_cold].sum() / red[capped].sum()))
    ratio = (c.capital / c.recorded_capital).to_numpy()
    print('median capped/recorded ratio: cold-anchored %.3f, other %.3f' % (np.median(ratio[capped & anchor_cold]), np.median(ratio[capped & ~anchor_cold])))
    # severity: share of (c)'s USD loss reduction by capped / recorded ratio; fully refused episodes; orders cut incl. margin rejections
    for lo, hi in ((0, 0.05), (0.05, 0.2), (0.2, 0.5), (0.5, 1.0001)):
        sel = capped & (ratio >= lo) & (ratio < hi)
        print(f'ratio [{lo}, {hi}): {int(sel.sum())} episodes, {red[sel].sum() / red[capped].sum():.1%} of the USD reduction, '
              f'net change ${(c.pnl - b.pnl)[sel].sum() / 1e6:+.2f}M')
    nofill = capped & (c.filled == 0).to_numpy() & (c.increases > 0).to_numpy()
    print('capped episodes with every increase refused by the margin check', int(nofill.sum()), '; of these filled under b', int((nofill & (b.filled > 0).to_numpy()).sum()))
    w = np.minimum(1.0, 10.0 / c.groupby('trader').episode.transform('size').to_numpy())
    print('orders cut under (c): %.2f%%; counting margin rejections as cuts: %.2f%%' % (
        100 * w @ c.cut_orders / (w @ c.increases), 100 * w @ (c.cut_orders + c.rejections) / (w @ c.increases)))
