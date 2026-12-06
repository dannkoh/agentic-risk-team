"""Score the go/no-go check (veto_check.py). No LLM.

For each episode the rule flags, two labels, both in the trader's net profit and loss:
  veto   the exit stop alone beat the rule (the rule's cuts hurt);
  close  closing at the first flag beat the rule (the rule's cuts were too small).
Memory: flagged episodes whose outcome was known by --split (ended a day before). Test: episodes starting on or after
--split. Each predictor sees only what was known at the first flag. Test episodes are weighted min(1, 10 / the trader's
test-window episodes); intervals are whole-trader bootstrap draws.
  rule p    the rule's own liquidation probability
  cases     nearest past cases on the position, account and market at the flag
  trader    the trader's own past record of the same label
  both      nearest cases with the trader's record as one more feature
  trees     boosted trees on everything (a ceiling for these inputs, not a simple lookup)
Decision rule, fixed before the run: GO if cases, trader or both reach AUC 0.60 and acting on their top quarter beats
the rule with the 95% interval above zero; NO-GO if nothing, trees included, reaches 0.55; otherwise IN BETWEEN.
  python score_veto.py --res <veto_check out> [--split 2025-07-01]
"""
import argparse
import glob
import json

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.neighbors import NearestNeighbors

DAY = 86_400_000
K = 25
DRAWS = 1000
ARMS = ('R0', 'stop', 'rule', 'close')
NUM = ['p_liq_24h', 'dist_sigma', 'leverage', 'collateral_left_share', 'unrealised_return', 'rule_keep', 'hours_held',
       'flag_hours', 'log_size', 'log_coll', 'flagged_legs', 'open_legs', 'flagged_size_share', 'is_long', 'is_btc',
       'trims_so_far', 'order_adds', 'order_log_notional', 'order_minutes',
       'ret_60', 'ret_1440', 'ret_10080', 'mkt_high_low_range_60', 'mkt_high_low_range_1440', 'mkt_high_low_range_10080',
       'mkt_realised_vol_day_60', 'mkt_realised_vol_day_1440', 'mkt_ewma_vol_day_60', 'mkt_vol_vs_7day_median_60']
HIST = ['past_episodes', 'past_flagged', 'past_rate', 'past_liq_rate', 'past_net_share']


def ms(day):
    return int(pd.Timestamp(day, tz='UTC').timestamp() * 1000)


def features(d):
    d = d.copy()
    side = np.where(d.side == 'long', 1.0, -1.0)
    d['is_long'], d['is_btc'] = (side > 0).astype(float), (d.asset == 'BTC').astype(float)
    d['log_size'], d['log_coll'] = np.log10(d.size_usd.clip(lower=1)), np.log10(d.collateral_usd.clip(lower=1))
    d['leverage'] = d.leverage.clip(upper=200).fillna(200)
    d['dist_sigma'] = d.dist_sigma.clip(upper=20).fillna(20)
    d['hours_held'], d['flag_hours'] = np.log1p(d.hours_held.clip(lower=0)), np.log1p(d.flag_hours)
    d['order_adds'] = d.order_adds_to_held_position.fillna(False).astype(float)
    d['order_log_notional'] = np.log10(d.order_notional_usd.fillna(0).clip(lower=1))
    d['order_minutes'] = np.log1p(d.order_minutes_ago.fillna(10_000).clip(upper=10_000))
    for w in (60, 1440, 10080):                 # return in the position's favour
        d[f'ret_{w}'] = side * d[f'mkt_return__{w}']
    return d


def history(all_eps, flagged, label):
    """The trader's own record as it stood at each flag: episodes whose outcome was known a day before it."""
    out = {c: np.zeros(len(flagged)) for c in HIST}
    base = flagged[label].mean()
    known = {t: g.sort_values('end_ms') for t, g in all_eps.groupby('trader_id')}
    fl = {t: g.sort_values('end_ms') for t, g in flagged.groupby('trader_id')}
    for i, (t, at) in enumerate(zip(flagged.trader_id, flagged.flag_ms)):
        g = known[t]
        g = g[g.end_ms + DAY <= at]
        f = fl[t]
        f = f[f.end_ms + DAY <= at]
        out['past_episodes'][i], out['past_flagged'][i] = len(g), len(f)
        out['past_rate'][i] = (f[label].sum() + 2 * base) / (len(f) + 2)          # shrunk to the base rate
        out['past_liq_rate'][i] = (g.rule_liq_events > 0).mean() if len(g) else np.nan
        out['past_net_share'][i] = (g.rule_ledger_net / g.rule_posted.clip(lower=1)).clip(-1, 1).mean() if len(g) else np.nan
    return pd.DataFrame(out, index=flagged.index)


