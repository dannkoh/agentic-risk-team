"""L6, and a null for L5. Trees on y24 A+S+T: 50% of traders on all days against 56 consecutive days, with fit-sample spread that the
lc.py intervals leave out: more trader permutations, whole-trader bootstrap of the fit rows of each arm, 56 random days, alternate days,
rolling 56-day windows, an embargo on last56, and the iterations chosen on all validation rows rather than on the window's.
Logistic section: 14 and 28 random days as the null distribution for last14 and first28."""
import json

import numpy as np

from vcommon import OUTV, Q_END, DAY, SETS, core, fmt, hgb_params, lc, lc_json, load, logit_fit, logit_pred, Log, Path

log = Log('hgb')
rows, F, st = load()
y = rows.y24.to_numpy(float)
w, trader = st.w, st.trader
st_day = st.start // DAY
q_end_day, q_start_day = Q_END // DAY, st_day[st.tr_idx].min()
cols = SETS['A+S+T']
X = F[cols].to_numpy(float)
params = hgb_params(cols)
te = st.split_idx['test_fit80']
yte = y[te]
J = lc_json('y24__A+S+T__hgb')['records']
fit_traders = np.unique(trader[st.a_idx])
SUBS = ('all', 'in_band', 'never_seen')
REC, ARR = [], {}
EMB = rows.embargo_ok.to_numpy()


def arm(name, group, fit_ix, val_w):
    P = Path(X, y, w, fit_ix, 600, params)
    it_w, it_c = P.choose(val_w), P.choose(st.b_idx)
    pr = P.predict_at(te, sorted({it_w, it_c}))
    r = dict(name=name, group=group, fit_rows=int(len(fit_ix)), fit_traders=int(len(np.unique(trader[fit_ix]))), val_rows=int(len(val_w)), it_w=it_w, it_c=it_c)
    for sub in SUBS:
        a = st.score(pr[it_w], yte, 'test_fit80', sub)[:, 0]
        ARR[f'{name}|w|{sub}'] = a
        r[f'{sub}_w'] = float(a[0])
        b = a if it_c == it_w else st.score(pr[it_c], yte, 'test_fit80', sub)[:, 0]
        ARR[f'{name}|c|{sub}'] = b
        r[f'{sub}_c'] = float(b[0])
    REC.append(r)
    log(group, name, 'rows', r['fit_rows'], 'traders', r['fit_traders'], 'val', r['val_rows'], 'it_w', it_w, 'it_c', it_c, 'all', round(r['all_w'], 4), 'band', round(r['in_band_w'], 4), 'all@common', round(r['all_c'], 4), 'band@common', round(r['in_band_c'], 4), 'never_seen', round(r['never_seen_w'], 4))
    return r


def days_mask(days):
    return np.isin(st_day, days)


def win(lo, hi):
    return days_mask(np.arange(lo, hi))


def fit_val(m):
    return st.a_idx[m[st.a_idx]], st.b_idx[m[st.b_idx]]


def by_trader(ix):
    order = ix[np.argsort(trader[ix], kind='stable')]
    u, start = np.unique(trader[order], return_index=True)
    return u, np.split(order, start[1:])


def boot_rows(ix, seed):
    u, parts = by_trader(ix)
    pick = np.random.default_rng(seed).integers(0, len(u), len(u))
    return np.concatenate([parts[i] for i in pick])


ALLDAYS = np.arange(q_start_day, q_end_day)
log('=== reproduce and vary selection')
for nm, (lo, hi) in dict(last56=(q_end_day - 56, q_end_day), first56=(q_start_day, q_start_day + 56)).items():
    r = arm(nm, 'window', *fit_val(win(lo, hi)))
    j = next(x for x in J if x['curve'] == 'days' and x['x'] == nm)
    print('reproduce', nm, 'json', j['hyper'], round(j['test_fit80_all_auroc'], 6), 'mine', r['it_w'], round(r['all_w'], 6), flush=True)
    assert r['it_w'] == j['hyper'] and abs(r['all_w'] - j['test_fit80_all_auroc']) < 1e-9
m = win(q_end_day - 56, q_end_day) & EMB
arm('last56_embargo', 'window', *fit_val(m))
for s in (9, 18, 27):
    arm(f'roll56_{s}', 'rolling', *fit_val(win(q_start_day + s, q_start_day + s + 56)))

