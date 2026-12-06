"""Independent check of scores_long.csv from the stored predictions and the rows themselves. Splits are rebuilt here, not read
from core.Study, and are only then compared with it. Usage: python -B verify/verify.py scan|integrity|scores|boot|poison
scan       largest timestamp of every time column of every file the adapters read, from parquet statistics so no data is read
integrity  row counts, trader and row overlap between fit, validation, September and test; closed form of p_arith; adapter configs
scores     AUROC by sklearn.metrics.roc_auc_score(sample_weight=w), accuracy at 0.5 and barrier AUROC for every row of scores_long.csv
boot       the tree gate's test intervals redrawn here
poison     the tree gate refitted with labels and features of held-out rows replaced: what the rows must not touch must not move
Stored predictions are float32, which can tie values the float64 scoring kept apart, so scores also records the AUROC bounds over
every way of breaking a tie. The poison run gives float64 predictions of the tree gate and compares those within 1e-9 directly."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import csv
import glob
import importlib
import json
import os
import sys
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.stats import norm
from sklearn.metrics import roc_auc_score

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXP = os.environ.get('EXP_ROOT', REPO_ROOT + '/experiments')
HZ, LM, PERS = f'{EXP}/liquidation_hazard', f'{EXP}/liquidation_market', f'{EXP}/trader_persistence/data'
FROZEN = f'{EXP}/midterm_followups/frozen_label/work/frozen_labels.parquet'
STOPS = f'{EXP}/liquidation_stops/work/rows.parquet'
OUT = f'{ROOT}/out'
ms = lambda s: int(pd.Timestamp(s, tz='UTC').timestamp() * 1000)
JUL, SEP, OCT, END = ms('2024-07-01'), ms('2024-09-01'), ms('2024-10-01'), ms('2025-01-01')
DAY = 86_400_000
BAND = (0.01, 0.30)
TOL = 1e-9
REQUIRED = ['hazard__y24__A+S+T__hgb', 'hazard__y24__A+S+T__logistic', 'isolation__y24__A+S+T_placebo__hgb_seed0', 'market128__y24__A+S+T+M__hgb',
            'market128__y24__A+S+T+M__logistic', 'market128__y24__A+S+T+M_placebo__hgb', 'persistence__liq__S1H__hgb', 'persistence__liq__S1H__logistic',
            'hazard_embargo__y24__A+S+T__hgb', 'capacity__y24__A+S+T__hgb_leaf500_cap3000', 'collateral__y24__A+S+T__hgb_collateral_weighted',
            'stops__y24__A+S+T+O__hgb', 'liq_market__y24__A+S+T+Mdir__hgb', 'liq_market__y_frozen24__A+S+T+Mdir__hgb', 'regime__y24__A+S+T+R__hgb',
            'crowding__y24__A+S+T+crowding__hgb', 'path_base__y24__A+path_base__hgb']


def scan():
    files = [f'{HZ}/work/rows.parquet', FROZEN, STOPS, f'{EXP}/midterm_followups/market128/work/market_features.parquet', f'{LM}/work/market_raw.parquet',
             f'{LM}/work/market_raw_shift7.parquet', f'{LM}/work/market_raw_dayopen.parquet', f'{LM}/work/frozen.parquet',
             f'{EXP}/feature_families/crowding/features.parquet', f'{EXP}/feature_families/regime/features.parquet',
             f'{EXP}/feature_families/path/features.parquet', f'{PERS}/panel.parquet', f'{PERS}/episode_state.parquet']
    bad = 0
    for path in files:
        f = pq.ParquetFile(path)
        md = f.metadata
        print(f'{path.replace(EXP + "/", "")}: {md.num_rows} rows, {md.num_columns} columns, {md.num_row_groups} row groups')
        for j in range(md.num_columns):
            name = md.schema.column(j).name
            lo, hi, unknown = [], [], False
            for g in range(md.num_row_groups):
                s = md.row_group(g).column(j).statistics
                if s is None or not s.has_min_max:
                    unknown = True
                else:
                    lo.append(s.min)
                    hi.append(s.max)
            named = name.startswith(('t_', 'time')) or name.endswith(('_ms', '_time', '_hl', '_open', '_utc')) or name in ('t', 'timestamp')
            if unknown or not hi:
                print(f'  {name}: no statistics' + (' (time-named)' if named else ''))
                continue
            mn, mx = min(lo), max(hi)
            if hasattr(mx, 'isoformat'):
                mx_ms, mn_ms = pd.Timestamp(mx).timestamp() * 1000, pd.Timestamp(mn).timestamp() * 1000
            elif isinstance(mx, (int, float, np.integer, np.floating)):
                mx_ms, mn_ms = float(mx), float(mn)
            else:
                continue
            looks = 1.4e12 < mx_ms < 2.2e12
            if named or looks:
                flag = ' SEALED' if mx_ms >= END else ''
                bad += mx_ms >= END
                stamp = pd.to_datetime(mx_ms, unit='ms', utc=True) if looks else mx_ms
                print(f'  {name}: min {mn_ms:.0f} max {mx_ms:.0f} = {stamp}{flag}')
    print('columns at or after 2025-01-01:', bad)


def hazard_rows(path=None, frozen=True):
    r = pd.read_parquet(path or f'{HZ}/work/rows.parquet')
    assert r.t_src.max() < END
    if frozen:
        fr = pd.read_parquet(FROZEN, columns=['decision_id', 'leg_id', 'y_frozen24'])
        ids = r.decision_id.to_numpy()
        r = r.merge(fr, on=['decision_id', 'leg_id'], how='left', validate='1:1')
        assert (r.decision_id.to_numpy() == ids).all() and r.y_frozen24.notna().all()
    return r


def persistence_frame():
    d = pd.read_parquet(f'{PERS}/panel.parquet').sort_values(['trader', 'episode']).reset_index(drop=True)
    assert d.end_ms.max() < END
    st = pd.read_parquet(f'{PERS}/episode_state.parquet', columns=['account', 'episode'])
    code = {a: i for i, a in enumerate(sorted(st.account.unique()))}
    r = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['account', 'episode', 't_dec', 'p_arith'])
    r['trader'] = r.account.map(code)
    first = r[r.t_dec == r.groupby(['trader', 'episode']).t_dec.transform('min')]
    p = first.groupby(['trader', 'episode']).p_arith.max()
    d['barrier'] = p.reindex(pd.MultiIndex.from_frame(d[['trader', 'episode']])).to_numpy()
    assert d.barrier.notna().all()
    d['period'] = np.where(d.start_ms < OCT, 'train', 'test')
    d['w'] = np.minimum(1.0, 10.0 / d.groupby(['period', 'trader']).trader.transform('size').to_numpy())
    d['t_src'] = d.end_ms
    d['t_n_prev'] = d.n_prev_dev
    return d


def splits(d, embargo=False):
    train = (d.period == 'train').to_numpy()
    if embargo:
        train = train & d.embargo_ok.to_numpy()
    tr, te = np.flatnonzero(train), np.flatnonzero((d.period == 'test').to_numpy())
    tt = np.unique(d.trader.to_numpy()[tr])
    held = np.random.default_rng(5).choice(tt, int(0.2 * len(tt)), replace=False)
    val = np.isin(d.trader.to_numpy()[tr], held)
    a, b = tr[~val], tr[val]
    st = d.start_ms.to_numpy()
    ea, eb, s = a[st[a] < SEP], b[st[b] < SEP], tr[st[tr] >= SEP]
    return dict(train=a, validation=b, train_refit=tr, test=te, test_fit80=te, ts_same_days=eb, ts_september=s, ea=ea, eb=eb)


class Frame:
    def __init__(self, d, embargo=False):
        self.d, self.ix = d, splits(d, embargo)
        self.w = d.w.to_numpy(float)
        self.trader = d.trader.to_numpy()
        self.barrier = d.barrier.to_numpy(float) if 'barrier' in d else d.p_arith.to_numpy(float)
        self.hist = d.t_n_prev.to_numpy(float)
        self.cache = {}

    def mask(self, ix, sub):
        if sub == 'all':
            return np.ones(len(ix), bool)
        if sub == 'in_band':
            return (self.barrier[ix] >= BAND[0]) & (self.barrier[ix] <= BAND[1])
        return self.hist[ix] > 0 if sub == 'with_history' else self.hist[ix] == 0


def frames():
    """Frames built when first asked for. Key: 'hazard', 'embargo', 'stops', 'liq', 'liq_frozen', 'persistence'."""
    store = {}

    def get(key):
        if key not in store:
            if key == 'hazard':
                store[key] = Frame(hazard_rows())
            elif key == 'embargo':
                store[key] = Frame(get('hazard').d, embargo=True)
            elif key == 'stops':
                store[key] = Frame(hazard_rows(STOPS))
            elif key == 'liq':
                store[key] = Frame(hazard_rows(frozen=False))
            elif key == 'liq_frozen':
                r = hazard_rows(frozen=False)
                fz = pd.read_parquet(f'{LM}/work/frozen.parquet').y_frozen24.to_numpy()
                keep = np.isfinite(fz)
                assert r.t_dec.to_numpy()[keep].max() + 1439 * 60_000 < END
                r = r[keep].reset_index(drop=True)
                r['y_frozen24'] = fz[keep]
                store[key] = Frame(r)
            else:
                store[key] = Frame(persistence_frame())
        return store[key]
    return get


def frame_key(study, target):
    if study == 'stops':
        return 'stops'
    if study == 'hazard_embargo':
        return 'embargo'
    if study == 'persistence':
        return 'persistence'
    if study == 'liq_market':
        return 'liq_frozen' if target == 'y_frozen24' else 'liq'
    return 'hazard'


def wauc(y, p, w):
    if w[y == 1].sum() == 0 or w[y == 0].sum() == 0:
        return np.nan
    return roc_auc_score(y, p, sample_weight=w)


def tie_bounds(y, p, w):
    """Lowest and highest AUROC over every way of breaking the ties in p."""
    u, inv = np.unique(p, return_inverse=True)
    pos, neg = np.bincount(inv, w * y, len(u)), np.bincount(inv, w * (1 - y), len(u))
    if pos.sum() == 0 or neg.sum() == 0:
        return np.nan, np.nan
    below = np.cumsum(neg) - neg
    d = pos.sum() * neg.sum()
    return (pos * below).sum() / d, (pos * (below + neg)).sum() / d


def clip(p):
    return np.clip(p.astype(float), 1e-6, 1 - 1e-6)


def fl(x):
    return float(x) if x not in ('', 'nan') else np.nan


def scores():
    long_rows = list(csv.DictReader(open(f'{ROOT}/scores_long.csv')))
    get = frames()
    by_tag = {}
    for r in long_rows:
        by_tag.setdefault(r['tag'], []).append(r)
    missing = [t for t in REQUIRED if t not in by_tag]
    assert not missing, missing
    res, t0 = [], time.time()
    for n, (tag, rs) in enumerate(sorted(by_tag.items())):
        z = np.load(f'{OUT}/{tag}.npz')
        key0 = frame_key(rs[0]['study'], rs[0]['target'])
        fr = get(key0)
        preds = {k[5:]: z[k] for k in z.files if k.startswith('pred|')}
        for r in rs:
            ix = fr.ix[r['split']]
            p0 = preds[r['split']]
            assert len(p0) == len(ix), (tag, r['split'], len(p0), len(ix))
            assert fr.d.t_src.to_numpy()[ix].max() < END
            m = fr.mask(ix, r['subset'])
            y = fr.d[r['scored_on']].to_numpy(float)[ix][m]
            w = fr.w[ix][m]
            p = clip(p0[m])
            auc = wauc(y, p, w)
            lo, hi = tie_bounds(y, p, w)
            acc = float(np.average((p >= 0.5) == y, weights=w)) if m.any() else np.nan
            key = (r['split'], r['subset'], r['scored_on'])
            if key not in fr.cache:
                b = clip(fr.barrier[ix][m])
                fr.cache[key] = (wauc(y, b, w), float(np.average((b >= 0.5) == y, weights=w)) if m.any() else np.nan)
            bauc, bacc = fr.cache[key]
            pos = float(np.average(y, weights=w)) if m.any() else np.nan
            res.append(dict(tag=tag, study=r['study'], required=int(tag in REQUIRED), scored_on=r['scored_on'], split=r['split'], subset=r['subset'],
                            csv_rows=int(r['rows']), rows=int(m.sum()), csv_traders=int(r['traders']), traders=len(np.unique(fr.trader[ix][m])),
                            csv_weighted=fl(r['weighted_rows']), weighted=float(w.sum()), csv_prev=fl(r['prevalence']), prev=pos,
                            csv_auroc=fl(r['auroc']), auroc=auc, auroc_lo=lo, auroc_hi=hi, csv_accuracy=fl(r['accuracy']), accuracy=acc,
                            csv_barrier_auroc=fl(r['barrier_auroc']), barrier_auroc=bauc, csv_barrier_accuracy=fl(r['barrier_accuracy']), barrier_accuracy=bacc))
        if n % 20 == 0:
            print(n, tag, f'{time.time() - t0:.0f}s', flush=True)
    with open(f'{ROOT}/verify/scores_check.csv', 'w', newline='') as f:
        g = csv.DictWriter(f, list(res[0]))
        g.writeheader()
        g.writerows(res)
    summarise(res)


def diff(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = np.abs(a - b)
    d[np.isnan(a) & np.isnan(b)] = 0
    d[np.isnan(a) ^ np.isnan(b)] = np.inf
    return d


def summarise(res):
    D = pd.DataFrame(res)
    for name, a, b in (('auroc', 'csv_auroc', 'auroc'), ('accuracy', 'csv_accuracy', 'accuracy'), ('barrier_auroc', 'csv_barrier_auroc', 'barrier_auroc'),
                       ('barrier_accuracy', 'csv_barrier_accuracy', 'barrier_accuracy'), ('rows', 'csv_rows', 'rows'), ('traders', 'csv_traders', 'traders'),
                       ('weighted', 'csv_weighted', 'weighted'), ('prevalence', 'csv_prev', 'prev')):
        d = diff(D[a], D[b])
        print(f'{name}: {len(d)} compared, largest difference {d.max():.3e}, over {TOL}: {(d > TOL).sum()}')
    d = diff(D.csv_auroc, D.auroc)
    inside = ((D.csv_auroc >= D.auroc_lo - 1e-12) & (D.csv_auroc <= D.auroc_hi + 1e-12)) | D.csv_auroc.isna()
    print(f'csv auroc inside the tie bounds of the float32 predictions: {inside.sum()} of {len(D)}; largest bound width {(D.auroc_hi - D.auroc_lo).max():.3e}')
    D['d_auroc'] = d
    over = lambda x: (x > TOL).sum()
    print(D.groupby('study').d_auroc.agg(['size', 'max', over]).to_string())
    print(D.groupby('split').d_auroc.agg(['size', 'max', over]).to_string())
    print('largest auroc differences:')
    print(D.sort_values('d_auroc', ascending=False).head(8)[['tag', 'scored_on', 'split', 'subset', 'csv_auroc', 'auroc', 'auroc_lo', 'auroc_hi']].to_string())
    print('required configurations, main splits, subsets all and in_band:')
    Q = D[(D.required == 1) & D.split.isin(['train', 'validation', 'ts_september', 'test']) & D.subset.isin(['all', 'in_band'])]
    Q = Q.assign(d_acc=diff(Q.csv_accuracy, Q.accuracy), d_bar=diff(Q.csv_barrier_auroc, Q.barrier_auroc))
    print(Q.groupby('tag')[['d_auroc', 'd_acc', 'd_bar']].max().to_string())
    print('configurations covered', D.tag.nunique(), 'required', Q.tag.nunique())


def boot():
    fr = frames()('hazard')
    tag = 'hazard__y24__A+S+T__hgb'
    z = np.load(f'{OUT}/{tag}.npz')
    long_rows = [r for r in csv.DictReader(open(f'{ROOT}/scores_long.csv')) if r['tag'] == tag and r['split'] == 'test' and r['scored_on'] == 'y24']
    ix = fr.ix['test']
    y = fr.d.y24.to_numpy(float)[ix]
    p, b = clip(z['pred|test']), clip(fr.barrier[ix])
    w = fr.w[ix]
    _, tc = np.unique(fr.trader[ix], return_inverse=True)
    _, dc = np.unique(fr.d.start_ms.to_numpy()[ix] // DAY, return_inverse=True)
    for sub in ('all', 'in_band'):
        r = next(x for x in long_rows if x['subset'] == sub)
        m = fr.mask(ix, sub)
        for kind, code, seed in (('trader', tc, 0), ('day', dc, 1)):
            rng = np.random.default_rng(seed)
            n = code.max() + 1
            A, B = [], []
            for _ in range(200):
                c = np.bincount(rng.integers(0, n, n), minlength=n)
                wb = w[m] * c[code[m]]
                A.append(roc_auc_score(y[m], p[m], sample_weight=wb))
                B.append(roc_auc_score(y[m], b[m], sample_weight=wb))
            A, B = np.array(A), np.array(B)
            lo, hi = np.percentile(A - B, [2.5, 97.5])
            off = 1 if kind == 'trader' else 201
            sm, sb = z[f'y24|test|{sub}|model'][off:off + 200], z[f'y24|test|{sub}|barrier'][off:off + 200]
            print(f'{sub} {kind}: lead CI here {lo:+.6f} {hi:+.6f}; csv {float(r[f"d_auroc_vs_barrier_{kind}_lo"]):+.6f} {float(r[f"d_auroc_vs_barrier_{kind}_hi"]):+.6f}; '
                  f'largest draw difference model {np.abs(A - sm).max():.2e} barrier {np.abs(B - sb).max():.2e}', flush=True)


def report_sets(name, fr):
    ix, d = fr.ix, fr.d
    a, b, tr, te, s, ea, eb = ix['train'], ix['validation'], ix['train_refit'], ix['test'], ix['ts_september'], ix['ea'], ix['eb']
    tsrc, st = d.t_src.to_numpy(), d.start_ms.to_numpy()
    fit_ts = np.r_[ea, eb]
    day = lambda v: pd.to_datetime(v, unit='ms')
    print(f'{name}: rows {len(d)}; fit {len(a)} validation {len(b)} train {len(tr)} test {len(te)}; July-August fit {len(ea)} held-out {len(eb)}, September {len(s)}')
    print(f'  fit traders {len(set(fr.trader[a]))}, validation traders {len(set(fr.trader[b]))}, common {len(set(fr.trader[a]) & set(fr.trader[b]))}')
    print(f'  row overlap: fit&validation {len(np.intersect1d(a, b))}, ts fit&September {len(np.intersect1d(fit_ts, s))}, test&fit {len(np.intersect1d(te, a))}, test&validation {len(np.intersect1d(te, b))}, '
          f'test&train {len(np.intersect1d(te, tr))}, test&ts fit {len(np.intersect1d(te, fit_ts))}, test&September {len(np.intersect1d(te, s))}')
    print(f'  episode start: train {day(st[tr].min())} .. {day(st[tr].max())}; ts fit max {day(st[fit_ts].max())}; September min {day(st[s].min())}; test {day(st[te].min())} .. {day(st[te].max())}')
    print(f'  source time: ts fit rows at or after 09-01: {(tsrc[fit_ts] >= SEP).sum()} (fit {(tsrc[ea] >= SEP).sum()}, held-out {(tsrc[eb] >= SEP).sum()}); train rows at or after 10-01: {(tsrc[tr] >= OCT).sum()}; test rows before 10-01: {(tsrc[te] < OCT).sum()}')
    print(f'  traders in ts fit and September {len(set(fr.trader[fit_ts]) & set(fr.trader[s]))} of {len(set(fr.trader[s]))}; traders in train and test {len(set(fr.trader[tr]) & set(fr.trader[te]))} of {len(set(fr.trader[te]))}')
    print(f'  max source time {day(tsrc.max())}')


def integrity():
    get = frames()
    fr = get('hazard')
    import core
    st = core.Study(fr.d)
    for k, v in st.split_idx.items():
        assert np.array_equal(v, fr.ix[k]), k
    assert np.array_equal(st.ea_idx, fr.ix['ea']) and np.array_equal(st.eb_idx, fr.ix['eb'])
    print('hazard splits rebuilt here equal core.Study')
    d = fr.d
    print('account to trader one to one:', d.groupby('account').trader.nunique().max() == 1 and d.groupby('trader').account.nunique().max() == 1)
    report_sets('hazard', fr)
    ix = fr.ix
    fit_ts = np.r_[ix['ea'], ix['eb']]
    tl = d.t_liq.to_numpy(float) if 't_liq' in d else None
    y24 = d.y24.to_numpy()
    if tl is not None:
        print('  ts fit rows whose recorded liquidation is at or after 09-01:', int((tl[fit_ts] >= SEP).sum()), 'with y24 = 1 among them:', int(((tl[fit_ts] >= SEP) & (y24[fit_ts] == 1)).sum()))
        print('  train rows whose recorded liquidation is at or after 10-01:', int((tl[ix['train_refit']] >= OCT).sum()), 'with y24 = 1:', int(((tl[ix['train_refit']] >= OCT) & (y24[ix['train_refit']] == 1)).sum()))
    w = d.w.to_numpy()
    tsrc = d.t_src.to_numpy()
    print('  ts fit weight with September source time', float(w[fit_ts][tsrc[fit_ts] >= SEP].sum()), 'of', float(w[fit_ts].sum()))
    print('  train weight with fourth-quarter source time', float(w[ix['train_refit']][tsrc[ix['train_refit']] >= OCT].sum()), 'of', float(w[ix['train_refit']].sum()))
    print('  test rows with a 24 h window past year end:', int((tsrc[ix['test']] + DAY >= END).sum()))
    for c in ('t_src', 't_dec', 'start_ms', 'end_ms', 't_final', 't_liq', 't_leg_open', 'sim_venue_hl', 'sim_venue_open'):
        if c in d:
            v = d[c].to_numpy(float)
            print(f'  {c}: max {pd.to_datetime(np.nanmax(v), unit="ms")}, at or after 2025-01-01: {int((v >= END).sum())}')
    em = get('embargo').ix['train_refit']
    print('  embargo train rows', len(em), 'source time at or after 10-01', int((tsrc[em] >= OCT).sum()), 'end after 10-01', int((d.end_ms.to_numpy()[em] > OCT).sum()))
    report_sets('embargo', get('embargo'))
    report_sets('stops', get('stops'))
    report_sets('liq_market y_frozen24', get('liq_frozen'))
    report_sets('persistence', get('persistence'))
    k = ['decision_id', 'leg_id', 'period', 'trader']
    print('stops rows same keys and order as hazard rows:', bool((get('stops').d[k].to_numpy() == d[k].to_numpy()).all()))

    for name in ('market_raw', 'market_raw_shift7', 'market_raw_dayopen'):
        c = pd.read_parquet(f'{LM}/work/{name}.parquet', columns=['candle_end_ms']).candle_end_ms.to_numpy(float)
        assert len(c) == len(tsrc)
        v = c[c > 0]
        print(f'{name}: max candle end {pd.to_datetime(v.max(), unit="ms")}, at or after 2025-01-01: {int((v >= END).sum())}, candle end after t_src: {int((c > tsrc).sum())}, missing or negative: {int((c <= 0).sum()) + int(np.isnan(c).sum())}')
    mf = pd.read_parquet(f'{EXP}/midterm_followups/market128/work/market_features.parquet', columns=['t_src', 't_feat'])
    print('market128 t_feat: max', pd.to_datetime(mf.t_feat.max(), unit='ms'), 'after t_src:', int((mf.t_feat > mf.t_src).sum()), 'keys equal hazard t_src:', bool((mf.t_src.to_numpy() == tsrc).all()))
    print('market128 read_window', json.load(open(f'{EXP}/midterm_followups/market128/work/feature_meta.json')).get('read_window'))

    dist, sig, par = d.dist.to_numpy(float), d.sigma_day.to_numpy(float), d.p_arith.to_numpy(float)
    q = np.where(dist <= 0, 1.0, np.maximum(2 * norm.cdf(-dist / sig), 1e-6))
    print('p_arith against 2 Phi(-dist/sigma) with floor 1e-6: largest difference', float(np.nanmax(np.abs(q - par))), 'nan', int(np.isnan(par).sum()))
    y, wt = d.y24.to_numpy(float), d.w.to_numpy(float)
    for nm in ('validation', 'test'):
        i = ix[nm]
        print(f'barrier {nm}: at the floor {float(np.mean(par[i] <= 1e-6)):.4f} of rows, AUROC with floor {roc_auc_score(y[i], par[i], sample_weight=wt[i]):.6f}, '
              f'unfloored rank -dist/sigma {roc_auc_score(y[i], np.where(dist[i] <= 0, 1e9, -dist[i] / sig[i]), sample_weight=wt[i]):.6f}')

    wk = (d.start_ms.to_numpy() - OCT) // (7 * DAY)
    te = ix['test']
    print('test rows by week of episode start, no labels:', np.bincount(wk[te]).tolist())
    print('test episodes by week of start:', d.iloc[te].assign(wk=wk[te]).groupby('wk').apply(lambda g: g[['account', 'episode']].drop_duplicates().shape[0]).tolist())
    print('train rows by week of episode start:', np.bincount((d.start_ms.to_numpy()[ix['train_refit']] - JUL) // (7 * DAY)).tolist())

    names = ['hazard', 'hazard_embargo', 'capacity', 'collateral', 'stops', 'market128', 'liq_market', 'regime', 'crowding', 'isolation', 'path', 'path_base', 'persistence']
    done = {os.path.basename(p)[:-5] for p in glob.glob(f'{OUT}/*.json') if not p.endswith('__smoke.json')}
    want, unscored = set(), {}
    for n in names:
        cf = importlib.import_module(f'adapters.{n}').configs()
        want |= {f'{n}__{c["tag"]}' for c in cf}
        unscored[n] = [f'{n}__{c["tag"]}' for c in cf if not c.get('score_test', True)]
        print(n, len(cf), 'score_test False', len(unscored[n]))
    print('configs', len(want), 'done', len(done), 'missing', sorted(want - done)[:5], 'extra', sorted(done - want)[:5])
    held = [t for v in unscored.values() for t in v if {'pred|test', 'pred|test_fit80'} & set(np.load(f'{OUT}/{t}.npz').files)]
    print('score_test False configurations holding test predictions:', len(held))
    wrote = [t for v in unscored.values() for t in v if any(r['split'] in ('test', 'test_fit80') for r in json.load(open(f'{OUT}/{t}.json'))['scores'])]
    print('score_test False configurations holding test scores:', len(wrote))


def poison():
    import core
    sys.path.insert(0, core.HZ)
    from hazard_model import CATEGORICAL, SETS, transform
    rows = core.load_rows()
    F = transform(rows)
    st = core.Study(rows)
    cols = SETS['A+S+T']
    y = rows.y24.to_numpy(float)
    z = np.load(f'{OUT}/hazard__y24__A+S+T__hgb.npz')
    print('stored info', json.load(open(f'{OUT}/hazard__y24__A+S+T__hgb.json'))['info'], flush=True)
    NAMES = ['train', 'validation', 'train_refit', 'ts_same_days', 'ts_september', 'test', 'test_fit80']

    def show(label, preds, must, may):
        for k in must:
            print(f'  {label} {k}: equal to stored float32 bit for bit {np.array_equal(preds[k].astype("float32"), z["pred|" + k])}, largest difference {np.abs(preds[k] - z["pred|" + k].astype(float)).max():.2e}', flush=True)
        for k in may:
            print(f'  {label} {k}: expected to move, largest difference {np.abs(preds[k] - z["pred|" + k].astype(float)).max():.2e}', flush=True)

    y1 = y.copy()
    y1[st.te_idx] = 1 - y1[st.te_idx]
    t0 = time.time()
    p1, i1 = core.fit_hgb(st, F, cols, y1, CATEGORICAL)
    print(f'test labels flipped: iterations {i1["iterations"]} ts {i1.get("ts_iterations")} in {time.time() - t0:.0f}s', flush=True)
    show('test labels flipped', p1, NAMES, [])
    long_rows = [r for r in csv.DictReader(open(f'{ROOT}/scores_long.csv')) if r['tag'] == 'hazard__y24__A+S+T__hgb' and r['scored_on'] == 'y24']
    w = st.w
    for r in long_rows:
        if r['subset'] not in ('all', 'in_band'):
            continue
        ix = st.split_idx[r['split']]
        m = st.subsets[r['subset']](ix)
        p = np.clip(p1[r['split']][m], 1e-6, 1 - 1e-6)
        q = np.clip(p1[r['split']][m].astype('float32').astype(float), 1e-6, 1 - 1e-6)
        a = roc_auc_score(y[ix][m], p, sample_weight=w[ix][m])
        a32 = roc_auc_score(y[ix][m], q, sample_weight=w[ix][m])
        acc = float(np.average((p >= 0.5) == y[ix][m], weights=w[ix][m]))
        print(f'  {r["split"]} {r["subset"]}: float64 auroc {a:.12f} csv {float(r["auroc"]):.12f} diff {abs(a - float(r["auroc"])):.2e}; float32 diff {abs(a32 - float(r["auroc"])):.2e}; accuracy diff {abs(acc - float(r["accuracy"])):.2e}', flush=True)

    F2 = F.copy()
    rng = np.random.default_rng(99)
    F2.iloc[st.te_idx, [F2.columns.get_loc(c) for c in cols]] = F[cols].to_numpy()[rng.choice(st.tr_idx, len(st.te_idx))]
    p2, _ = core.fit_hgb(st, F2, cols, y1, CATEGORICAL)
    show('test labels and features replaced', p2, NAMES[:5], NAMES[5:])

    y3 = y.copy()
    y3[st.s_idx] = 1 - y3[st.s_idx]
    p3, i3 = core.fit_hgb(st, F, cols, y3, CATEGORICAL)
    print('September labels flipped: iterations', i3['iterations'], 'ts', i3.get('ts_iterations'), flush=True)
    show('September labels flipped', p3, ['ts_same_days', 'ts_september'], ['train', 'validation', 'train_refit', 'test', 'test_fit80'])


def float64():
    """Refit one configuration with its adapter, write nothing, and score the float64 predictions with sklearn against scores_long.csv."""
    study, suffix = sys.argv[2], sys.argv[3]
    tag = f'{study}__{suffix}'
    ad = importlib.import_module(f'adapters.{study}')
    c = next(x for x in ad.configs() if x['tag'] == suffix)
    t0 = time.time()
    env = ad.load(False, c)
    preds, info, targets = ad.fit(env, c, False)
    st = env['st']
    z = np.load(f'{OUT}/{tag}.npz')
    stored = json.load(open(f'{OUT}/{tag}.json'))['info']
    print(f'{tag} threads OMP {os.environ.get("OMP_NUM_THREADS")} OPENBLAS {os.environ.get("OPENBLAS_NUM_THREADS")}, {time.time() - t0:.0f}s')
    print('  info here  ', {k: v for k, v in info.items() if k in ('iterations', 'C', 'ts_iterations', 'ts_C', 'val_logloss')})
    print('  info stored', {k: v for k, v in stored.items() if k in ('iterations', 'C', 'ts_iterations', 'ts_C', 'val_logloss')})
    for k in preds:
        print(f'  {k}: float32 equal to stored {np.array_equal(preds[k].astype("float32"), z["pred|" + k])}, largest difference {np.abs(preds[k] - z["pred|" + k].astype(float)).max():.2e}')
    rows = [r for r in csv.DictReader(open(f'{ROOT}/scores_long.csv')) if r['tag'] == tag]
    d64, d32, dacc = [], [], []
    for r in rows:
        ix = st.split_idx[r['split']]
        m = st.subsets[r['subset']](ix)
        y, w = targets[r['scored_on']][ix][m], st.w[ix][m]
        a64 = wauc(y, clip(preds[r['split']][m]), w)
        a32 = wauc(y, clip(preds[r['split']][m].astype('float32')), w)
        acc = float(np.average((clip(preds[r['split']][m]) >= 0.5) == y, weights=w)) if m.any() else np.nan
        d64.append(diff([a64], [fl(r['auroc'])])[0])
        d32.append(diff([a32], [fl(r['auroc'])])[0])
        dacc.append(diff([acc], [fl(r['accuracy'])])[0])
        if r['split'] == 'test' and r['subset'] == 'all':
            print(f'  test all on {r["scored_on"]}: here {a64:.16f} csv {r["auroc"]}')
    print(f'  {len(rows)} rows: largest auroc difference from float64 {max(d64):.2e} (over 1e-9: {sum(x > TOL for x in d64)}), through float32 {max(d32):.2e} (over 1e-9: {sum(x > TOL for x in d32)}), accuracy {max(dacc):.2e}', flush=True)


def trunc():
    """How many rows the year-end cut would remove from a quarter, from episode lengths on training rows only. No test label is read."""
    d = pd.read_parquet(f'{HZ}/work/rows.parquet', columns=['period', 'start_ms', 'end_ms', 'w', 'account', 'episode'])
    assert d.end_ms.max() < END
    tr, te = d[d.period == 'train'], d[d.period == 'test']
    dur = (tr.end_ms - tr.start_ms).to_numpy(float)
    hor = np.array([END - (OCT + k * DAY) for k in range(92)], float)
    print('train rows: share of rows in episodes longer than 1, 7, 14, 30, 60, 90 days:', [round(float(np.mean(dur > k * DAY)), 4) for k in (1, 7, 14, 30, 60, 90)])
    share = np.array([np.mean(dur > h) for h in hor])
    print('share of rows lost to the cut for an episode starting on a given fourth-quarter day, from training lengths: mean', round(float(share.mean()), 4), 'day 0', round(float(share[0]), 4), 'day 45', round(float(share[45]), 4), 'day 76', round(float(share[76]), 4), 'day 91', round(float(share[91]), 4))
    print('longest train episode in days', float(dur.max() / DAY), 'longest test episode in days', float((te.end_ms - te.start_ms).max() / DAY))
    print('test rows by month of episode start:', pd.to_datetime(te.start_ms, unit='ms').dt.month.value_counts().sort_index().to_dict(), 'train:', pd.to_datetime(tr.start_ms, unit='ms').dt.month.value_counts().sort_index().to_dict())


def poison_lr():
    """The logistic gate twice on the cluster, as it stands and with test labels and features replaced. Compared with itself, because out/ holds the Mac's fit."""
    import core
    sys.path.insert(0, core.HZ)
    from hazard_model import SETS, fit_prep, lr_design, transform
    rows = core.load_rows()
    F = transform(rows)
    st = core.Study(rows)
    cols = SETS['A+S+T']
    y = rows.y24.to_numpy(float)
    p0, i0 = core.fit_lr(st, F, cols, y, fit_prep, lr_design)
    y1 = y.copy()
    y1[st.te_idx] = 1 - y1[st.te_idx]
    F1 = F.copy()
    F1.iloc[st.te_idx, [F1.columns.get_loc(c) for c in cols]] = F[cols].to_numpy()[np.random.default_rng(99).choice(st.tr_idx, len(st.te_idx))]
    p1, i1 = core.fit_lr(st, F1, cols, y1, fit_prep, lr_design)
    print('C', i0['C'], i1['C'], 'ts C', i0['ts_C'], i1['ts_C'])
    for k in ('train', 'validation', 'train_refit', 'ts_same_days', 'ts_september'):
        print(f'  {k}: bit for bit {np.array_equal(p0[k], p1[k])}, largest difference {np.abs(p0[k] - p1[k]).max():.2e}', flush=True)
    for k in ('test', 'test_fit80'):
        print(f'  {k}: expected to move, largest difference {np.abs(p0[k] - p1[k]).max():.2e}', flush=True)


