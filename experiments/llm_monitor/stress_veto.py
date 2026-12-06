"""Stress test of the go/no-go check (score_veto.py). No LLM, 2025 episodes only.

The check said: at the first flag, nothing predicts whether the rule's cut helps beyond the rule's own probability.
This asks whether that survives
  labels     net profit and loss, collateral lost, liquidations, and net with no extra liquidation;
  splits     memory to 1 April, 1 July (the check) and 1 October, and a memory that grows month by month;
  neighbours 10, 25 and 100 nearest cases;
  inputs     boosted trees with each group of inputs removed, and with the rule's probability plus one group;
  later      the same decision at a later flagged review (veto_check.py --later), with what happened since the first;
  waive      waive the rule's cuts in the episodes each predictor calls safest, and count the liquidations that costs.
Two scores per predictor: the AUC, and the AUC within tenths of the rule's probability ("beyond p": 0.50 means the
predictor only repeats the rule's own number). For net labels also the gain of acting on the top quarter, in dollars
and per dollar posted. Weights and intervals as score_veto.py.
  python stress_veto.py --res <veto_check out> [--out stress.json] [--only 5,6]
"""
import argparse
import glob
import json
import os
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score

import score_veto as S

warnings.filterwarnings('ignore')
DAY, DRAWS = S.DAY, 200
GROUPS = dict(position=['p_liq_24h', 'dist_sigma', 'leverage', 'collateral_left_share', 'unrealised_return', 'rule_keep',
                        'hours_held', 'log_size', 'log_coll', 'is_long', 'is_btc', 'trims_so_far'],
              account=['flag_hours', 'flagged_legs', 'open_legs', 'flagged_size_share'],
              market=['ret_60', 'ret_1440', 'ret_10080', 'mkt_high_low_range_60', 'mkt_high_low_range_1440',
                      'mkt_high_low_range_10080', 'mkt_realised_vol_day_60', 'mkt_realised_vol_day_1440',
                      'mkt_ewma_vol_day_60', 'mkt_vol_vs_7day_median_60'],
              order=['order_adds', 'order_log_notional', 'order_minutes'],
              trader=S.HIST)
PATH = ['flag_index', 'hours_since_first_flag', 'p_first', 'size_vs_first', 'coll_vs_first']
assert sorted(sum((GROUPS[g] for g in ('position', 'account', 'market', 'order')), [])) == sorted(S.NUM)


def history(d, fl, y):
    """score_veto.history without the loop over rows: the trader's record as it stood a day before each flag."""
    out = np.full((len(fl), 5), np.nan)
    base = y.mean()
    da = {t: g for t, g in d[['trader_id', 'end_ms', 'rule_liq_events', 'rule_ledger_net', 'rule_posted']].groupby('trader_id')}
    f = pd.DataFrame(dict(t=fl.trader_id.to_numpy(), end=fl.end_ms.to_numpy(), at=fl.flag_ms.to_numpy(), y=y, i=np.arange(len(fl))))
    for t, g in f.groupby('t'):
        a = da[t].sort_values('end_ms')
        known = a.end_ms.to_numpy() + DAY
        liq = np.concatenate([[0], np.cumsum(a.rule_liq_events.to_numpy() > 0)])
        net = np.concatenate([[0], np.cumsum((a.rule_ledger_net / a.rule_posted.clip(lower=1)).clip(-1, 1).to_numpy())])
        gs = g.sort_values('end')
        ys = np.concatenate([[0], np.cumsum(gs.y.to_numpy())])
        na = np.searchsorted(known, g['at'].to_numpy(), side='right')
        nf = np.searchsorted(gs.end.to_numpy() + DAY, g['at'].to_numpy(), side='right')
        i = g.i.to_numpy()
        out[i, 0], out[i, 1] = na, nf
        out[i, 2] = (ys[nf] + 2 * base) / (nf + 2)
        with np.errstate(invalid='ignore', divide='ignore'):
            out[i, 3], out[i, 4] = np.where(na > 0, liq[na] / na, np.nan), np.where(na > 0, net[na] / na, np.nan)
    return pd.DataFrame(out, columns=S.HIST, index=fl.index)