log('=== 50% of traders: lc permutations and five more')
for r_ in range(10):
    seed = 1000 + r_ if r_ < 5 else 2000 + r_
    perm = np.random.default_rng(seed).permutation(fit_traders)
    keep = perm[:int(np.ceil(0.5 * len(fit_traders)))]
    fx = lc.subset(st.a_idx, trader, keep)
    r = arm(f'half_{r_}', 'half', fx, st.b_idx)
    if r_ < 5:
        j = next(x for x in J if x['curve'] == 'traders' and x['x'] == 0.5 and x['repeat'] == r_)
        assert r['it_w'] == j['hyper'] and abs(r['all_w'] - j['test_fit80_all_auroc']) < 1e-9
print('reproduced lc 50% permutations', flush=True)

log('=== all fit traders on 56 random days')
for k in range(8):
    d = np.random.default_rng(3000 + k).choice(ALLDAYS, 56, replace=False)
    arm(f'rand56_{k}', 'rand56', *fit_val(days_mask(d)))
log('=== all fit traders on alternate days')
for k in range(2):
    arm(f'alt_{k}', 'alternate', *fit_val(days_mask(ALLDAYS[k::2])))

log('=== whole-trader bootstrap of the fit rows of each arm, iterations chosen as in lc')
for k in range(6):
    perm = np.random.default_rng(1000 + k % 5).permutation(fit_traders)
    keep = perm[:int(np.ceil(0.5 * len(fit_traders)))]
    arm(f'boot_half_{k}', 'boot_half', boot_rows(lc.subset(st.a_idx, trader, keep), 5000 + k), st.b_idx)
    fx, vx = fit_val(win(q_end_day - 56, q_end_day))
    arm(f'boot_last56_{k}', 'boot_last56', boot_rows(fx, 5100 + k), vx)
    fx, vx = fit_val(win(q_start_day, q_start_day + 56))
    arm(f'boot_first56_{k}', 'boot_first56', boot_rows(fx, 5200 + k), vx)


def G(group, key='all_w'):
    return np.array([r[key] for r in REC if r['group'] == group])


def M(names, kind='w', sub='all'):
    return np.mean([ARR[f'{n}|{kind}|{sub}'] for n in names], axis=0)


print('\n--- summary', flush=True)
hn = [r['name'] for r in REC if r['group'] == 'half']
for sub in ('all', 'in_band', 'never_seen'):
    key = f'{sub}_w'
    print(sub, 'half (10 perms) mean', round(G('half', key).mean(), 4), 'sd', round(G('half', key).std(ddof=1), 4), 'range', round(G('half', key).min(), 4), round(G('half', key).max(), 4),
          '| rand56 (8) mean', round(G('rand56', key).mean(), 4), 'sd', round(G('rand56', key).std(ddof=1), 4), 'range', round(G('rand56', key).min(), 4), round(G('rand56', key).max(), 4),
          '| rolling', np.round(G('rolling', key), 4), '| alt', np.round(G('alternate', key), 4), flush=True)
    for g in ('boot_half', 'boot_last56', 'boot_first56'):
        print('  ', g, 'mean', round(G(g, key).mean(), 4), 'sd', round(G(g, key).std(ddof=1), 4), np.round(G(g, key), 4), flush=True)
    for nm in ('last56', 'first56', 'last56_embargo'):
        v = M(hn, 'w', sub) - ARR[f'{nm}|w|{sub}']
        print(f'  half(10) mean - {nm}: {fmt(v)}', flush=True)
        v = M(hn, 'c', sub) - ARR[f'{nm}|c|{sub}']
        print(f'  half(10) mean - {nm}, iterations chosen on all validation rows: {fmt(v)}', flush=True)
        rn = [r['name'] for r in REC if r['group'] == 'rand56']
        v = M(rn, 'w', sub) - ARR[f'{nm}|w|{sub}']
        print(f'  rand56 mean - {nm}: {fmt(v)}', flush=True)
    a, b, c = G('boot_half', key), G('boot_last56', key), G('boot_first56', key)
    sdiff = lambda p, q: (p.mean() - q.mean()) / np.hypot(p.std(ddof=1) / len(p) ** .5, q.std(ddof=1) / len(q) ** .5)
    print(f'  bootstrap arms: half-last56 {a.mean() - b.mean():+.4f} (t {sdiff(a, b):.2f}), half-first56 {a.mean() - c.mean():+.4f} (t {sdiff(a, c):.2f}), first56-last56 {c.mean() - b.mean():+.4f} (t {sdiff(c, b):.2f})', flush=True)
    sdh = G('half', key).std(ddof=1)
    for nm in ('last56', 'first56'):
        wr = next(r for r in REC if r['name'] == nm)
        dd = G('half', key).mean() - wr[key]
        sdw = {'last56': G('boot_last56', key), 'first56': G('boot_first56', key)}[nm].std(ddof=1)
        print(f'  half(10) mean - {nm} = {dd:+.4f}; in units of fit spread: {dd / np.hypot(sdh / 10 ** .5, sdw):.2f} with sd half {sdh:.4f}, sd window from bootstrap {sdw:.4f}; perms at or below {nm}: {(G("half", key) <= wr[key]).sum()} of 10', flush=True)

