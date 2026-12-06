"""Panel claims checked on the 2025 replays: (1) the wrapper changes nothing, (2) the pool's shortfall, (3) the open convention."""
import glob, sys
import numpy as np, pandas as pd
S = sys.argv[1]            # folder holding out/, out_sf/, out_open/ and out_re/ (copies of $DATA_ROOT/veto_check/*)
load = lambda d: pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(f'{S}/{d}/veto-*.parquet'))], ignore_index=True)
ms = lambda x: int(pd.Timestamp(x, tz='UTC').timestamp() * 1000)
base, sf, op = load('out'), load('out_sf'), load('out_open')
assert sf.start_ms.max() < ms('2026-01-01') and op.start_ms.max() < ms('2026-01-01')

# 1. identity
b, s = base.set_index('episode_id').sort_index(), sf.set_index('episode_id').sort_index()
assert b.index.equals(s.index)
worst = 0.0
for c in b.columns:
    if b[c].dtype.kind in 'fi':
        x, y = b[c].to_numpy(float), s[c].to_numpy(float)
        assert (np.isnan(x) == np.isnan(y)).all(), c
        worst = max(worst, np.nanmax(np.abs(x - y) / np.maximum(1, np.abs(x))) if (~np.isnan(x)).any() else 0)
    else:
        assert (b[c].fillna('') == s[c].fillna('')).all(), c
print(f'1. wrapper identity: {len(b)} episodes, {len(b.columns)} columns, largest relative difference {worst:.1e}')

def test(d, split='2025-07-01'):
    sp = ms(split); tw = d[d.start_ms >= sp].groupby('trader_id').size()
    t = d[d.flag_ms.notna() & (d.start_ms >= sp)].copy()
    return t, np.minimum(1.0, 10 / t.trader_id.map(tw)).to_numpy()

def boot(t, w, f, n=1000):
    tr, code = np.unique(t.trader_id, return_inverse=True); rng = np.random.default_rng(0)
    out = []
    for _ in range(n):
        m = np.bincount(rng.integers(0, len(tr), len(tr)), minlength=len(tr))[code] * w
        out.append(f(m))
    return np.percentile(out, [2.5, 97.5])

# 2. shortfall
print('\n2. pool shortfall at the price the venue check used (upper bound), flagged episodes starting from 1 July 2025, weighted')
t, w = test(sf)
for arm in ('R0', 'stop', 'rule', 'close'):
    sh, de, dl, n = (w @ t[f'{arm}_shortfall']), (w @ t[f'{arm}_destroyed']), (w @ t[f'{arm}_destroyed_on_liquidated']), (w @ t[f'{arm}_liq_events'])
    lo, hi = boot(t, w, lambda m: 100 * (m @ t[f'{arm}_shortfall'].to_numpy()) / (m @ t[f'{arm}_destroyed'].to_numpy()))
    so = w @ t[f'{arm}_shortfall_open']
    print(f'   {arm:5s} liquidations {n:8.0f}  collateral lost ${de/1e6:6.2f}M (on liquidated ${dl/1e6:5.2f}M)  shortfall ${sh/1e6:6.3f}M = {100*sh/de:5.2f}% [{lo:.2f}, {hi:.2f}] of lost; at the open ${so/1e6:.3f}M;'
          f' share of liquidations with a shortfall: n/a per leg, episodes with any {100*np.average(t[f"{arm}_shortfall"]>0, weights=w):.1f}%')
print('   all 2025 unweighted, rule arm: shortfall $%.3fM of $%.1fM lost (%.2f%%); top 10 episodes hold %.0f%% of shortfall' % (
    sf.rule_shortfall.sum()/1e6, sf.rule_destroyed.sum()/1e6, 100*sf.rule_shortfall.sum()/sf.rule_destroyed.sum(),
    100*sf.rule_shortfall.nlargest(10).sum()/max(sf.rule_shortfall.sum(),1e-9)))
fl = sf[sf.flag_ms.notna()]
print('   all 2025 unweighted, flagged, as traded: shortfall $%.3fM of $%.1fM lost (%.2f%%); leverage>50 holds %.0f%% of it' % (
    fl.R0_shortfall.sum()/1e6, fl.R0_destroyed.sum()/1e6, 100*fl.R0_shortfall.sum()/fl.R0_destroyed.sum(),
    100*fl.R0_shortfall[fl.leverage>50].sum()/max(fl.R0_shortfall.sum(),1e-9)))