def cut():
    """The year-end cut acted out on the training quarter: drop episodes ending after 10-01 and rescore the tree gate's stored predictions."""
    fr = frames()('hazard')
    d = fr.d
    z = np.load(f'{OUT}/hazard__y24__A+S+T__hgb.npz')
    y, end = d.y24.to_numpy(float), d.end_ms.to_numpy()
    for split in ('validation', 'ts_september'):
        ix = fr.ix[split]
        p = clip(z[f'pred|{split}'])
        for sub in ('all', 'in_band'):
            m0 = fr.mask(ix, sub)
            for name, m in (('every row', m0), ('episodes ending by 10-01', m0 & (end[ix] <= OCT))):
                yy, w, b = y[ix][m], fr.w[ix][m], clip(fr.barrier[ix][m])
                a, bb = roc_auc_score(yy, p[m], sample_weight=w), roc_auc_score(yy, b, sample_weight=w)
                print(f'{split} {sub} {name}: rows {m.sum()}, prevalence {np.average(yy, weights=w):.4f}, tree {a:.4f}, barrier {bb:.4f}, lead {a - bb:+.4f}')


if __name__ == '__main__':
    {'scan': scan, 'integrity': integrity, 'scores': scores, 'boot': boot, 'poison': poison, 'float64': float64, 'trunc': trunc, 'cut': cut, 'poison_lr': poison_lr}[sys.argv[1]]()
