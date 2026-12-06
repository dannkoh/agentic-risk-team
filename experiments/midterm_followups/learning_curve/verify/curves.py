"""L1 to L4. Trader curves on y24 and y_half with a higher iteration cap, log loss beside AUROC, in-band on validation traders, test
traders never seen in training, other 80/20 pools (is x=1.0 typical, is the step to all training traders general), and fixed relative
leaf size. Every fit reports the iterations chosen under cap 600 (lc.py) and under the higher cap from one staged path."""
import json
import sys

import numpy as np

from vcommon import OUTV, DAY, SETS, core, fmt, hgb_params, lc, lc_json, load, logit_fit, logit_pred, Log, Path

log = Log('curves')
rows, F, st = load()
w, trader = st.w, st.trader
cols = SETS['A+S+T']
X = F[cols].to_numpy(float)
params = hgb_params(cols)
te = st.split_idx['test_fit80']
bx = st.b_idx
fit_traders = np.unique(trader[st.a_idx])
tr_traders = np.unique(trader[st.tr_idx])
SUBS = ('all', 'in_band', 'never_seen', 'never_seen_band')
SHARES = (0.25, 0.5, 0.75)
REC, ARR = [], {}
which = sys.argv[1:] or ['A', 'B', 'C', 'D']


def score(tag, p, y_te, boot=True):
    out = {}
    for sub in SUBS:
        a = st.score(p, y_te, 'test_fit80', sub, boot=boot)
        out[f'{sub}_auc'], out[f'{sub}_ll'], out[f'{sub}_br'] = float(a[0, 0]), float(a[0, 1]), float(a[0, 2])
        if boot:
            ARR[f'{tag}|{sub}|auc'] = a[:, 0]
            if sub in ('all', 'in_band'):
                ARR[f'{tag}|{sub}|ll'] = a[:, 1]
    return out


def val_scores(p, y):
    a = st.score(p, y[bx], 'validation', 'all', boot=False)
    b = st.score(p, y[bx], 'validation', 'in_band', boot=False)
    return dict(val_auc=float(a[0, 0]), val_ll=float(a[0, 1]), val_band_auc=float(b[0, 0]), val_band_ll=float(b[0, 1]))


def hgb_point(target, y, tag, fit_ix, val_ix, cap, base600=None, baseN=None, prm=None, grid=True, keep_val=True):
    """One staged fit. If base600/baseN given, read at those iterations (x=1.25); else choose on val_ix under 600 and under cap."""
    P = Path(X, y, w, fit_ix, cap, prm or params)
    rec = dict(tag=tag, target=target, fit_rows=int(len(fit_ix)), fit_traders=int(len(np.unique(trader[fit_ix]))), cap=cap)
    if base600 is None:
        L = P.losses(val_ix)
        it600 = max(int(np.argmin(L[:600])) + 1, 10)
        itN = max(int(np.argmin(L)) + 1, 10)
        rec.update(val_ll_600=float(L[:600].min()), val_ll_N=float(L.min()), val_ll_at={str(k): float(L[k - 1]) for k in range(100, cap + 1, 100)})
    else:
        it600, itN = base600, baseN
    rec.update(it600=it600, itN=itN)
    g = list(range(100, cap + 1, 100)) if grid else []
    pr = P.predict_at(te, sorted(set(g + [it600, itN])))
    yte = y[te]
    rec['at600'] = score(f'{tag}|it600', pr[it600], yte)
    rec['atN'] = rec['at600'] if itN == it600 else score(f'{tag}|itN', pr[itN], yte)
    if grid:
        rec['grid'] = {str(k): dict(auc=float(st.score(pr[k], yte, 'test_fit80', 'all', boot=False)[0, 0]), band=float(st.score(pr[k], yte, 'test_fit80', 'in_band', boot=False)[0, 0]), ll=float(st.score(pr[k], yte, 'test_fit80', 'all', boot=False)[0, 1])) for k in g}
    if keep_val and base600 is None and np.array_equal(val_ix, bx):
        pv = P.predict_at(bx, [it600])[it600]
        rec.update(val_scores(pv, y))
    REC.append(rec)
    log(tag, 'rows', rec['fit_rows'], 'it600', it600, 'itN', itN, 'all@600', round(rec['at600']['all_auc'], 4), 'all@N', round(rec['atN']['all_auc'], 4), 'band@600', round(rec['at600']['in_band_auc'], 4), 'band@N', round(rec['atN']['in_band_auc'], 4), 'ns@600', round(rec['at600']['never_seen_auc'], 4), 'll@600', round(rec['at600']['all_ll'], 4), 'val', round(rec.get('val_auc', float('nan')), 4), 'valband', round(rec.get('val_band_auc', float('nan')), 4))
    return rec


