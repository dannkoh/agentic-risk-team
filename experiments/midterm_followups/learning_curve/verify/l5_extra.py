"""L5 follow-up: paired intervals at a fixed C for every embargo, and how stable the window choice of C is when the validation traders in
the window are resampled. Same fits as windows_logit.py."""
import json

import numpy as np

from vcommon import OUTV, Q_END, DAY, SETS, core, fmt, lc, load, logit_fit, logit_pred, Log

log = Log('l5x')
rows, F, st = load()
y = rows.y24.to_numpy(float)
w, trader = st.w, st.trader
st_day = st.start // DAY
t_src = rows.t_src.to_numpy()
q_end_day, q_start_day = Q_END // DAY, st_day[st.tr_idx].min()
cols = SETS['A+S+T']
te = st.split_idx['test_fit80']
yte = y[te]
EMB = dict(none=np.ones(len(rows), bool), episode=rows.embargo_ok.to_numpy(), horizon=(t_src + DAY) <= Q_END)
WIN = {}
for side, days in lc.WINDOWS:
    WIN[f'{side}{days}'] = (q_end_day - days, q_end_day) if side == 'last' else (q_start_day, q_start_day + days)
GRID = (0.001, 0.01, 0.1, 1.0, 10.0)
SUBS = ('all', 'in_band', 'oct', 'nov', 'dec')
S = {}
SEL = {}
for emb in EMB:
    for nm, (lo, hi) in WIN.items():
        inw = (st_day >= lo) & (st_day < hi) & EMB[emb]
        fx, vx = st.a_idx[inw[st.a_idx]], st.b_idx[inw[st.b_idx]]
        vc = st.b_idx[EMB[emb][st.b_idx]]
        pv, pc = {}, {}
        for C in GRID:
            m, prep = logit_fit(F, cols, y, w, fx, C)
            pt = logit_pred(F, cols, m, prep, te)
            pv[C], pc[C] = logit_pred(F, cols, m, prep, vx), logit_pred(F, cols, m, prep, vc)
            for sub in SUBS:
                S[(nm, emb, C, sub)] = st.score(pt, yte, 'test_fit80', sub)[:, 0]
        # resample the validation traders of the window, whole traders, and record which C of the lc grid wins
        u, code = np.unique(trader[vx], return_inverse=True)
        rng = np.random.default_rng(11)
        wins = {C: 0 for C in core.CGRID}
        lls = {C: -(y[vx] * np.log(np.clip(pv[C], 1e-6, 1 - 1e-6)) + (1 - y[vx]) * np.log(1 - np.clip(pv[C], 1e-6, 1 - 1e-6))) for C in core.CGRID}
        for d in range(500):
            cnt = np.bincount(rng.integers(0, len(u), len(u)), minlength=len(u))
            wt = w[vx] * cnt[code]
            best = min(core.CGRID, key=lambda C: (wt * lls[C]).sum() / wt.sum())
            wins[best] += 1
        SEL[(nm, emb)] = wins
        log(nm, emb, 'fit', len(fx), 'val rows', len(vx), 'val traders', len(u), 'val pos', int(y[vx].sum()), 'C wins in 500 draws of validation traders', wins,
            'val ll', {C: round(float((w[vx] * lls[C]).sum() / w[vx].sum()), 5) for C in core.CGRID}, 'test all', {C: round(float(S[(nm, emb, C, 'all')][0]), 4) for C in GRID}, 'test band', {C: round(float(S[(nm, emb, C, 'in_band')][0]), 4) for C in GRID})
print('\nfixed C pairs', flush=True)
for a, b in (('last14', 'first28'), ('last14', 'last92'), ('last56', 'last14'), ('last28', 'last14'), ('last56', 'first56'), ('last92', 'first28'), ('last28', 'first28')):
    for emb in EMB:
        for C in (0.001, 0.01, 0.1):
            for sub in ('all', 'in_band'):
                print(f'{a}-{b} emb={emb} C={C} {sub}: {fmt(S[(a, emb, C, sub)] - S[(b, emb, C, sub)])}', flush=True)
print('\nby month, fixed C', flush=True)
for a, b in (('last14', 'first28'), ('last14', 'last92')):
    for C in (0.01, 0.1):
        for sub in ('oct', 'nov', 'dec'):
            print(f'{a}-{b} emb=none C={C} {sub}: {fmt(S[(a, "none", C, sub)] - S[(b, "none", C, sub)])}', flush=True)
json.dump({f'{k[0]}|{k[1]}': v for k, v in SEL.items()}, open(f'{OUTV}/l5_extra_sel.json', 'w'))
np.savez_compressed(f'{OUTV}/l5_extra.npz', **{'|'.join(map(str, k)): v for k, v in S.items()})
log('done')