log('=== logistic: random days as the null for last14 and first28 (C chosen on the same days validation rows; also at 0.1)')
LOG = {}
for nd, K in ((14, 24), (28, 16)):
    sc = []
    for k in range(K):
        d = np.random.default_rng(6000 + nd * 100 + k).choice(ALLDAYS, nd, replace=False)
        fx, vx = fit_val(days_mask(d))
        best = None
        for C in core.CGRID:
            mdl, prep = logit_fit(F, cols, y, w, fx, C)
            ll = core.wlogloss(y[vx], logit_pred(F, cols, mdl, prep, vx), w[vx])
            if best is None or ll < best[0]:
                best = (ll, C, mdl, prep)
            if C == 0.1:
                p01 = logit_pred(F, cols, mdl, prep, te)
        pt = logit_pred(F, cols, best[2], best[3], te)
        a, b = st.score(pt, yte, 'test_fit80', 'all')[:, 0], st.score(pt, yte, 'test_fit80', 'in_band')[:, 0]
        a01 = st.score(p01, yte, 'test_fit80', 'all', boot=False)[0, 0]
        b01 = st.score(p01, yte, 'test_fit80', 'in_band', boot=False)[0, 0]
        sc.append(dict(rows=int(len(fx)), traders=int(len(np.unique(trader[fx]))), C=best[1], all=float(a[0]), band=float(b[0]), all01=float(a01), band01=float(b01), last_day_offset=int(d.max() - q_start_day)))
        ARR[f'logit_rand{nd}_{k}|all'] = a
        ARR[f'logit_rand{nd}_{k}|in_band'] = b
        log('logit rand', nd, k, sc[-1])
    LOG[nd] = sc
    al, bn = np.array([s['all'] for s in sc]), np.array([s['band'] for s in sc])
    print(f'random {nd} days: rows mean {np.mean([s["rows"] for s in sc]):.0f}; all mean {al.mean():.4f} sd {al.std(ddof=1):.4f} range {al.min():.4f}..{al.max():.4f}; band mean {bn.mean():.4f} sd {bn.std(ddof=1):.4f} range {bn.min():.4f}..{bn.max():.4f}; C {sorted(set(s["C"] for s in sc))}', flush=True)
J2 = lc_json('y24__A+S+T__logistic')['records']
Zl = np.load(f'{lc.OUT}/y24__A+S+T__logistic.npz')
for nm, nd in (('last14', 14), ('first28', 28), ('last28', 28)):
    pa = Zl[f'days|{nm}|0|test_fit80|all']
    pb = Zl[f'days|{nm}|0|test_fit80|in_band']
    mean_a = np.mean([ARR[f'logit_rand{nd}_{k}|all'] for k in range(len(LOG[nd]))], axis=0)
    mean_b = np.mean([ARR[f'logit_rand{nd}_{k}|in_band'] for k in range(len(LOG[nd]))], axis=0)
    al = np.array([s['all'] for s in LOG[nd]])
    print(f'{nm} ({pa[0]:.4f}) minus mean random {nd} days all: {fmt(pa - mean_a)}; share of draws at or above {nm}: {(al >= pa[0]).mean():.2f}', flush=True)
    print(f'{nm} ({pb[0]:.4f}) minus mean random {nd} days band: {fmt(pb - mean_b)}', flush=True)

json.dump(dict(arms=REC, logit_rand={str(k): v for k, v in LOG.items()}), open(f'{OUTV}/windows_hgb.json', 'w'))
np.savez_compressed(f'{OUTV}/windows_hgb.npz', **ARR)
log('done')
