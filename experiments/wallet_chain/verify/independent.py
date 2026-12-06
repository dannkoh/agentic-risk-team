"""Verifier's independent recomputation of the sanity baselines and headline numbers from the episode rows.

Written from scratch (pandas groupby, own CVaR, own cool-off / budget / bound loops); shares no code with chain.py.
Inputs: ../episode_arms.parquet and the anonymised dev tables. Prints everything.
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import numpy as np
import pandas as pd

HERE = REPO_ROOT + '/experiments/wallet_chain'
TAB = DATA_ROOT + '/deepseek/tables'
DAY = 86_400_000

raw = pd.read_parquet(f'{HERE}/episode_arms.parquet')


def arm(name):
    d = raw[raw.arm == name].sort_values(['trader', 'start_ms', 'episode']).reset_index(drop=True)
    d['loss'] = (-d['pnl']).clip(lower=0)
    return d


a, b, c = arm('as_traded'), arm('stop'), arm('cap_loss')
n = b.groupby('trader')['episode'].transform('size').to_numpy()
w = np.minimum(1.0, 10.0 / n)


def wq(x, w, q):
    o = np.argsort(x)
    cw = np.cumsum(w[o]) / w.sum()
    return x[o][min(np.searchsorted(cw, q), len(x) - 1)]


print('--- sanity (trader-cap weights) ---')
for nm, d in (('as traded', a), ('stop', b)):
    dd = d['max_drawdown'].to_numpy()
    print(nm, 'reached %.2f%%' % (100 * w @ d.reached / w.sum()), 'depth %.2f%%' % (100 * w @ np.maximum(dd - 0.1, 0) / w.sum()),
          'p99 %.1f%%' % (100 * wq(dd, w, 0.99)), 'orders cut %.1f%%' % (100 * w @ d.cut_orders / (w @ d.increases)))

# cross-check every stop / as-traded episode against the group's dev_policies table
pol = pd.read_parquet(f'{TAB}/dev_policies.parquet', columns=['trader', 'episode', 'policy', 'reached', 'max_drawdown', 'loss_usd', 'cut_orders', 'increases', 'ret'])
for nm, d in (('as_traded', a), ('stop', b)):
    p = pol[pol.policy == nm].merge(d, on=['trader', 'episode'], suffixes=('_p', ''))
    print(nm, 'joined', len(p), 'reached mismatch', int((p.reached_p != p.reached).sum()),
          'maxdd maxabs %.2e' % np.abs(p.max_drawdown_p - p.max_drawdown).max(),
          'loss maxabs %.4f' % np.abs(p.loss_usd - p.loss).max(), 'cut mismatch', int((p.cut_orders_p != p.cut_orders).sum()),
          'ret maxabs %.2e' % np.abs(p.ret - p.pnl / p.recorded_capital).max())


def cvar(x, alpha=0.05):
    """Mean of the worst alpha share, fractional boundary."""
    s = np.sort(np.asarray(x, float))[::-1]
    k = alpha * len(s)
    j = int(k)
    return (s[:j].sum() + (k - j) * s[j]) / k


def traders(d):
    g = d.groupby('trader')
    return pd.DataFrame(dict(total=g['loss'].sum(), worst=g['loss'].max(), net=g['pnl'].sum(),
                             med=b.groupby('trader')['recorded_capital'].median(),
                             mx=b.groupby('trader')['recorded_capital'].max()))


tb = traders(b)
print('--- across episodes under b ---')
print('traders', len(tb), 'CVaR95 units total %.3f worst-episode %.3f -> accumulation %.1f%%' % (
    cvar(tb.total / tb.med), cvar(tb.worst / tb.med), 100 * (1 - cvar(tb.worst / tb.med) / cvar(tb.total / tb.med))))
print('CVaR95 USD total %.0f worst-episode %.0f -> %.1f%%' % (cvar(tb.total), cvar(tb.worst), 100 * (1 - cvar(tb.worst) / cvar(tb.total))))
ta = traders(a)
print('as traded: CVaR95 units total %.3f worst %.3f -> %.1f%%; USD %.0f' % (
    cvar(ta.total / ta.med), cvar(ta.worst / ta.med), 100 * (1 - cvar(ta.worst / ta.med) / cvar(ta.total / ta.med)), cvar(ta.total)))


# blow-ups and loss after the first blow-up (b)
def blow(d):
    return (d.reached | (d.liquidations > 0)).to_numpy()


bb = blow(b)
after_first = np.zeros(len(b), bool)
within = {h: np.zeros(len(b), bool) for h in (7, 30)}
for t, idx in b.groupby('trader').indices.items():
    seen, last_end = False, None
    for i in idx:
        if seen:
            after_first[i] = True
            for h in within:
                if b.start_ms[i] - last_end <= h * DAY:
                    within[h][i] = True
        if bb[i]:
            seen, last_end = True, b.end_ms[i]
L = b.loss.to_numpy()
print('USD loss after first blow-up %.1f%% (episodes %.1f%%); within 30d %.1f%%; within 7d %.1f%%' % (
    100 * L[after_first].sum() / L.sum(), 100 * after_first.mean(), 100 * L[within[30]].sum() / L.sum(), 100 * L[within[7]].sum() / L.sum()))
first = ~b.trader.duplicated().to_numpy()
print('USD loss in 2nd+ episodes %.1f%%' % (100 * L[~first].sum() / L.sum()))

# serial blow-up share: any two blow-ups with starts <= 30 d apart
ser = 0
for t, idx in b.groupby('trader').indices.items():
    s = b.start_ms.to_numpy()[idx][bb[idx]]
    if len(s) > 1 and (np.diff(np.sort(s)) <= 30 * DAY).any():
        ser += 1
print('serial blow-up share %.2f%%' % (100 * ser / len(tb)))


# --- arms built independently ---
def blocked_cooloff(hours):
    blk = np.zeros(len(b), bool)
    for t, idx in b.groupby('trader').indices.items():
        trig = None
        for i in idx:
            if trig is not None and (hours is None or b.start_ms[i] - trig <= hours * 3_600_000):
                blk[i] = True
            elif bb[i]:
                trig = b.end_ms[i]
    return blk


def blocked_budget(beta):
    blk = np.zeros(len(b), bool)
    for t, idx in b.groupby('trader').indices.items():
        caps, booked = [], []
        for i in idx:
            caps.append(b.recorded_capital[i])
            s = b.start_ms[i]
            trailing = sum(l for e, l in booked if s - 30 * DAY < e <= s)
            if trailing > beta * np.median(caps):
                blk[i] = True
            else:
                booked.append((b.end_ms[i], L[i]))
    return blk


def with_blocked(blk):
    d = b.copy()
    d.loc[blk, ['pnl', 'loss']] = 0.0
    return d


base_u, base_usd = cvar(tb.total / tb.med), cvar(tb.total)
print('--- arms vs b (CVaR95 x median capital; USD) ---')
for nm, blk in (('d 72h', blocked_cooloff(72)), ('d 7d', blocked_cooloff(168)), ('d 24h', blocked_cooloff(24)),
                ('e 0.1', blocked_budget(0.10)), ('e 0.25', blocked_budget(0.25)), ('bound', blocked_cooloff(None))):
    t = traders(with_blocked(blk))
    u = cvar(t.total / t.med)
    print(f'{nm}: blocked {blk.sum()}, CVaR units {u:.3f} (delta {u - base_u:+.4f}, {u / base_u - 1:+.1%}), '
          f'USD {cvar(t.total):,.0f} ({cvar(t.total) / base_usd - 1:+.1%}), largest-cap {cvar(t.total / t.mx):.3f} vs {cvar(tb.total / tb.mx):.3f}')
tc = traders(c)
u = cvar(tc.total / tc.med)
print(f'c: CVaR units {u:.3f} (delta {u - base_u:+.4f}, {u / base_u - 1:+.1%}), USD {cvar(tc.total):,.0f} ({cvar(tc.total) / base_usd - 1:+.1%}), '
      f'mean net units {((tc.net - tb.net) / tb.med).mean():+.4f}, largest-cap {cvar(tc.total / tc.mx) / cvar(tb.total / tb.mx) - 1:+.1%}')