def wauc(y, s, w):
    return roc_auc_score(y, s, sample_weight=w) if 0 < (y * w).sum() < w.sum() else np.nan


def knn_scores(Xm, ym, Xt, loo=False):
    mu, sd = Xm.mean(0), Xm.std(0) + 1e-9
    nn = NearestNeighbors(n_neighbors=K + int(loo)).fit((Xm - mu) / sd)
    idx = nn.kneighbors((Xt - mu) / sd, return_distance=False)
    return ym[idx[:, int(loo):]].mean(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--res', required=True)
    ap.add_argument('--split', default='2025-07-01')
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    d = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f'{a.res}/veto-*.parquet'))], ignore_index=True)
    split = ms(a.split)
    fl = features(d[d.flag_ms.notna()]).reset_index(drop=True)
    fl['gain_veto'], fl['gain_close'] = fl.stop_ledger_net - fl.rule_ledger_net, fl.close_ledger_net - fl.rule_ledger_net
    fl['veto'], fl['close'] = (fl.gain_veto > 0).astype(int), (fl.gain_close > 0).astype(int)
    res = dict(split=a.split, episodes=len(d), flagged=len(fl), traders=int(d.trader_id.nunique()))

    mem, test = fl.end_ms + DAY <= split, fl.start_ms >= split
    tw = d[d.start_ms >= split].groupby('trader_id').size()               # every test-window episode counts for the weight
    w = np.minimum(1.0, 10 / fl.trader_id.map(tw).fillna(1).to_numpy())[test.to_numpy()]
    tr, code = np.unique(fl.trader_id[test], return_inverse=True)
    rng = np.random.default_rng(0)
    B = np.stack([np.bincount(rng.integers(0, len(tr), len(tr)), minlength=len(tr)) for _ in range(DRAWS)])[:, code] * w
    res.update(memory=int(mem.sum()), test=int(test.sum()), test_traders=int(len(tr)))

    T = fl[test]
    arms = {arm: {k: float(w @ T[f'{arm}_{k}']) for k in ('ledger_net', 'destroyed', 'liq_events', 'exposure')} for arm in ARMS}
    for arm in ('stop', 'close'):
        diff = (T[f'{arm}_ledger_net'] - T.rule_ledger_net).to_numpy()
        arms[arm]['net_vs_rule'] = float(w @ diff)
        arms[arm]['net_vs_rule_ci'] = [float(x) for x in np.percentile(B @ diff, [2.5, 97.5])]
    res['arms_on_test'] = arms

    for label in ('veto', 'close'):
        gain = fl[f'gain_{label}'].to_numpy()
        H = history(d, fl, label)
        X = fl[NUM].to_numpy(float)
        Xh = np.column_stack([X, H.fillna(H[mem].median()).to_numpy(float)])
        y = fl[label].to_numpy()
        m, t = mem.to_numpy(), test.to_numpy()
        scores, mem_scores = {}, {}
        lr = LogisticRegression().fit(fl[['p_liq_24h']][m], y[m])
        scores['rule p'], mem_scores['rule p'] = lr.predict_proba(fl[['p_liq_24h']][t])[:, 1], lr.predict_proba(fl[['p_liq_24h']][m])[:, 1]
        scores['cases'], mem_scores['cases'] = knn_scores(X[m], y[m], X[t]), knn_scores(X[m], y[m], X[m], loo=True)
        scores['trader'], mem_scores['trader'] = H.past_rate[t].to_numpy(), H.past_rate[m].to_numpy()
        scores['both'], mem_scores['both'] = knn_scores(Xh[m], y[m], Xh[t]), knn_scores(Xh[m], y[m], Xh[m], loo=True)
        cut = int(m.sum() * 0.7)                     # trees: thresholds from the later part of the memory, never the test
        order = np.argsort(fl.flag_ms[m].to_numpy())
        gb = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0,
                                            random_state=0).fit(Xh[m][order[:cut]], y[m][order[:cut]])
        scores['trees'] = gb.predict_proba(Xh[t])[:, 1]
        mem_scores['trees'] = gb.predict_proba(Xh[m][order[cut:]])[:, 1]
        gb_full = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0,
                                                 random_state=0).fit(Xh[m], y[m])
        scores['trees'] = gb_full.predict_proba(Xh[t])[:, 1]

        yt, gt = y[t], gain[t]
        dliq = (T[f"{'stop' if label == 'veto' else 'close'}_liq_events"] - T.rule_liq_events).to_numpy()
        out = dict(base_rate=float(np.average(yt, weights=w)), memory_base_rate=float(y[m].mean()),
                   always=dict(net=float(w @ gt), ci=[float(x) for x in np.percentile(B @ gt, [2.5, 97.5])]),
                   oracle=float(w @ np.maximum(gt, 0)), predictors={})
        for name, s in scores.items():
            auc = wauc(yt, s, w)
            aucs = [wauc(yt, s, b) for b in B[:300]]
            thr = np.quantile(mem_scores[name], 0.75)             # act on what the memory calls the top quarter
            act = s > thr
            val = B @ (gt * act)
            out['predictors'][name] = dict(auc=float(auc), auc_ci=[float(x) for x in np.nanpercentile(aucs, [2.5, 97.5])],
                                           acted_share=float(np.average(act, weights=w)), net=float(w @ (gt * act)),
                                           net_ci=[float(x) for x in np.percentile(val, [2.5, 97.5])],
                                           liquidations=float(w @ (dliq * act)))
        simple = [out['predictors'][n] for n in ('cases', 'trader', 'both')]
        best = max(p['auc'] for p in out['predictors'].values())
        out['verdict'] = ('GO' if any(p['auc'] >= 0.60 and p['net_ci'][0] > 0 for p in simple)
                          else 'NO-GO' if best < 0.55 else 'IN BETWEEN')
        res[label] = out

    path = a.out or f'{a.res}/score.json'
    json.dump(res, open(path, 'w'), indent=1)
    print(f"{res['episodes']} episodes of {res['traders']} traders, {res['flagged']} flagged; memory {res['memory']}, "
          f"test {res['test']} ({res['test_traders']} traders); split {a.split}")
    print('\nArms on the flagged test episodes (weighted):')
    for arm, v in arms.items():
        extra = f"   net vs rule {v['net_vs_rule']:+,.0f} [{v['net_vs_rule_ci'][0]:+,.0f}, {v['net_vs_rule_ci'][1]:+,.0f}]" if 'net_vs_rule' in v else ''
        print(f"  {arm:5s} net {v['ledger_net']:>12,.0f}  lost {v['destroyed']:>12,.0f}  liquidations {v['liq_events']:>7.1f}{extra}")
    for label in ('veto', 'close'):
        o = res[label]
        print(f"\n== {label}: better than the rule in {100 * o['base_rate']:.1f}% of test episodes (memory {100 * o['memory_base_rate']:.1f}%); "
              f"always {o['always']['net']:+,.0f} [{o['always']['ci'][0]:+,.0f}, {o['always']['ci'][1]:+,.0f}]; perfect {o['oracle']:+,.0f}")
        for name, p in o['predictors'].items():
            print(f"  {name:7s} AUC {p['auc']:.3f} [{p['auc_ci'][0]:.3f}, {p['auc_ci'][1]:.3f}]  acts on {100 * p['acted_share']:.0f}%  "
                  f"net vs rule {p['net']:+,.0f} [{p['net_ci'][0]:+,.0f}, {p['net_ci'][1]:+,.0f}]  liquidations {p['liquidations']:+.1f}")
        print(f"  verdict: {o['verdict']}")


if __name__ == '__main__':
    main()