def trees(X, y):
    return HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0,
                                          random_state=0).fit(X, y)


def predict(fl, H, y, m, t, k=25, feats=None, with_trees=True):
    """Test scores and, for each predictor, whether the memory would call the case top-quarter."""
    feats = feats or S.NUM
    X = fl[feats].to_numpy(float)
    Hf = H.fillna(H[m].median()).fillna(0).to_numpy(float)
    Xh = np.column_stack([X, Hf])
    s, a = {}, {}

    def put(name, test, mem):
        s[name], a[name] = test, test > np.quantile(mem, 0.75)
    p = fl.p_liq_24h.to_numpy()
    sign = 1 if np.corrcoef(p[m], y[m])[0, 1] >= 0 else -1                 # direction learned from the memory
    put('rule p', sign * p[t], sign * p[m])
    put('cases', S.knn_scores(X[m], y[m], X[t]), S.knn_scores(X[m], y[m], X[m], loo=True)) if k == 25 else None
    if k != 25:
        S.K = k
        put(f'cases k={k}', S.knn_scores(X[m], y[m], X[t]), S.knn_scores(X[m], y[m], X[m], loo=True))
        S.K = 25
        return s, a
    put('trader', H.past_rate[t].to_numpy(), H.past_rate[m].to_numpy())
    put('both', S.knn_scores(Xh[m], y[m], Xh[t]), S.knn_scores(Xh[m], y[m], Xh[m], loo=True))
    if with_trees:
        order = np.argsort(fl.flag_ms[m].to_numpy())
        cut = int(len(order) * 0.7)
        early = trees(Xh[m][order[:cut]], y[m][order[:cut]])
        put('trees', trees(Xh[m], y[m]).predict_proba(Xh[t])[:, 1], early.predict_proba(Xh[m][order[cut:]])[:, 1])
    return s, a


def beyond_p(y, s, w, p, bins=10):
    """AUC within tenths of the rule's probability, averaged by weight."""
    edges = np.unique(np.quantile(p, np.linspace(0, 1, bins + 1)))
    b = np.clip(np.searchsorted(edges, p, side='right') - 1, 0, len(edges) - 2)
    num = den = 0.0
    for i in range(len(edges) - 1):
        k = b == i
        if k.sum() > 20 and 0 < (y[k] * w[k]).sum() < w[k].sum():
            num += w[k].sum() * roc_auc_score(y[k], s[k], sample_weight=w[k])
            den += w[k].sum()
    return num / den if den else np.nan


def measure(y, p, w, traders, scores, acts, gain=None, rel=None, draws=DRAWS):
    tr, code = np.unique(traders, return_inverse=True)
    rng = np.random.default_rng(0)
    B = np.stack([np.bincount(rng.integers(0, len(tr), len(tr)), minlength=len(tr)) for _ in range(draws)])[:, code] * w
    out = dict(n=int(len(y)), traders=int(len(tr)), base_rate=float(np.average(y, weights=w)), predictors={})
    for name, s in scores.items():
        r = dict(auc=float(S.wauc(y, s, w)), auc_ci=[float(x) for x in np.nanpercentile([S.wauc(y, s, b) for b in B], [2.5, 97.5])],
                 beyond_p=float(beyond_p(y, s, w, p)),
                 beyond_p_ci=[float(x) for x in np.nanpercentile([beyond_p(y, s, b, p) for b in B[:100]], [2.5, 97.5])])
        if gain is not None:
            act = acts[name]
            r.update(acts_on=float(np.average(act, weights=w)), net_usd=float(w @ (gain * act)),
                     net_usd_ci=[float(x) for x in np.percentile(B @ (gain * act), [2.5, 97.5])],
                     net_per_posted=float(w @ (rel * act) / w.sum()),
                     net_per_posted_ci=[float(x) for x in np.percentile((B @ (rel * act)) / B.sum(1), [2.5, 97.5])])
        out['predictors'][name] = r
    return out


