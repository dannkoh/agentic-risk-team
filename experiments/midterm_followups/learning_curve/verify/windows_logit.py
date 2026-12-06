"""L5: logistic on y24, windows of training days. Checks: the embargo (episodes ending after 2024-09-30, and rows whose 24 h
label reaches past it), the validation selection of C, paired intervals, equal-length rolling windows, the T warm-up (A and A+S
columns), test traders already seen, month of the test quarter, and a placebo inside July-August scored on September."""
import json
import sys

import numpy as np

from vcommon import OUTV, Q_END, DAY, SETS, ci, core, fmt, lc, lc_json, load, logit_fit, logit_pred, Log

log = Log('logit')
rows, F, st = load()
y = rows.y24.to_numpy(float)
w = st.w
trader = st.trader
st_day = st.start // DAY
t_src = rows.t_src.to_numpy()
end_ms = rows.end_ms.to_numpy()
q_end_day, q_start_day = Q_END // DAY, st_day[st.tr_idx].min()
log('train rows', len(st.tr_idx), 'test rows', len(st.te_idx), 'q_start_day', q_start_day, 'q_end_day', q_end_day, 'days', q_end_day - q_start_day)
# boundary checks, counts only: is anything in these frames dated in the sealed period
print('t_src >= 2025 rows', int((t_src >= core.END_2024).sum()), '| end_ms >= 2025 rows', int((end_ms >= core.END_2024).sum()), flush=True)
print('train rows with t_src >= 2024-10-01:', int((t_src[st.tr_idx] >= Q_END).sum()), 'embargo_ok false:', int((~rows.embargo_ok.to_numpy()[st.tr_idx]).sum()), flush=True)

EMB = dict(none=np.ones(len(rows), bool), episode=rows.embargo_ok.to_numpy(), horizon=(t_src + DAY) <= Q_END)
SUBS = ('all', 'in_band', 'never_seen', 'never_seen_band', 'with_history', 'no_history', 'oct', 'nov', 'dec')
CGRID = core.CGRID
te = st.split_idx['test_fit80']
yte = y[te]
ALL = {}
REC = []


def stats(fit_ix, val_ix):
    pos = (y[fit_ix] * w[fit_ix]).sum()
    te_w = w[te]
    in_fit = np.isin(trader[te], np.unique(trader[fit_ix]))
    hist = rows.t_n_prev.to_numpy()
    return dict(fit_rows=int(len(fit_ix)), fit_traders=int(len(np.unique(trader[fit_ix]))), val_rows=int(len(val_ix)), val_traders=int(len(np.unique(trader[val_ix]))),
                fit_pos_rows=int(y[fit_ix].sum()), fit_pos_w=float(pos), fit_rate_w=float(pos / w[fit_ix].sum()), val_pos_rows=int(y[val_ix].sum()),
                share_hist_w=float(np.average(hist[fit_ix] > 0, weights=w[fit_ix])), median_nprev=float(np.median(hist[fit_ix])),
                rows_after_oct1=int((t_src[fit_ix] >= Q_END).sum()), rows_label_past_oct1=int(((t_src[fit_ix] + DAY) > Q_END).sum()),
                test_weight_in_fit_traders=float(te_w[in_fit].sum() / te_w.sum()),
                band_share_w=float(np.average((st.barrier[fit_ix] >= .01) & (st.barrier[fit_ix] <= .3), weights=w[fit_ix])))