# 3. conventions
print('\n3. venue check at the adverse extreme (primary) against the minute open; flagged test episodes, weighted')
for name, d in (('extreme', sf), ('open', op)):
    t, w = test(d)
    L = {a: w @ t[f'{a}_liq_events'] for a in ('R0', 'stop', 'rule', 'close')}
    D = {a: (w @ t[f'{a}_destroyed'])/1e6 for a in L}
    N = {a: (w @ t[f'{a}_ledger_net'])/1e6 for a in L}
    extra = (t.stop_liq_events - t.rule_liq_events).to_numpy()
    lo, hi = boot(t, w, lambda m: m @ extra)
    y = (t.stop_liq_events <= t.rule_liq_events).to_numpy()
    print(f'   {name:8s} flagged {len(t)} (all 2025: {int(d.flag_ms.notna().sum())})  liquidations as traded {L["R0"]:.0f}, stop {L["stop"]:.0f}, rule {L["rule"]:.0f}, close {L["close"]:.0f}')
    print(f'            stop alone avoids {100*(1-L["stop"]/L["R0"]):.1f}% of as-traded liquidations; rule {100*(1-L["rule"]/L["R0"]):.1f}%; vetoing every cut costs {L["stop"]-L["rule"]:.0f} [{lo:.0f}, {hi:.0f}] extra; "no extra liquidation" true in {100*np.average(y, weights=w):.1f}%')
    print(f'            collateral lost $M: as traded {D["R0"]:.1f}, stop {D["stop"]:.1f}, rule {D["rule"]:.1f}, close {D["close"]:.1f};  net $M: {N["R0"]:.1f}, {N["stop"]:.1f}, {N["rule"]:.1f}, {N["close"]:.1f}')
    hi_l = (t.leverage > 88).to_numpy()
    print(f'            above 88x: {100*w[hi_l].sum()/w.sum():.1f}% of episodes hold {100*(w[hi_l]@extra[hi_l])/max(w@extra,1e-9):.0f}% of the extra liquidations')

# 4. episodes that start in 2025 but run into 2026
from sklearn.metrics import roc_auc_score
print('\n4. episodes starting in 2025 that run past 1 January 2026')
late = sf.end_ms >= ms('2026-01-01')
t, w = test(sf)
lt = (t.end_ms >= ms('2026-01-01')).to_numpy()
print(f'   {int(late.sum())} of {len(sf)} episodes; first flags dated 2026: {int((sf.flag_ms >= ms("2026-01-01")).sum())}; in the flagged test set {int(lt.sum())} episodes hold {100*(w[lt]@t.R0_posted[lt])/(w@t.R0_posted):.1f}% of posted collateral')
for name, k in (('all flagged test', np.ones(len(t), bool)), ('ending inside 2025', ~lt)):
    T, W = t[k], w[k]
    L = {a: W @ T[f'{a}_liq_events'] for a in ('R0', 'stop', 'rule', 'close')}
    D = {a: (W @ T[f'{a}_destroyed'])/1e6 for a in L}
    N = {a: (W @ T[f'{a}_ledger_net'])/1e6 for a in L}
    y = (T.stop_liq_events <= T.rule_liq_events).to_numpy().astype(int); p = T.p_liq_24h.to_numpy(); lev = T.leverage.fillna(1e9).to_numpy()
    yn = (T.stop_ledger_net > T.rule_ledger_net).to_numpy().astype(int)
    print(f'   {name:19s} n {len(T)}: liquidations {L["R0"]:.0f} / {L["stop"]:.0f} / {L["rule"]:.0f} / {L["close"]:.0f}; lost $M {D["R0"]:.1f} / {D["stop"]:.1f} / {D["rule"]:.1f} / {D["close"]:.1f}; net $M {N["R0"]:.1f} / {N["stop"]:.1f} / {N["rule"]:.1f} / {N["close"]:.1f}')
    print(f'   {"":19s} AUC of p for "stop beat rule on net" {roc_auc_score(yn, p, sample_weight=W):.3f}; for "no extra liquidation": -p {roc_auc_score(y, -p, sample_weight=W):.3f}, -leverage {roc_auc_score(y, -lev, sample_weight=W):.3f}')