def logit_point(target, y, tag, fit_ix, val_ix, C=None):
    prep = core_prep = None
    if C is None:
        best = None
        for c in core.CGRID:
            m, prep = logit_fit(F, cols, y, w, fit_ix, c, prep)
            ll = core.wlogloss(y[val_ix], logit_pred(F, cols, m, prep, val_ix), w[val_ix])
            if best is None or ll < best[0]:
                best = (ll, c, m)
        C, m = best[1], best[2]
    else:
        m, prep = logit_fit(F, cols, y, w, fit_ix, C)
    rec = dict(tag=tag, target=target, C=C, fit_rows=int(len(fit_ix)), fit_traders=int(len(np.unique(trader[fit_ix]))))
    rec['at600'] = rec['atN'] = score(f'{tag}|it600', logit_pred(F, cols, m, prep, te), y[te])
    if np.array_equal(val_ix, bx):
        rec.update(val_scores(logit_pred(F, cols, m, prep, bx), y))
    REC.append(rec)
    log(tag, 'rows', rec['fit_rows'], 'C', C, 'all', round(rec['at600']['all_auc'], 4), 'band', round(rec['at600']['in_band_auc'], 4), 'ns', round(rec['at600']['never_seen_auc'], 4), 'll', round(rec['at600']['all_ll'], 4), 'val', round(rec.get('val_auc', float('nan')), 4), 'valband', round(rec.get('val_band_auc', float('nan')), 4))
    return rec


def dump():
    json.dump(REC, open(f'{OUTV}/curves_{"".join(which)}.json', 'w'))
    np.savez_compressed(f'{OUTV}/curves_{"".join(which)}.npz', **ARR)


if 'D' in which:
    log('=== D composition of the fit pool and of other 80/20 pools')
    for k in [None] + list(range(5)):
        if k is None:
            a_tr, b_tr = fit_traders, np.unique(trader[bx])
        else:
            rng = np.random.default_rng(7000 + k)
            b_tr = rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False)
            a_tr = np.setdiff1d(tr_traders, b_tr)
        ax, bb = lc.subset(st.tr_idx, trader, a_tr), lc.subset(st.tr_idx, trader, b_tr)
        te_w = w[te]
        print(f'pool {"seed5" if k is None else k}: fit rows {len(ax)} val rows {len(bb)}',
              {t: dict(fit_rate=round(float(np.average(rows[t].to_numpy(float)[ax], weights=w[ax])), 4), val_rate=round(float(np.average(rows[t].to_numpy(float)[bb], weights=w[bb])), 4),
                       fit_pos=int(rows[t].to_numpy(float)[ax].sum()), val_pos=int(rows[t].to_numpy(float)[bb].sum())) for t in ('y24', 'y_half')},
              'test weight in fit traders', round(float(te_w[np.isin(trader[te], a_tr)].sum() / te_w.sum()), 4), 'in val traders', round(float(te_w[np.isin(trader[te], b_tr)].sum() / te_w.sum()), 4), flush=True)
    ns = st.subsets['never_seen'](te)
    print('test rows', len(te), 'never seen rows', int(ns.sum()), 'weight share', round(float(w[te][ns].sum() / w[te].sum()), 4), 'never seen in band rows', int(st.subsets['never_seen_band'](te).sum()), flush=True)
    for t in ('y24', 'y_half'):
        yy = rows[t].to_numpy(float)
        print(t, 'test rate', round(float(np.average(yy[te], weights=w[te])), 4), 'never seen rate', round(float(np.average(yy[te][ns], weights=w[te][ns])), 4), 'test positives', int(yy[te].sum()), 'in-band positives', int(yy[te][st.subsets['in_band'](te)].sum()), flush=True)