def run(name, cols_name, lo, hi, emb, val_all_rows=True):
    """Fit one window at every C; keep test scores for the C chosen on window validation rows, on all validation rows, and at 0.1."""
    cols = SETS[cols_name]
    inw = (st_day >= lo) & (st_day < hi) & EMB[emb]
    fit_w, val_w = st.a_idx[inw[st.a_idx]], st.b_idx[inw[st.b_idx]]
    val_c = st.b_idx[EMB[emb][st.b_idx]]
    rec = dict(name=name, cols=cols_name, emb=emb, **stats(fit_w, val_w))
    per, preds = {}, {}
    for C in CGRID + (0.001,):
        m, prep = logit_fit(F, cols, y, w, fit_w, C)
        pv = logit_pred(F, cols, m, prep, val_w)
        pc = logit_pred(F, cols, m, prep, val_c)
        pt = logit_pred(F, cols, m, prep, te)
        preds[C] = pt
        per[C] = dict(val_w_ll=core.wlogloss(y[val_w], pv, w[val_w]), val_c_ll=core.wlogloss(y[val_c], pc, w[val_c]),
                      test_all=float(st.score(pt, yte, 'test_fit80', 'all', boot=False)[0, 0]),
                      test_band=float(st.score(pt, yte, 'test_fit80', 'in_band', boot=False)[0, 0]),
                      test_ll=float(st.score(pt, yte, 'test_fit80', 'all', boot=False)[0, 1]))
    sel_w = min(CGRID, key=lambda C: per[C]['val_w_ll'])
    sel_c = min(CGRID, key=lambda C: per[C]['val_c_ll'])
    rec.update(sel_window=sel_w, sel_common=sel_c, per_C={str(k): v for k, v in per.items()})
    REC.append(rec)
    for sel_name, C in (('winval', sel_w), ('common', sel_c), ('C0.1', 0.1)):
        for sub in SUBS:
            k = (name, cols_name, emb, C, sub)
            if k not in ALL:
                ALL[k] = st.score(preds[C], yte, 'test_fit80', sub)[:, 0]
    log(name, cols_name, emb, f"rows {rec['fit_rows']} traders {rec['fit_traders']} valrows {rec['val_rows']} pos_w {rec['fit_pos_w']:.0f} rate {rec['fit_rate_w']:.3f} hist {rec['share_hist_w']:.2f} after_oct1 {rec['rows_after_oct1']} label_past {rec['rows_label_past_oct1']} te_in_fit {rec['test_weight_in_fit_traders']:.3f} band {rec['band_share_w']:.3f}",
        f"sel_w {sel_w} sel_c {sel_c}", {str(c): (round(per[c]['test_all'], 4), round(per[c]['test_band'], 4)) for c in per})
    return rec


CLAIM = {}
for side, days in lc.WINDOWS:
    lo, hi = (q_end_day - days, q_end_day) if side == 'last' else (q_start_day, q_start_day + days)
    CLAIM[f'{side}{days}'] = (lo, hi)
log('=== claimed windows, three embargo treatments')
for emb in EMB:
    for nm, (lo, hi) in CLAIM.items():
        run(nm, 'A+S+T', lo, hi, emb)

J = lc_json('y24__A+S+T__logistic')
for r in J['records']:
    if r['curve'] == 'days':
        k = (r['x'], 'A+S+T', 'none', r['hyper'], 'all')
        print('reproduce', r['x'], 'C', r['hyper'], 'json', round(r['test_fit80_all_auroc'], 6), 'mine', round(float(ALL[k][0]), 6), flush=True)
        assert abs(ALL[k][0] - r['test_fit80_all_auroc']) < 1e-9


def rec_of(nm, cols, emb):
    return next(r for r in REC if r['name'] == nm and r['cols'] == cols and r['emb'] == emb)


def diff(a, b, cols='A+S+T', emb='none', sel='winval', sub='all', emb_b=None):
    ra, rb = rec_of(a, cols, emb), rec_of(b, cols, emb_b or emb)
    pick = lambda r: dict(winval=r['sel_window'], common=r['sel_common'])[sel] if sel != 'C0.1' else 0.1
    Ca, Cb = pick(ra), pick(rb)
    v = ALL[(a, cols, emb, Ca, sub)] - ALL[(b, cols, emb_b or emb, Cb, sub)]
    return v, Ca, Cb


log('=== last14 minus first28 and friends, by embargo and selection')
for a, b in (('last14', 'first28'), ('last14', 'last92'), ('last28', 'first28'), ('last56', 'first56'), ('last14', 'first56'), ('first56', 'first28'), ('last92', 'first28')):
    for emb in EMB:
        for sel in ('winval', 'common', 'C0.1'):
            for sub in ('all', 'in_band'):
                v, Ca, Cb = diff(a, b, emb=emb, sel=sel, sub=sub)
                print(f'{a}-{b} emb={emb} sel={sel} C=({Ca},{Cb}) {sub}: A {ALL[(a, "A+S+T", emb, Ca, sub)][0]:.4f} B {ALL[(b, "A+S+T", emb, Cb, sub)][0]:.4f} d {fmt(v)}', flush=True)

