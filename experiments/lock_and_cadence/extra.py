"""Supporting statistics for results.md (trader-capped weights, as in summarize.py).

Usage: python -B extra.py PARTS_DIR OUT_JSON
- stop-out count distribution among stopped episodes for every stop variant;
- re-entry after the first stop (RESTART / COOLOFF): controlled exposure held after the first stop, from
  removed-after-stop under LOCK (equal to the as-traded exposure after the stop, the LOCK book being flat)
  minus removed-after-stop under the variant (the first stop is at the same minute in every variant);
- how exposure removed splits before/after the first stop for the lock arms.
"""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, __file__.rsplit('/', 1)[0])
from summarize import load  # noqa: E402


def main(parts, out):
    d = load(parts)
    base = d[d.arm == 'as_traded'].set_index(['account', 'episode']).sort_index()
    index = base.index
    accounts, code = np.unique(index.get_level_values('account'), return_inverse=True)
    w = np.minimum(1.0, 10 / np.bincount(code))[code]
    arm = {a: g.set_index(['account', 'episode']).loc[index] for a, g in d.groupby('arm')}
    res = {}
    lock_after = (arm['lock']['removed_total'] - arm['lock']['removed_before_stop']).to_numpy()
    stopped = arm['lock']['stops'].to_numpy() >= 1
    for a in ('lock', 'restart', 'cooloff_60', 'cooloff_1440', 'cppi_gm_d120', 'cppi_gm_d120_restart',
              'cppi_mon_d120', 'cppi_mon_d120_restart'):
        if a not in arm:
            continue
        s = arm[a]['stops'].to_numpy()
        m = s >= 1
        ws = w[m]
        bins = {'1': (s[m] == 1), '2': (s[m] == 2), '3-5': (s[m] >= 3) & (s[m] <= 5), '6+': s[m] >= 6}
        r = dict(stopped_episodes=int(m.sum()), stops_total=int(s.sum()), max_stops=int(s.max()),
                 share_by_count={k: float(ws @ v / ws.sum()) for k, v in bins.items()})
        if a in ('restart', 'cooloff_60', 'cooloff_1440'):
            after = (arm[a]['removed_total'] - arm[a]['removed_before_stop']).to_numpy()
            held_after = lock_after - after              # controlled exposure after the first stop
            wl = w[stopped]
            r['share_of_stopped_with_new_risk_after_stop'] = float(wl @ (held_after[stopped] > 1e-6) / wl.sum())
            r['held_after_stop_vs_as_traded_after_stop'] = float((wl @ held_after[stopped]) / (wl @ lock_after[stopped]))
        res[a] = r
    # Exposure after the first breach as a share of all as-traded exposure (what LOCK can remove at most).
    exp0 = base['exposure'].to_numpy()
    res['as_traded_exposure_after_first_breach_share'] = float((w @ lock_after) / (w @ exp0))
    res['reaching_share_of_as_traded_exposure'] = float((w[stopped] @ exp0[stopped]) / (w @ exp0))
    with open(out, 'w') as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