def weights(d, fl, t, start):
    tw = d[d.start_ms >= start].groupby('trader_id').size()
    return np.minimum(1.0, 10 / fl.trader_id.map(tw).fillna(1).to_numpy())[t]


def show(title, r, money=False):
    print(f"\n{title}: {r['n']} test episodes, {r['traders']} traders, base rate {100 * r['base_rate']:.1f}%")
    for name, p in r['predictors'].items():
        line = (f"  {name:14s} AUC {p['auc']:.3f} [{p['auc_ci'][0]:.3f}, {p['auc_ci'][1]:.3f}]   beyond p {p['beyond_p']:.3f} "
                f"[{p['beyond_p_ci'][0]:.3f}, {p['beyond_p_ci'][1]:.3f}]")
        if money and 'net_usd' in p:
            line += (f"   top quarter: {p['net_usd'] / 1e6:+.2f}M [{p['net_usd_ci'][0] / 1e6:+.2f}, {p['net_usd_ci'][1] / 1e6:+.2f}], "
                     f"{100 * p['net_per_posted']:+.2f}% of posted [{100 * p['net_per_posted_ci'][0]:+.2f}, {100 * p['net_per_posted_ci'][1]:+.2f}]")
        print(line, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--res', required=True)
    ap.add_argument('--out', default=None)
    ap.add_argument('--only', default='1,2,3,4,5,6', help='sections to run; 2 to 4 need 1')
    a = ap.parse_args()
    want = set(a.only.split(','))
    path = a.out or f'{a.res}/stress.json'
    d = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f'{a.res}/veto-*.parquet'))], ignore_index=True)
    fl = S.features(d[d.flag_ms.notna()]).reset_index(drop=True)
    posted = fl.rule_posted.clip(lower=1).to_numpy()
    gain = dict(veto=(fl.stop_ledger_net - fl.rule_ledger_net).to_numpy(), close=(fl.close_ledger_net - fl.rule_ledger_net).to_numpy())
    labels = {
        'veto, net': (gain['veto'] > 0, 'veto'),
        'veto, collateral lost': ((fl.stop_destroyed < fl.rule_destroyed).to_numpy(), None),
        'veto, no extra liquidation': ((fl.stop_liq_events <= fl.rule_liq_events).to_numpy(), None),
        'veto, net and no extra liquidation': ((gain['veto'] > 0) & (fl.stop_liq_events <= fl.rule_liq_events).to_numpy(), None),
        'close, net': (gain['close'] > 0, 'close'),
        'close, collateral lost': ((fl.close_destroyed < fl.rule_destroyed).to_numpy(), None),
        'close, fewer liquidations': ((fl.close_liq_events < fl.rule_liq_events).to_numpy(), None)}
    res = json.load(open(path)) if os.path.exists(path) else {}
    p = fl.p_liq_24h.to_numpy()
    end, start = fl.end_ms.to_numpy(), fl.start_ms.to_numpy()

    def run(title, y, split, g=None, stop=None, money=False, **kw):
        y = y.astype(int)
        H = kw.pop('H', None)
        H = history(d, fl, y) if H is None else H
        m, t = end + DAY <= S.ms(split), (start >= S.ms(split)) & (start < (S.ms(stop) if stop else np.inf))
        s, acts = predict(fl, H, y, m, t, **kw)
        r = measure(y[t], p[t], weights(d, fl, t, S.ms(split)), fl.trader_id.to_numpy()[t], s, acts,
                    None if g is None else gain[g][t], None if g is None else np.clip(gain[g][t] / posted[t], -1, 1))
        show(title, r, money)
        return r, H

    if want & {"1", "2", "3", "4"}:
        print('== 1. Labels (memory to 1 July, test from 1 July)')
        hist = {}
        for name, (y, g) in labels.items():
            res[f'label: {name}'], hist[name] = run(name, y, '2025-07-01', g, money=g is not None)

        print('\n== 2. Split dates (veto and close, net)')
        for name in ('veto, net', 'close, net'):
            y, g = labels[name]
            for split in ('2025-04-01', '2025-10-01'):
                res[f'split {split}: {name}'], _ = run(f'{name}, memory to {split}', y, split, g, money=True, H=hist[name])
            # a memory that grows: each month is scored with everything known before it
            y = y.astype(int)
            months = pd.date_range('2025-07-01', '2026-01-01', freq='MS').strftime('%Y-%m-%d').tolist()
            S_, A_, T_ = {}, {}, []
            for lo, hi in zip(months[:-1], months[1:]):
                m, t = end + DAY <= S.ms(lo), (start >= S.ms(lo)) & (start < S.ms(hi))
                s, acts = predict(fl, hist[name], y, m, t)
                T_.append(np.flatnonzero(t))
                for k2 in s:
                    S_.setdefault(k2, []).append(s[k2])
                    A_.setdefault(k2, []).append(acts[k2])
            idx = np.concatenate(T_)
            tmask = np.zeros(len(fl), bool)
            tmask[idx] = True
            w = np.minimum(1.0, 10 / fl.trader_id.map(d[d.start_ms >= S.ms('2025-07-01')].groupby('trader_id').size()).fillna(1).to_numpy())[idx]
            r = measure(y[idx], p[idx], w, fl.trader_id.to_numpy()[idx], {k2: np.concatenate(v) for k2, v in S_.items()},
                        {k2: np.concatenate(v) for k2, v in A_.items()}, gain[g][idx], np.clip(gain[g][idx] / posted[idx], -1, 1))
            show(f'{name}, memory grows monthly', r, True)
            res[f'growing memory: {name}'] = r

        print('\n== 3. Number of neighbours (veto, net)')
        y, g = labels['veto, net']
        for k in (10, 100):
            res[f'k={k}'], _ = run(f'{k} nearest cases', y, '2025-07-01', g, money=True, H=hist['veto, net'], k=k)

        print('\n== 4. What each group of inputs adds (boosted trees; veto and close, net)')
        for name in ('veto, net', 'close, net'):
            y = labels[name][0].astype(int)
            H = hist[name]
            m, t = end + DAY <= S.ms('2025-07-01'), start >= S.ms('2025-07-01')
            w = weights(d, fl, t, S.ms('2025-07-01'))
            full = pd.concat([fl[S.NUM], H.fillna(H[m].median()).fillna(0)], axis=1)
            sets = {'everything': list(full.columns), 'rule p alone': ['p_liq_24h']}
            for gname, cols in GROUPS.items():
                sets[f'without {gname}'] = [c for c in full.columns if c not in cols]
            for gname, cols in GROUPS.items():
                if gname != 'position':
                    sets[f'rule p + {gname}'] = ['p_liq_24h'] + cols
            scores = {k2: trees(full[c][m].to_numpy(float), y[m]).predict_proba(full[c][t].to_numpy(float))[:, 1] for k2, c in sets.items()}
            r = measure(y[t], p[t], w, fl.trader_id.to_numpy()[t], scores, {}, draws=100)
            show(f'inputs, {name}', r)
            res[f'inputs: {name}'] = r

    later = sorted(glob.glob(f'{a.res}/later-*.parquet'))
    if later and '5' in want:
        print('\n== 5. The same decision at a later flagged review')
        L = pd.concat([pd.read_parquet(f) for f in later], ignore_index=True)
        L = S.features(L).reset_index(drop=True)
        L['flag_index'], L['hours_since_first_flag'] = np.log1p(L.flag_index), np.log1p(L.hours_since_first_flag)
        L['size_vs_first'], L['coll_vs_first'] = L.size_vs_first.clip(0, 5), L.coll_vs_first.clip(0, 5)
        postedL = L.rule_posted.clip(lower=1).to_numpy()
        m, t = (L.end_ms + DAY <= S.ms('2025-07-01')).to_numpy(), (L.start_ms >= S.ms('2025-07-01')).to_numpy()
        w = weights(d, L, t, S.ms('2025-07-01'))
        for name, arm in (('veto from then on', 'stop'), ('close from then on', 'close')):
            gL = (L[f'{arm}_ledger_net'] - L.rule_ledger_net).to_numpy()
            todo = {'net': gL > 0}
            if arm == 'stop':
                todo['no extra liquidation'] = (L.stop_liq_events <= L.rule_liq_events).to_numpy()
            for lab, y in todo.items():
                y, money = y.astype(int), lab == 'net'
                H = history(d, L, y)
                s, acts = predict(L, H, y, m, t, feats=S.NUM + PATH)
                s0, a0 = predict(L, H, y, m, t, feats=S.NUM)         # the same without what happened since the first flag
                s['trees, no path'], acts['trees, no path'] = s0['trees'], a0['trees']
                r = measure(y[t], L.p_liq_24h.to_numpy()[t], w, L.trader_id.to_numpy()[t], s, acts,
                            gL[t] if money else None, np.clip(gL[t] / postedL[t], -1, 1) if money else None)
                show(f'{name}, {lab}', r, money)
                res[f'later: {name}, {lab}'] = r

    if '6' in want:
        print("\n== 6. Waive the rule's cuts where a predictor of 'no extra liquidation' says it is safest")
        yall = (fl.stop_liq_events <= fl.rule_liq_events).to_numpy().astype(int)
        H = history(d, fl, yall)
        for split in ('2025-04-01', '2025-07-01', '2025-10-01'):
            m, t = end + DAY <= S.ms(split), start >= S.ms(split)
            w, F = weights(d, fl, t, S.ms(split)), fl[t]
            dliq = (F.stop_liq_events - F.rule_liq_events).to_numpy()
            avoided = (F.R0_liq_events - F.rule_liq_events).to_numpy()
            s, _ = predict(fl, H, yall, m, t)
            tr, code = np.unique(F.trader_id, return_inverse=True)
            rng = np.random.default_rng(0)
            B = np.stack([np.bincount(rng.integers(0, len(tr), len(tr)), minlength=len(tr)) for _ in range(500)])[:, code] * w
            out = dict(n=int(t.sum()), rule_avoids=float(w @ avoided), waive_all_loses=float(w @ dliq), shares={})
            print(f"\nmemory to {split}: {out['n']} flagged test episodes; the rule avoids {out['rule_avoids']:.0f} liquidations; "
                  f"waiving every cut loses {out['waive_all_loses']:.0f} ({100 * out['waive_all_loses'] / out['rule_avoids']:.1f}%)")
            for frac in (0.10, 0.25, 0.50):
                lost = {}
                for k, v in s.items():
                    o = np.argsort(-v, kind='stable')
                    act = np.zeros(len(v), bool)
                    act[o[np.cumsum(w[o]) / w.sum() <= frac]] = True
                    lost[k] = ((w @ (dliq * act)) / (w @ avoided), (B @ (dliq * act)) / (B @ avoided))
                row = {}
                for k, (v, b) in lost.items():
                    dif = b - lost['rule p'][1]
                    row[k] = dict(lost=float(v), ci=[float(x) for x in np.percentile(b, [2.5, 97.5])],
                                  vs_rule_p=float(v - lost['rule p'][0]), vs_rule_p_ci=[float(x) for x in np.percentile(dif, [2.5, 97.5])])
                out['shares'][str(frac)] = row
                print(f'  waive the safest {int(100 * frac)}%: avoided liquidations lost, and the difference from ranking by the rule\'s p')
                for k, r in row.items():
                    print(f"    {k:8s} {100 * r['lost']:.2f}% [{100 * r['ci'][0]:.2f}, {100 * r['ci'][1]:.2f}]"
                          + ('' if k == 'rule p' else f"   {100 * r['vs_rule_p']:+.2f} [{100 * r['vs_rule_p_ci'][0]:+.2f}, {100 * r['vs_rule_p_ci'][1]:+.2f}]"), flush=True)
            res[f'waive: memory to {split}'] = out
    json.dump(res, open(path, 'w'), indent=1)


if __name__ == '__main__':
    main()