log('=== subsets of the test quarter, last14 minus first28, embargo none and episode, window selection')
for emb in ('none', 'episode'):
    for sub in ('never_seen', 'never_seen_band', 'with_history', 'no_history', 'oct', 'nov', 'dec'):
        v, Ca, Cb = diff('last14', 'first28', emb=emb, sub=sub)
        print(f'last14-first28 emb={emb} {sub}: {fmt(v)}', flush=True)
        v, Ca, Cb = diff('last14', 'last92', emb=emb, sub=sub)
        print(f'last14-last92 emb={emb} {sub}: {fmt(v)}', flush=True)

log('=== warm-up: the same windows on A and A+S columns')
for cols in ('A', 'A+S'):
    for emb in ('none', 'episode'):
        for nm, (lo, hi) in CLAIM.items():
            run(nm, cols, lo, hi, emb)
        for a, b in (('last14', 'first28'), ('last14', 'last92'), ('first56', 'first28')):
            for sub in ('all', 'in_band'):
                v, Ca, Cb = diff(a, b, cols=cols, emb=emb, sub=sub)
                print(f'{cols} {a}-{b} emb={emb} C=({Ca},{Cb}) {sub}: {fmt(v)}', flush=True)

log('=== rolling equal-length windows, A+S+T')
ROLL = {}
for k in range(6):
    ROLL[f'r14_end{14 * k}'] = (q_end_day - 14 * (k + 1), q_end_day - 14 * k)
ROLL['r14_start0'] = (q_start_day, q_start_day + 14)
for i in (14, 28, 42, 50):
    ROLL[f'r28_start{i}'] = (q_start_day + i, q_start_day + i + 28)
for emb in ('none', 'episode'):
    for nm, (lo, hi) in ROLL.items():
        r = run(nm, 'A+S+T', lo, hi, emb)
sub_rows = []
print('window, lo_offset, emb, rows, C_sel, test_all(winval), test_band(winval), test_all(C0.1), test_band(C0.1)', flush=True)
for nm, (lo, hi) in {**ROLL, 'last14': CLAIM['last14'], 'first28': CLAIM['first28'], 'last28': CLAIM['last28']}.items():
    for emb in ('none', 'episode'):
        r = rec_of(nm, 'A+S+T', emb)
        C = r['sel_window']
        print(nm, lo - q_start_day, emb, r['fit_rows'], C, round(ALL[(nm, 'A+S+T', emb, C, 'all')][0], 4), round(ALL[(nm, 'A+S+T', emb, C, 'in_band')][0], 4),
              round(ALL[(nm, 'A+S+T', emb, 0.1, 'all')][0], 4), round(ALL[(nm, 'A+S+T', emb, 0.1, 'in_band')][0], 4), flush=True)
order14 = ['r14_start0', 'r14_end70', 'r14_end56', 'r14_end42', 'r14_end28', 'r14_end14', 'r14_end0']
for emb in ('none', 'episode'):
    s = [ALL[(n, 'A+S+T', emb, 0.1, 'all')][0] for n in order14]
    print('14-day windows oldest to newest at C=0.1', emb, np.round(s, 4), 'spread sd', round(float(np.std(s, ddof=1)), 4), flush=True)
    for n in order14[:-1]:
        v = ALL[('r14_end0', 'A+S+T', emb, 0.1, 'all')] - ALL[(n, 'A+S+T', emb, 0.1, 'all')]
        print(f'  newest14 - {n} emb={emb}: {fmt(v)}', flush=True)

