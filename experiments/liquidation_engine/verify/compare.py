"""Compare the builder's arms (work/) with the verifier's re-runs (verify/work/<tag>/) on the shards both have.
Weights are the full-sample min(1, 10/n) from the pickles; totals are over the common shards only.
python -B verify/compare.py [tag ...]   (default: orig fixed_AB fixed_A)"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob
import os
import pickle
import sys

import numpy as np
import pandas as pd

CF = DATA_ROOT + '/cf'
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tags = sys.argv[1:] or ['orig', 'fixed_AB', 'fixed_A']

eps = []
for p in sorted(glob.glob(f'{CF}/episodes/episodes-*.pkl')):
    for e in pickle.load(open(p, 'rb')):
        eps.append((e['account'], e['episode']))
ep = pd.DataFrame(eps, columns=['account', 'episode'])
ep['w'] = np.minimum(1.0, 10 / ep.groupby('account').account.transform('size'))


def load(folder, stage='main'):
    files = sorted(glob.glob(f'{folder}/arms_{stage}-*.parquet'))
    shards = [os.path.basename(f).split('-')[1][:-8] for f in files]
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True), shards


runs = {}
for tag in tags:
    folder = f'{HERE}/verify/work/{tag}'
    if glob.glob(f'{folder}/arms_main-*.parquet'):
        runs[tag], shards = load(folder)
        print(tag, 'shards', len(shards), 'rows', len(runs[tag]))
builder_all, _ = load(f'{HERE}/work')
common = set.intersection(*[set(map(tuple, r[['account', 'episode']].drop_duplicates().to_numpy())) for r in runs.values()])
print('common episodes', len(common))
key = pd.MultiIndex.from_tuples(sorted(common), names=['account', 'episode'])
builder = builder_all.set_index(['account', 'episode']).loc[key].reset_index()
runs = {t: r.set_index(['account', 'episode']).loc[key].reset_index() for t, r in runs.items()}
w = ep.set_index(['account', 'episode']).loc[key, 'w'].to_numpy()

NUM = ['destroyed', 'destroyed_ub', 'posted', 'out', 'ledger_net', 'liq_events', 'liq_coll', 'policy_closes', 'policy_trims', 'leg_stops',
       'cut_orders', 'cut_notional', 'exposure', 'increase_orders', 'increase_notional', 'max_drawdown', 'final_equity']


def arm_frame(df, arm):
    a = df[df.arm == arm].set_index(['account', 'episode']).loc[key]
    return a


# 1. determinism: builder vs orig re-run, every arm, every numeric column
if 'orig' in runs:
    worst = 0.0
    for arm in builder.arm.unique():
        b, o = arm_frame(builder, arm), arm_frame(runs['orig'], arm)
        for col in NUM:
            d = np.nanmax(np.abs(b[col].to_numpy(float) - o[col].to_numpy(float)))
            worst = max(worst, d)
    print(f'determinism (builder vs orig re-run), max abs difference over all arms and columns: {worst:.3e}')


# 2. per-arm comparison of the headline measures
def meas(df, arm, base):
    a, b = arm_frame(df, arm), arm_frame(df, base)
    out = dict(destroyed_musd=w @ a.destroyed / 1e6, destroyed_pct=(w @ a.destroyed) / (w @ b.destroyed),
               liq_per_ep=(w @ a.liq_events) / w.sum(), liq_avoided=1 - (w @ a.liq_events) / (w @ b.liq_events),
               ep_with_liq=(w @ (a.liq_events > 0)) / w.sum(),
               half_lost=(w @ ((a.destroyed >= 0.5 * a.posted) & (a.posted > 0))) / w.sum(),
               mean_share=(w @ np.where(a.posted > 0, a.destroyed / a.posted.where(a.posted > 0, 1), 0)) / w.sum(),
               orders_cut=(w @ a.cut_orders) / (w @ b.increase_orders), notional_clipped=(w @ a.cut_notional) / (w @ b.increase_notional),
               exposure_removed=1 - (w @ a.exposure) / (w @ b.exposure), net_vs_R0_musd=w @ (a.ledger_net - b.ledger_net) / 1e6,
               posted_musd=w @ a.posted / 1e6)
    if 'refused_on_held' in a:
        out['refused_on_held'] = int(a.refused_on_held.sum())
        out['refused_topup_musd'] = w @ a.refused_topup / 1e6
    return out


ARMS = ['R0_as_traded', 'R0r_recorded', 'R1_leg_f50', 'R1_acct_phi25', 'R2_leg_N5', 'R2_leg_N10', 'R2_leg_N20', 'R2_leg_N50', 'R3_g75', 'R3_g50', 'R3_loss25',
        'R4_m2_15', 'R4_m5_15', 'R5_first_book', 'R7a_N10_g50_f50', 'R7b_N20_m5_15', 'R8_declared_stop', 'R8_declared_stop_cppi1', 'R2_leg_N10_scaled']
rows = []
for arm in ARMS:
    for tag, df in [('builder', builder)] + list(runs.items()):
        if tag == 'orig':
            continue
        if arm not in df.arm.unique():
            continue
        rows.append(dict(arm=arm, run=tag, **meas(df, arm, 'R0_as_traded')))
T = pd.DataFrame(rows)
pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)
fmtp = lambda x: f'{x:.1%}'
show = T.copy()
for c in ['destroyed_pct', 'liq_avoided', 'ep_with_liq', 'half_lost', 'mean_share', 'orders_cut', 'notional_clipped', 'exposure_removed']:
    show[c] = show[c].map(fmtp)
for c in ['destroyed_musd', 'net_vs_R0_musd', 'posted_musd']:
    show[c] = show[c].map(lambda x: f'{x:+.2f}' if c == 'net_vs_R0_musd' else f'{x:.2f}')
show['liq_per_ep'] = show.liq_per_ep.map(lambda x: f'{x:.4f}')
if 'refused_topup_musd' in show:
    show['refused_topup_musd'] = show.refused_topup_musd.map(lambda x: '' if pd.isna(x) else f'{x:.3f}')
    show['refused_on_held'] = show.refused_on_held.map(lambda x: '' if pd.isna(x) else f'{int(x)}')
print(show.to_string(index=False))
T.to_csv(f'{HERE}/verify/compare_{len(common)}eps.csv', index=False)

# 3. chance (R6) if present
for tag in runs:
    f = f'{HERE}/verify/work/{tag}'
    if glob.glob(f'{f}/arms_chance-*.parquet'):
        ch, _ = load(f, 'chance')
        bch, _ = load(f'{HERE}/work', 'chance')
        num = [c for c in NUM if c in ch]
        for lab, d in (('builder', bch), (tag, ch)):
            per = d.groupby(['account', 'episode'])[num].mean()
            per = per.loc[per.index.intersection(key)]
            k2 = per.index
            w2 = ep.set_index(['account', 'episode']).loc[k2, 'w'].to_numpy()
            r0 = arm_frame(builder if lab == 'builder' else runs[tag], 'R0_as_traded').loc[k2]
            print(f"R6 chance [{lab}] on {len(k2)} episodes, seeds {d.seed.nunique()}: destroyed {(w2 @ per.destroyed) / (w2 @ r0.destroyed):.1%} of R0, liq avoided {1 - (w2 @ per.liq_events) / (w2 @ r0.liq_events):.1%}, "
                  f"orders cut {(w2 @ per.cut_orders) / (w2 @ r0.increase_orders):.1%}, notional {(w2 @ per.cut_notional) / (w2 @ r0.increase_notional):.1%}, exposure removed {1 - (w2 @ per.exposure) / (w2 @ r0.exposure):.1%}, net vs R0 {w2 @ (per.ledger_net - r0.ledger_net) / 1e6:+.2f}")