if 'A' in which:
    log('=== A the seed-5 pool, five permutations, as lc.py, with a higher cap')
    for target, model, cap in (('y_half', 'hgb', 2000), ('y24', 'hgb', 1200), ('y24', 'logistic', None), ('y_half', 'logistic', None)):
        y = rows[target].to_numpy(float)
        J = lc_json(f'{target}__A+S+T__{model}')['records']
        for r_ in range(5):
            perm = np.random.default_rng(1000 + r_).permutation(fit_traders)
            for s in SHARES:
                keep = perm[:int(np.ceil(s * len(fit_traders)))]
                fx = lc.subset(st.a_idx, trader, keep)
                tag = f'A|{target}|{model}|{s}|{r_}'
                rec = hgb_point(target, y, tag, fx, bx, cap) if model == 'hgb' else logit_point(target, y, tag, fx, bx)
                j = next(x for x in J if x['curve'] == 'traders' and x['x'] == s and x['repeat'] == r_)
                assert abs(rec['at600']['all_auc'] - j['test_fit80_all_auroc']) < 1e-9, (tag, rec['at600']['all_auc'], j['test_fit80_all_auroc'])
            dump()
        tag = f'A|{target}|{model}|1.0|0'
        rec = hgb_point(target, y, tag, st.a_idx, bx, cap) if model == 'hgb' else logit_point(target, y, tag, st.a_idx, bx)
        j = next(x for x in J if x['curve'] == 'traders' and x['x'] == 1.0)
        assert abs(rec['at600']['all_auc'] - j['test_fit80_all_auroc']) < 1e-9
        tag = f'A|{target}|{model}|1.25|0'
        if model == 'hgb':
            rec2 = hgb_point(target, y, tag, st.tr_idx, bx, cap, base600=rec['it600'], baseN=rec['itN'])
        else:
            rec2 = logit_point(target, y, tag, st.tr_idx, bx, C=rec['C'])
        j = next(x for x in J if x['curve'] == 'traders' and x['x'] == 1.25)
        assert abs(rec2['at600']['all_auc'] - j['test_fit80_all_auroc']) < 1e-9
        print('reproduced', target, model, flush=True)
        dump()

if 'B' in which:
    log('=== B other 80/20 pools: x = 0.25, 0.5, 1.0 of the pool and all training traders, one permutation per pool')
    for target, model, cap in (('y_half', 'hgb', 1200), ('y24', 'hgb', 800), ('y_half', 'logistic', None), ('y24', 'logistic', None)):
        y = rows[target].to_numpy(float)
        for k in range(5):
            rng = np.random.default_rng(7000 + k)
            b_tr = rng.choice(tr_traders, int(0.2 * len(tr_traders)), replace=False)
            a_tr = np.setdiff1d(tr_traders, b_tr)
            ax, bb = lc.subset(st.tr_idx, trader, a_tr), lc.subset(st.tr_idx, trader, b_tr)
            perm = rng.permutation(a_tr)
            for s in (0.25, 0.5, 1.0):
                keep = perm[:int(np.ceil(s * len(a_tr)))]
                fx = lc.subset(st.tr_idx, trader, keep)
                tag = f'B|{target}|{model}|{s}|{k}'
                rec = hgb_point(target, y, tag, fx, bb, cap, grid=False) if model == 'hgb' else logit_point(target, y, tag, fx, bb)
            tag = f'B|{target}|{model}|1.25|{k}'
            if model == 'hgb':
                hgb_point(target, y, tag, st.tr_idx, bb, cap, base600=rec['it600'], baseN=rec['itN'], grid=False)
            else:
                logit_point(target, y, tag, st.tr_idx, bb, C=rec['C'])
            dump()

if 'C' in which:
    log('=== C fixed relative leaf: x=0.25 at leaf 25 (the relative size of 100 at x=1) and x=1.0 at leaf 400 (the relative size of 100 at x=0.25)')
    for target, cap in (('y24', 800), ('y_half', 1200)):
        y = rows[target].to_numpy(float)
        for r_ in range(5):
            perm = np.random.default_rng(1000 + r_).permutation(fit_traders)
            keep = perm[:int(np.ceil(0.25 * len(fit_traders)))]
            hgb_point(target, y, f'C|{target}|leaf25|0.25|{r_}', lc.subset(st.a_idx, trader, keep), bx, cap, prm=hgb_params(cols, 25), grid=False)
        hgb_point(target, y, f'C|{target}|leaf400|1.0|0', st.a_idx, bx, cap, prm=hgb_params(cols, 400), grid=False)
        dump()
dump()
log('done')