log('=== first 28 days cut to the row count of last 14, whole traders, five draws')
lo, hi = CLAIM['first28']
inw = (st_day >= lo) & (st_day < hi)
fit_w, val_w = st.a_idx[inw[st.a_idx]], st.b_idx[inw[st.b_idx]]
target = rec_of('last14', 'A+S+T', 'none')['fit_rows']
cols = SETS['A+S+T']
sub_scores = []
for s in range(5):
    tr_u = np.random.default_rng(4000 + s).permutation(np.unique(trader[fit_w]))
    cnt = np.bincount(np.searchsorted(np.unique(trader[fit_w]), trader[fit_w]))
    order = np.searchsorted(np.unique(trader[fit_w]), tr_u)
    keep = tr_u[:int(np.searchsorted(np.cumsum(cnt[order]), target)) + 1]
    fx = fit_w[np.isin(trader[fit_w], keep)]
    best = None
    for C in CGRID:
        m, prep = logit_fit(F, cols, y, w, fx, C)
        ll = core.wlogloss(y[val_w], logit_pred(F, cols, m, prep, val_w), w[val_w])
        if best is None or ll < best[0]:
            best = (ll, C, m, prep)
    pt = logit_pred(F, cols, best[2], best[3], te)
    a = st.score(pt, yte, 'test_fit80', 'all')[:, 0]
    b = st.score(pt, yte, 'test_fit80', 'in_band')[:, 0]
    sub_scores.append((a, b))
    print(f'first28 cut draw {s}: rows {len(fx)} traders {len(keep)} C {best[1]} test {a[0]:.4f} band {b[0]:.4f}', flush=True)
Am = np.mean([a for a, b in sub_scores], axis=0)
C14 = rec_of('last14', 'A+S+T', 'none')['sel_window']
print('last14 minus first28 cut to equal rows (mean of draws):', fmt(ALL[('last14', 'A+S+T', 'none', C14, 'all')] - Am), 'perm sd', round(float(np.std([a[0] for a, b in sub_scores], ddof=1)), 4), flush=True)

log('=== placebo inside July-August, scored on September: is a short late window as good as all, and better than the first 28 days?')
sep_day = core.SEP // DAY
sp = st.split_idx['ts_september']
ys = y[sp]
PLAC = dict(p_last14=(sep_day - 14, sep_day), p_last28=(sep_day - 28, sep_day), p_all=(q_start_day, sep_day), p_first28=(q_start_day, q_start_day + 28),
            p_first14=(q_start_day, q_start_day + 14), p_mid14=(q_start_day + 28, q_start_day + 42))
PEMB = dict(none=np.ones(len(rows), bool), episode=end_ms <= core.SEP)
PA = {}
for emb, mask in PEMB.items():
    for nm, (lo, hi) in PLAC.items():
        inw = (st_day >= lo) & (st_day < hi) & mask
        fit_w, val_w = st.a_idx[inw[st.a_idx]], st.b_idx[inw[st.b_idx]]
        best = None
        tests = {}
        for C in CGRID:
            m, prep = logit_fit(F, cols, y, w, fit_w, C)
            ll = core.wlogloss(y[val_w], logit_pred(F, cols, m, prep, val_w), w[val_w])
            pt = logit_pred(F, cols, m, prep, sp)
            tests[C] = st.score(pt, ys, 'ts_september', 'all')[:, 0]
            tb = st.score(pt, ys, 'ts_september', 'in_band')[:, 0]
            tests[('b', C)] = tb
            if best is None or ll < best[0]:
                best = (ll, C)
        PA[(nm, emb)] = (tests[best[1]], tests[('b', best[1])], tests[0.1], tests[('b', 0.1)])
        print(f'placebo {nm} emb={emb}: rows {len(fit_w)} traders {len(np.unique(trader[fit_w]))} pos {int(y[fit_w].sum())} C {best[1]} sept all {tests[best[1]][0]:.4f} band {tests[("b", best[1])][0]:.4f} | C0.1 all {tests[0.1][0]:.4f} band {tests[("b", 0.1)][0]:.4f}', flush=True)
    for a, b in (('p_last14', 'p_first28'), ('p_last14', 'p_all'), ('p_last28', 'p_first28'), ('p_first28', 'p_all')):
        print(f'  placebo {a}-{b} emb={emb} all: {fmt(PA[(a, emb)][0] - PA[(b, emb)][0])}', flush=True)
        print(f'  placebo {a}-{b} emb={emb} band: {fmt(PA[(a, emb)][1] - PA[(b, emb)][1])}', flush=True)

json.dump(REC, open(f'{OUTV}/windows_logit.json', 'w'))
np.savez_compressed(f'{OUTV}/windows_logit.npz', **{'|'.join(map(str, k)): v for k, v in ALL.items()})
log('done')
