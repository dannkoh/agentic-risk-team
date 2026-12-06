"""Own point estimates of M_eff for the builder's 103 arms on two robustness outcomes (L levels incl. R0; dD destroyed avoided)."""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
import glob
import numpy as np, pandas as pd
POL = REPO_ROOT + '/experiments/liquidation_policy'
C = ['account', 'episode', 'arm', 'liq_events', 'destroyed']
d = pd.concat([pd.read_parquet(f, columns=C) for p in ('work/arms_main', 'work/arms_team', 'work/arms_match', 'verify/work/arms_extra', 'verify/work/arms_capmonx')
               for f in sorted(glob.glob(f'{POL}/{p}-*.parquet'))], ignore_index=True)
ep = d.groupby(['arm', 'account', 'episode'])[['liq_events', 'destroyed']].mean()
idx = ep.loc['R0'].index
acc = idx.get_level_values(0).to_numpy()
w = np.minimum(1.0, 10.0 / pd.Series(acc).map(pd.Series(acc).value_counts()).to_numpy())
arms = list(dict.fromkeys(d.arm))
Lm = np.column_stack([ep.loc[a].reindex(idx).liq_events.to_numpy(float) for a in arms])
Dm = np.column_stack([ep.loc[a].reindex(idx).destroyed.to_numpy(float) for a in arms])
def est(Y, names):
    v = np.cov(Y, rowvar=False, aweights=w).diagonal(); k = v > 0
    C = np.cov(Y[:, k], rowvar=False, aweights=w); s = np.sqrt(np.diag(C)); R = C / np.outer(s, s)
    ev = np.clip(np.linalg.eigvalsh(R), 0, None); M = len(ev)
    return dict(M=M, dropped=[n for n, kk in zip(names, k) if not kk], nyholt=round(1 + (M - 1) * (1 - ev.var(ddof=1) / M), 2),
                galwey=round(np.sqrt(ev).sum() ** 2 / ev.sum(), 2), li_ji=round(float(((ev >= 1) + ev - np.floor(ev)).sum()), 2))
print('arms', len(arms))
print('L levels 104', est(Lm, arms))
i0 = arms.index('R0'); pol = [a for a in arms if a != 'R0']
print('dD 103', est(np.column_stack([Dm[:, i0] - Dm[:, arms.index(a)] for a in pol]), pol))
