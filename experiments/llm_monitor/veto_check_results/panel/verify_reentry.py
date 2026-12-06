"""Panel claim (microstructure seat): the stop and close arms count positions the engine reopens from a recorded add."""
import glob, sys
import numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score
S = sys.argv[1]            # folder holding out/, out_sf/, out_open/ and out_re/ (copies of $DATA_ROOT/veto_check/*)
load = lambda d: pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f'{S}/{d}/veto-*.parquet'))], ignore_index=True)
ms = lambda x: int(pd.Timestamp(x, tz='UTC').timestamp() * 1000)
base, re = load('out').set_index('episode_id').sort_index(), load('out_re').set_index('episode_id').sort_index()
assert base.index.equals(re.index) and re.start_ms.max() < ms('2026-01-01')
worst = max(np.nanmax(np.abs(base[c].to_numpy(float) - re[c].to_numpy(float)) / np.maximum(1, np.abs(base[c].to_numpy(float))))
            for c in base.columns if base[c].dtype.kind in 'fi' and base[c].notna().any())
print(f'wrapper identity: {len(re)} episodes, largest relative difference {worst:.1e}')
re = re.reset_index()
ARMS = ('R0', 'stop', 'rule', 'close')

def beyond_p(y, s, w, p, bins=10):
    edges = np.unique(np.quantile(p, np.linspace(0, 1, bins + 1)))
    b = np.clip(np.searchsorted(edges, p, side='right') - 1, 0, len(edges) - 2); num = den = 0.0
    for i in range(len(edges) - 1):
        k = b == i
        if k.sum() > 20 and 0 < (y[k] * w[k]).sum() < w[k].sum():
            num += w[k].sum() * roc_auc_score(y[k], s[k], sample_weight=w[k]); den += w[k].sum()
    return num / den

sp = ms('2025-07-01'); tw = re[re.start_ms >= sp].groupby('trader_id').size()
t = re[re.flag_ms.notna() & (re.start_ms >= sp)].copy(); w = np.minimum(1.0, 10 / t.trader_id.map(tw)).to_numpy()
tr, code = np.unique(t.trader_id, return_inverse=True); rng = np.random.default_rng(0)
B = np.stack([np.bincount(rng.integers(0, len(tr), len(tr)), minlength=len(tr)) for _ in range(1000)])[:, code] * w
ci = lambda v: tuple(np.percentile(B @ np.asarray(v, float), [2.5, 97.5]))
print('\nflagged episodes starting from 1 July 2025, weighted')
for a in ARMS:
    liq, rl = w @ t[f'{a}_liq_events'], w @ t[f'{a}_re_liq']
    print(f'  {a:5s} positions {w @ t[f"{a}_legs"]:8.0f}, reopened {w @ t[f"{a}_re_legs"]:7.0f} ({100*(w @ t[f"{a}_re_legs_50x"])/max(w @ t[f"{a}_re_legs"],1e-9):.0f}% above 50x) | '
          f'liquidations {liq:6.0f}, on reopened {rl:6.0f} ({100*rl/liq:.0f}%) | collateral lost ${(w @ t[f"{a}_destroyed"])/1e6:5.1f}M, on reopened ${(w @ t[f"{a}_re_destroyed"])/1e6:5.2f}M, '
          f'posted to reopened ${(w @ t[f"{a}_re_posted"])/1e6:5.2f}M of ${(w @ t[f"{a}_posted"])/1e6:6.1f}M')
orig = {a: (t[f'{a}_liq_events'] - t[f'{a}_re_liq']).to_numpy(float) for a in ARMS}
for name, x in (('all positions', {a: t[f'{a}_liq_events'].to_numpy(float) for a in ARMS}), ('original positions only', orig)):
    ex, cl = x['stop'] - x['rule'], x['close'] - x['rule']
    y = (ex <= 0).astype(int); p = t.p_liq_24h.to_numpy(); lev = t.leverage.fillna(1e9).to_numpy()
    print(f'  {name:24s} liquidations as traded {w@x["R0"]:.0f}, stop {w@x["stop"]:.0f}, rule {w@x["rule"]:.0f}, close {w@x["close"]:.0f}')
    print(f'  {"":24s} veto every cut: {w@ex:+.0f} [{ci(ex)[0]:+.0f}, {ci(ex)[1]:+.0f}] against the rule; close at first flag: {w@cl:+.0f} [{ci(cl)[0]:+.0f}, {ci(cl)[1]:+.0f}]')
    print(f'  {"":24s} "no extra liquidation" true in {100*np.average(y, weights=w):.1f}%; AUC -p {roc_auc_score(y, -p, sample_weight=w):.3f}, -leverage {roc_auc_score(y, -lev, sample_weight=w):.3f}; '
          f'beyond p: -leverage {beyond_p(y, -lev, w, p):.3f}')
fl = re[re.flag_ms.notna()]
print('\nall 2025 flagged, unweighted: close minus rule liquidations %+d, on original positions %+d; episodes with more liquidations under close than as traded %d, on original positions %d' % (
    (fl.close_liq_events - fl.rule_liq_events).sum(), ((fl.close_liq_events - fl.close_re_liq) - (fl.rule_liq_events - fl.rule_re_liq)).sum(),
    (fl.close_liq_events > fl.R0_liq_events).sum(), ((fl.close_liq_events - fl.close_re_liq) > (fl.R0_liq_events - fl.R0_re_liq)).sum()))
