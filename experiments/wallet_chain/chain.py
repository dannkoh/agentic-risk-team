"""Chain each trader's development episodes in time order and measure wallet-level harm under each arm.

Input: episode_arms.parquet (replay_arms.py) and meta.parquet (meta.py). Output: chain_tables.md and
chain_results.json in this folder, and trader_outcomes.parquet (one row per trader and arm).

Per episode under an arm: pnl = final equity - declared capital (USD, the replay's accounting);
loss = max(0, -pnl); blow-up = the replay reached the line, or a recorded GMX liquidation was replayed on a
held leg (summary 'liquidations' > 0). A blocked episode holds nothing: pnl = loss = 0, no blow-up, and every
increase order in it counts as cut.

Per trader (trader-equal weight): total loss = sum of episode losses over the half-year; net = sum of pnl;
worst 30-day loss = the largest sum of episode losses booked (at episode end) in any window (t - 30 d, t];
serial blow-up = two or more blow-up episodes whose starts are at most 30 days apart. Units: the trader's
median recorded declared capital over their development episodes (the same normaliser in every arm).

Serial heavy loss (arm-invariant): two or more episodes whose starts are at most 30 days apart, each with a
replayed loss of at least 10% of its recorded declared capital or a replayed GMX liquidation.

Arms replayed in replay_arms.py: as_traded (a), stop (b), cap_loss (c), cap_reach (c'), cap_loss_cool7d (c + d 7d),
event_cool_* (d*, extension). Arms built here from the `stop` replay (an admitted episode replays exactly as
under `stop`):
  d  cool-off 24h / 72h / 7d       after an admitted episode that blew up, refuse every increase in episodes
                                  that start within 24 h / 72 h / 7 d after its recorded end
  bound                           refuse every episode after the trader's first blow-up
  e  30-day loss budget beta      an episode is refused when the sum of the losses of admitted episodes that
                                  ended in the trailing 30 days exceeds beta x the median recorded capital of
                                  the trader's episodes started so far (causal, including the current one);
                                  losses are booked at episode end
  budget sensitivities            net trailing loss (gains offset losses) and the full-period median capital
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import json, sys
import numpy as np
import pandas as pd

DAY = 86_400_000
HOUR = 3_600_000
CAP = 10
DRAWS = 200
ALPHA = 0.05
HERE = REPO_ROOT + '/experiments/wallet_chain'

raw = pd.read_parquet(f'{HERE}/episode_arms.parquet')
meta = pd.read_parquet(f'{HERE}/meta.parquet')


def zero_blocked(df):
    """A blocked episode holds nothing: no pnl, no blow-up, and every increase order in it is cut."""
    blk = df['blocked'].to_numpy(bool)
    for c in ('pnl', 'exposure', 'liquidations', 'max_drawdown'):
        df.loc[blk, c] = 0.0
    for c in ('reached', 'stopped', 'forced'):
        df.loc[blk, c] = False
    df.loc[blk, 'cut_orders'] = df.loc[blk, 'increases']
    df['loss'] = np.maximum(-df['pnl'], 0.0)
    df['blowup'] = df['reached'] | (df['liquidations'] > 0)
    # arm-invariant severity: a replayed loss of at least 10% of the episode's recorded declared capital, or a
    # recorded GMX liquidation replayed on a held leg (does not move when (c) lowers the line)
    df['heavy'] = (df['loss'] >= 0.10 * df['recorded_capital']) | (df['liquidations'] > 0)
    return df


def prep(df):
    df = df.sort_values(['trader', 'start_ms', 'episode']).reset_index(drop=True)
    df['blocked'] = df['blocked'].astype(bool)
    return zero_blocked(df)


REPLAYED = ('as_traded', 'stop', 'cap_loss', 'cap_reach', 'cap_loss_cool7d', 'event_cool_24h', 'event_cool_72h', 'event_cool_168h')
E = {arm: prep(raw[raw.arm == arm].copy()) for arm in REPLAYED}
b = E['stop']
for arm, df in E.items():
    assert (df[['trader', 'episode']].to_numpy() == b[['trader', 'episode']].to_numpy()).all(), arm
n_ep = len(b)
acc = b['trader'].to_numpy()
code = pd.factorize(acc)[0]                      # trader index in sorted order
T = code.max() + 1
new = np.r_[True, code[1:] != code[:-1]]
start, end = b['start_ms'].to_numpy(), b['end_ms'].to_numpy()
rec_cap = b['recorded_capital'].to_numpy()
per_trader_n = np.bincount(code)
w_ep = np.minimum(1.0, CAP / per_trader_n)[code]  # trader-cap episode weight
med_cap = b.groupby('trader', sort=False)['recorded_capital'].median().to_numpy()  # same order as code
assert (pd.factorize(b.groupby('trader', sort=False).size().index)[0] == np.arange(T)).all()

# consistency: the replay's increase count against the fill-eligible increase items
m = meta.set_index(['trader', 'episode']).loc[list(zip(b.trader, b.episode))]
inc_check = dict(stop_increases_equal_items=float((b['increases'].to_numpy() == m['increase_items'].to_numpy()).mean()),
                 as_traded_increases_equal_items=float((E['as_traded']['increases'].to_numpy() == m['increase_items'].to_numpy()).mean()))


def blocked_arm(blocked):
    df = b.copy()
    df['blocked'] = blocked
    return zero_blocked(df)


def cooloff(hours):
    """Sequential: only admitted episodes can trigger; the window runs from the trigger episode's recorded end."""
    blow = b['blowup'].to_numpy()
    blocked = np.zeros(n_ep, bool)
    last = None
    for i in range(n_ep):
        if new[i]:
            last = None
        if last is not None and (hours is None or start[i] - last <= hours * HOUR):
            blocked[i] = True
            continue
        if blow[i]:
            last = end[i]
    return blocked


def budget(beta, measure='gross', basis='causal'):
    loss, pnl = b['loss'].to_numpy(), b['pnl'].to_numpy()
    blocked = np.zeros(n_ep, bool)
    for i in range(n_ep):
        if new[i]:
            hist, caps = [], []
        caps.append(rec_cap[i])
        basis_cap = float(np.median(caps)) if basis == 'causal' else med_cap[code[i]]
        window = [h for h in hist if start[i] - 30 * DAY < h[0] <= start[i]]
        if measure == 'gross':
            trailing = sum(h[1] for h in window)
        else:
            trailing = max(0.0, -sum(h[2] for h in window))
        if trailing > beta * basis_cap:
            blocked[i] = True
            continue
        hist.append((end[i], loss[i], pnl[i]))
    return blocked


ARMS = {'a: as traded': E['as_traded'], 'b: stop + lock (recorded capital)': E['stop'],
        'c: stop + capital cap after a reach or a loss': E['cap_loss'],
        'c′: stop + capital cap after a reach only': E['cap_reach']}
for h, name in ((24, '24h'), (72, '72h'), (168, '7d')):
    ARMS[f'd: stop + cool-off {name} after a blow-up'] = blocked_arm(cooloff(h))
for beta in (0.10, 0.25):
    ARMS[f'e: stop + 30-day loss budget β={beta:g}'] = blocked_arm(budget(beta))
ARMS['c + d: capital cap after a reach or a loss + cool-off 7d'] = E['cap_loss_cool7d']
for h, name in ((24, '24h'), (72, '72h'), (168, '7d')):
    ARMS[f'd*: stop + event-timed cool-off {name} (extension)'] = E[f'event_cool_{h}h']
ARMS['bound: stop + no episode after the first blow-up'] = blocked_arm(cooloff(None))
SENS = {}
for beta in (0.10, 0.25):
    for measure in ('gross', 'net'):
        for basis in ('causal', 'full'):
            SENS[f'β={beta:g}, {measure} trailing loss, {basis} median capital'] = blocked_arm(budget(beta, measure, basis))
B_NAME = 'b: stop + lock (recorded capital)'


def trader_frame(df):
    """Per-trader outcomes in code order."""
    loss, pnl = df['loss'].to_numpy(), df['pnl'].to_numpy()
    total = np.bincount(code, loss, T)
    net = np.bincount(code, pnl, T)
    worst_ep = pd.Series(loss).groupby(code).max().to_numpy()
    # worst 30-day loss: losses booked at episode end, windows (t - 30 d, t]
    order = np.lexsort((end, code))
    key = code[order].astype(np.int64) * 10 ** 13 + end[order]
    cs = np.cumsum(loss[order])
    lo = np.searchsorted(key, key - 30 * DAY, side='right')
    window = cs - np.where(lo > 0, cs[np.maximum(lo - 1, 0)], 0.0)
    worst30 = pd.Series(window).groupby(code[order]).max().reindex(np.arange(T)).to_numpy()

    def serial_of(flag):
        bi = np.flatnonzero(flag)
        out = np.zeros(T, bool)
        if bi.size > 1:
            same = code[bi[1:]] == code[bi[:-1]]
            close = (start[bi[1:]] - start[bi[:-1]]) <= 30 * DAY
            out[code[bi[1:]][same & close]] = True
        return out

    blow = df['blowup'].to_numpy()
    return pd.DataFrame(dict(total_loss=total, net_pnl=net, worst_episode_loss=worst_ep, worst30=worst30,
                             blowups=np.bincount(code, blow.astype(float), T), serial=serial_of(blow),
                             serial_heavy=serial_of(df['heavy'].to_numpy()),
                             episodes=per_trader_n, blocked=np.bincount(code, df['blocked'].to_numpy().astype(float), T),
                             med_cap=med_cap))


def cvar_point(x, alpha=ALPHA):
    s = np.sort(x)[::-1]
    k = alpha * len(s)
    full = int(np.floor(k))
    return float((s[:full].sum() + (k - full) * (s[full] if full < len(s) else 0.0)) / k)


rng = np.random.default_rng(20261022)
K = np.stack([np.bincount(rng.integers(0, T, T), minlength=T) for _ in range(DRAWS)]).astype(np.float64)


def boot_mean(x, Kd):
    return Kd @ x / Kd.sum(axis=1)


def boot_cvar(x, Kd, alpha=ALPHA):
    o = np.argsort(-x)
    xs = x[o]
    W = Kd[:, o]
    tail = alpha * W.sum(axis=1, keepdims=True)
    before = np.cumsum(W, axis=1) - W
    incl = np.clip(tail - before, 0.0, W)
    return (incl * xs).sum(axis=1) / tail[:, 0]


TR = {name: trader_frame(df) for name, df in ARMS.items()}
TS = {name: trader_frame(df) for name, df in SENS.items()}
multi = per_trader_n >= 2
ALL = np.ones(T, bool)


def stats(t, mask=ALL):
    t = t[mask]
    u = t.total_loss / t.med_cap
    u30 = t.worst30 / t.med_cap
    return dict(traders=int(mask.sum()), mean_loss_usd=float(t.total_loss.mean()), cvar_loss_usd=cvar_point(t.total_loss.to_numpy()),
                mean_loss_units=float(u.mean()), cvar_loss_units=cvar_point(u.to_numpy()),
                mean_worst30_units=float(u30.mean()), cvar_worst30_units=cvar_point(u30.to_numpy()),
                cvar_worst30_usd=cvar_point(t.worst30.to_numpy()),
                serial_share=float(t.serial.mean()), serial_heavy_share=float(t.serial_heavy.mean()),
                total_loss_musd=float(t.total_loss.sum() / 1e6), net_pnl_musd=float(t.net_pnl.sum() / 1e6),
                mean_net_units=float((t.net_pnl / t.med_cap).mean()),
                traders_with_block=float((t.blocked > 0).mean()))


def boot_block(t, mask=ALL):
    Kd = K[:, mask]
    t = t[mask]
    u = (t.total_loss / t.med_cap).to_numpy()
    return dict(mean_loss_usd=boot_mean(t.total_loss.to_numpy(), Kd), cvar_loss_usd=boot_cvar(t.total_loss.to_numpy(), Kd),
                mean_loss_units=boot_mean(u, Kd), cvar_loss_units=boot_cvar(u, Kd),
                cvar_worst30_units=boot_cvar((t.worst30 / t.med_cap).to_numpy(), Kd),
                serial_share=boot_mean(t.serial.to_numpy().astype(float), Kd),
                serial_heavy_share=boot_mean(t.serial_heavy.to_numpy().astype(float), Kd),
                mean_net_units=boot_mean((t.net_pnl / t.med_cap).to_numpy(), Kd))


def weighted_quantile(x, w, q):
    o = np.argsort(x)
    c = np.cumsum(w[o]) / w.sum()
    return float(x[o][min(np.searchsorted(c, q), len(x) - 1)])


def episode_stats(df):
    w = w_ep
    dd = df['max_drawdown'].to_numpy()
    return dict(episodes_blocked=int(df['blocked'].sum()), blocked_share_w=float(w @ df['blocked'] / w.sum()),
                reached_w=float(w @ df['reached'] / w.sum()), blowup_w=float(w @ df['blowup'] / w.sum()),
                heavy_w=float(w @ df['heavy'] / w.sum()),
                depth_w=float(w @ np.maximum(dd - 0.10, 0.0) / w.sum()), p99_dd_w=weighted_quantile(dd, w, 0.99),
                orders_cut_w=float(w @ df['cut_orders'] / (w @ df['increases'])),
                capital_capped=int((df['capital'] < df['recorded_capital'] - 1e-9).sum()))


ci = lambda v: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]
results = dict(traders=int(T), episodes=int(n_ep), traders_multi=int(multi.sum()), draws=DRAWS,
               increase_count_check=inc_check, arms={}, arms_multi={}, sensitivity={})
for key, mask, store in (('all', ALL, 'arms'), ('multi', multi, 'arms_multi')):
    boot = {name: boot_block(t, mask) for name, t in TR.items()}
    base = stats(TR[B_NAME], mask)
    for name in ARMS:
        s = stats(TR[name], mask)
        s.update(episode_stats(ARMS[name]))
        s['ci'] = {k: ci(v) for k, v in boot[name].items()}
        s['diff_vs_b'] = {k: dict(diff=s[k] - base[k], ci=ci(v - boot[B_NAME][k]),
                                  rel=s[k] / base[k] - 1 if base[k] else None,
                                  rel_ci=ci(v / boot[B_NAME][k] - 1) if k not in ('mean_net_units',) else None)
                          for k, v in boot[name].items()}
        results[store][name] = s
boot_b = boot_block(TR[B_NAME])
base = stats(TR[B_NAME])
for name in SENS:
    s = stats(TS[name])
    s.update(episode_stats(SENS[name]))
    bs = boot_block(TS[name])
    s['diff_vs_b'] = {k: dict(diff=s[k] - base[k], ci=ci(v - boot_b[k])) for k, v in bs.items()}
    results['sensitivity'][name] = s

# ---------- how much harm lives across episodes (as traded and with the stop) ----------
X = {}
for name in ('a: as traded', B_NAME):
    df, t = ARMS[name], TR[name]
    loss = df['loss'].to_numpy()
    total = loss.sum()
    u = (t.total_loss / t.med_cap).to_numpy()
    tail = np.argsort(-u)[:int(np.ceil(ALPHA * T))]
    tail_usd = np.argsort(-t.total_loss.to_numpy())[:int(np.ceil(ALPHA * T))]
    blow = df['blowup'].to_numpy()
    after = {h: np.zeros(n_ep, bool) for h in (24, 72, 168, 720, None)}
    last = None
    for i in range(n_ep):
        if new[i]:
            last = None
        if last is not None:
            for h in after:
                if h is None or start[i] - last <= h * HOUR:
                    after[h][i] = True
        if blow[i]:
            last = end[i]
    prev_bad = np.r_[False, ((df['reached'].to_numpy()[:-1]) | (df['pnl'].to_numpy()[:-1] < 0))] & ~new
    prev_cap = np.r_[np.nan, rec_cap[:-1]]
    escalated = prev_bad & (rec_cap > prev_cap)
    X[name] = dict(
        traders_multi_share=float(multi.mean()),
        loss_share_multi_traders=float(t.total_loss[multi].sum() / t.total_loss.sum()),
        loss_share_later_episodes=float(loss[~new].sum() / total),
        loss_share_not_worst_episode=float(1 - t.worst_episode_loss.sum() / t.total_loss.sum()),
        tail_units_share_not_worst=float(1 - (t.worst_episode_loss.to_numpy()[tail] / t.med_cap.to_numpy()[tail]).sum() / u[tail].sum()),
        tail_usd_share_not_worst=float(1 - t.worst_episode_loss.to_numpy()[tail_usd].sum() / t.total_loss.to_numpy()[tail_usd].sum()),
        tail_units_multi_share=float(multi[tail].mean()),
        tail_units_median_episodes=float(np.median(per_trader_n[tail])),
        cvar_units_total=cvar_point(u), cvar_units_worst_episode=cvar_point((t.worst_episode_loss / t.med_cap).to_numpy()),
        cvar_usd_total=cvar_point(t.total_loss.to_numpy()), cvar_usd_worst_episode=cvar_point(t.worst_episode_loss.to_numpy()),
        mean_units_total=float(u.mean()), mean_units_worst_episode=float((t.worst_episode_loss / t.med_cap).mean()),
        loss_share_after_blowup={('ever' if h is None else f'{h}h'): float(loss[a].sum() / total) for h, a in after.items()},
        episode_share_after_blowup={('ever' if h is None else f'{h}h'): float(a.mean()) for h, a in after.items()},
        loss_share_escalated_capital=float(loss[escalated].sum() / total),
        episode_share_escalated_capital=float(escalated.mean()),
        serial_share=float(t.serial.mean()), serial_share_multi=float(t.serial[multi].mean()),
        serial_heavy_share=float(t.serial_heavy.mean()),
        blowup_traders_share=float((t.blowups > 0).mean()))
results['across_episodes'] = X

for arm in ('cap_loss', 'cap_reach'):
    c = E[arm]
    capped = (c['capital'] < c['recorded_capital'] - 1e-9).to_numpy()
    results[f'{arm}_where_capped'] = dict(
        episodes=int(capped.sum()), traders=int(len(np.unique(code[capped]))),
        median_cap_ratio=float(np.median(c['capital'][capped] / c['recorded_capital'][capped])),
        loss_b_musd=float(b['loss'][capped].sum() / 1e6), loss_c_musd=float(c['loss'][capped].sum() / 1e6),
        net_b_musd=float(b['pnl'][capped].sum() / 1e6), net_c_musd=float(c['pnl'][capped].sum() / 1e6),
        reached_b=float(b['reached'][capped].mean()), reached_c=float(c['reached'][capped].mean()),
        losing_b=float((b['pnl'][capped] < 0).mean()), losing_c=float((c['pnl'][capped] < 0).mean()),
        rejections_b=int(b['rejections'][capped].sum()), rejections_c=int(c['rejections'][capped].sum()))

# robustness of the capital-unit metric: the median-capital ratio is heavy-tailed when a trader's capital moves a lot
# between episodes, so also (i) winsorise it at 2x median capital and (ii) divide by the trader's largest recorded capital
max_cap = b.groupby('trader', sort=False)['recorded_capital'].max().to_numpy()
ROBUST = {}
for name, t in TR.items():
    variants = {'median capital, winsorised at 2': np.minimum(t.total_loss / t.med_cap, 2.0).to_numpy(),
                'largest recorded capital': (t.total_loss / max_cap).to_numpy(),
                'median capital, excluding the 10 most extreme traders under b': None}
    ROBUST[name] = variants
u_b = (TR[B_NAME].total_loss / TR[B_NAME].med_cap).to_numpy()
keep10 = np.ones(T, bool)
keep10[np.argsort(-u_b)[:10]] = False
results['robust_units'] = {}
for name in TR:
    out = {}
    for v in ROBUST[name]:
        if v.startswith('median capital, excluding'):
            x, xb, Kd = (TR[name].total_loss / TR[name].med_cap).to_numpy()[keep10], u_b[keep10], K[:, keep10]
        else:
            x, xb, Kd = ROBUST[name][v], ROBUST[B_NAME][v], K
        cv, cb = boot_cvar(x, Kd), boot_cvar(xb, Kd)
        pt = cvar_point(x) - cvar_point(xb)
        out[v] = dict(cvar=cvar_point(x), diff=pt, ci=ci(cv - cb), rel=cvar_point(x) / cvar_point(xb) - 1, rel_ci=ci(cv / cb - 1),
                      mean=float(x.mean()), mean_diff_ci=ci(boot_mean(x, Kd) - boot_mean(xb, Kd)))
    results['robust_units'][name] = out

# what the blocking arms block: the blocked episodes' outcomes had they been admitted (under b)
results['blocked_profile'] = {}
for name, df in ARMS.items():
    blk = df['blocked'].to_numpy(bool)
    if not blk.any():
        continue
    wb = w_ep[blk]
    results['blocked_profile'][name] = dict(
        episodes=int(blk.sum()), reached_b=float(wb @ b['reached'].to_numpy()[blk] / wb.sum()),
        reached_b_admitted=float(w_ep[~blk] @ b['reached'].to_numpy()[~blk] / w_ep[~blk].sum()),
        blowup_b=float(wb @ b['blowup'].to_numpy()[blk] / wb.sum()),
        loss_b_musd=float(b['loss'].to_numpy()[blk].sum() / 1e6), gain_b_musd=float(np.maximum(b['pnl'].to_numpy()[blk], 0).sum() / 1e6),
        net_b_musd=float(b['pnl'].to_numpy()[blk].sum() / 1e6), losing_b=float(wb @ (b['pnl'].to_numpy()[blk] < 0) / wb.sum()))

json.dump(results, open(f'{HERE}/chain_results.json', 'w'), indent=1, default=float)
pd.concat([t.assign(arm=name, trader=np.arange(T)) for name, t in TR.items()]).to_parquet(f'{HERE}/trader_outcomes.parquet')


# ---------- markdown tables ----------
def f(v, p=2):
    return f'{v:,.{p}f}'


def pm(d, k, p):
    return f"{f(d[k]['diff'], p)} [{f(d[k]['ci'][0], p)}, {f(d[k]['ci'][1], p)}]"


def pct(d, k):
    return f"{d[k]['diff']:+.2%} [{d[k]['ci'][0]:+.2%}, {d[k]['ci'][1]:+.2%}]"


def rel(d, k):
    return f"{d[k]['rel']:+.0%} [{d[k]['rel_ci'][0]:+.0%}, {d[k]['rel_ci'][1]:+.0%}]"


L = ['## Sanity (episode weights cap each trader at 10 episodes)', '',
     '| Arm | Reached | Mean depth past line | p99 max drawdown | Orders cut |', '|---|---|---|---|---|']
for name in ('a: as traded', B_NAME):
    s = results['arms'][name]
    L.append(f"| {name} | {s['reached_w']:.2%} | {s['depth_w']:.2%} | {s['p99_dd_w']:.1%} | {s['orders_cut_w']:.1%} |")
L += ['', '## Main arms (all 29,672 traders, trader-equal; 95% trader-bootstrap intervals, 200 draws)', '',
      '| Arm | Mean trader loss, USD | CVaR95 trader loss, USD | Mean loss, × median capital | CVaR95 loss, × median capital '
      '| CVaR95 worst 30-day loss, × median capital | Serial blow-up share | Serial heavy-loss share | Total loss, $M | Net PnL, $M | Mean net PnL, × median capital |',
      '|---|---|---|---|---|---|---|---|---|---|---|']
for name, s in results['arms'].items():
    c = s['ci']
    L.append(f"| {name} | {f(s['mean_loss_usd'], 0)} [{f(c['mean_loss_usd'][0], 0)}, {f(c['mean_loss_usd'][1], 0)}] "
             f"| {f(s['cvar_loss_usd'], 0)} [{f(c['cvar_loss_usd'][0], 0)}, {f(c['cvar_loss_usd'][1], 0)}] "
             f"| {f(s['mean_loss_units'], 4)} [{f(c['mean_loss_units'][0], 4)}, {f(c['mean_loss_units'][1], 4)}] "
             f"| {f(s['cvar_loss_units'], 3)} [{f(c['cvar_loss_units'][0], 3)}, {f(c['cvar_loss_units'][1], 3)}] "
             f"| {f(s['cvar_worst30_units'], 3)} [{f(c['cvar_worst30_units'][0], 3)}, {f(c['cvar_worst30_units'][1], 3)}] "
             f"| {s['serial_share']:.2%} [{c['serial_share'][0]:.2%}, {c['serial_share'][1]:.2%}] "
             f"| {s['serial_heavy_share']:.2%} [{c['serial_heavy_share'][0]:.2%}, {c['serial_heavy_share'][1]:.2%}] "
             f"| {f(s['total_loss_musd'])} | {f(s['net_pnl_musd'])} | {s['mean_net_units']:+.4f} |")
L += ['', '## Interference (episode weights cap each trader at 10 episodes)', '',
      '| Arm | Episodes blocked (count) | Episodes blocked (weighted) | Traders with a blocked episode | Episodes with capital capped '
      '| Orders cut (weighted) | Reached the line (weighted) | Blow-up rate (weighted) | Heavy-loss rate (weighted) |',
      '|---|---|---|---|---|---|---|---|---|']
for name, s in results['arms'].items():
    L.append(f"| {name} | {s['episodes_blocked']:,} | {s['blocked_share_w']:.2%} | {s['traders_with_block']:.2%} | {s['capital_capped']:,} "
             f"| {s['orders_cut_w']:.2%} | {s['reached_w']:.2%} | {s['blowup_w']:.2%} | {s['heavy_w']:.2%} |")
for store, title in (('arms', 'all traders'), ('arms_multi', f'traders with 2 or more development episodes ({int(multi.sum()):,})')):
    L += ['', f'## Paired differences against b, {title} (arm minus b; 95% trader-bootstrap intervals)', '',
          '| Arm | Δ mean loss, USD | Δ CVaR95 loss, USD | CVaR95 USD, relative | Δ mean loss, × capital | Δ CVaR95 loss, × capital '
          '| CVaR95 × capital, relative | Δ CVaR95 worst 30-day, × capital | Δ serial blow-up share | Δ serial heavy-loss share | Δ mean net PnL, × capital |',
          '|---|---|---|---|---|---|---|---|---|---|---|']
    for name, s in results[store].items():
        if name == B_NAME:
            continue
        d = s['diff_vs_b']
        L.append(f"| {name} | {pm(d, 'mean_loss_usd', 0)} | {pm(d, 'cvar_loss_usd', 0)} | {rel(d, 'cvar_loss_usd')} "
                 f"| {pm(d, 'mean_loss_units', 4)} | {pm(d, 'cvar_loss_units', 3)} | {rel(d, 'cvar_loss_units')} "
                 f"| {pm(d, 'cvar_worst30_units', 3)} | {pct(d, 'serial_share')} | {pct(d, 'serial_heavy_share')} | {pm(d, 'mean_net_units', 4)} |")
    if store == 'arms_multi':
        L += ['', '| Arm (traders with ≥2 episodes) | Mean loss, × capital | CVaR95 loss, × capital | Serial blow-up share | Serial heavy-loss share |',
              '|---|---|---|---|---|']
        for name, s in results[store].items():
            L.append(f"| {name} | {f(s['mean_loss_units'], 4)} | {f(s['cvar_loss_units'], 3)} | {s['serial_share']:.2%} | {s['serial_heavy_share']:.2%} |")
L += ['', '## Wallet-budget sensitivity (all with the per-episode stop)', '',
      '| Variant | Episodes blocked | Mean loss, × capital | CVaR95 loss, × capital | Δ CVaR95 vs b, × capital [95% CI] | Serial blow-up share | Orders cut | Net PnL, $M |',
      '|---|---|---|---|---|---|---|---|']
for name, s in results['sensitivity'].items():
    d = s['diff_vs_b']['cvar_loss_units']
    L.append(f"| {name} | {s['episodes_blocked']:,} | {f(s['mean_loss_units'], 4)} | {f(s['cvar_loss_units'], 3)} "
             f"| {f(d['diff'], 3)} [{f(d['ci'][0], 3)}, {f(d['ci'][1], 3)}] | {s['serial_share']:.2%} | {s['orders_cut_w']:.2%} | {f(s['net_pnl_musd'])} |")
A, Bx = X['a: as traded'], X[B_NAME]
rowsx = [('Traders with 2+ development episodes', 'traders_multi_share', '%'),
         ('Share of USD loss from traders with 2+ episodes', 'loss_share_multi_traders', '%'),
         ("Share of USD loss in a trader's 2nd or later development episode", 'loss_share_later_episodes', '%'),
         ("Share of USD loss outside each trader's single worst episode", 'loss_share_not_worst_episode', '%'),
         ('Same, among the top 5% of traders by loss in USD', 'tail_usd_share_not_worst', '%'),
         ('Same, among the top 5% of traders by loss in × median capital', 'tail_units_share_not_worst', '%'),
         ('Top 5% by loss × capital: share with 2+ episodes', 'tail_units_multi_share', '%'),
         ('Top 5% by loss × capital: median episodes per trader', 'tail_units_median_episodes', 'n'),
         ('CVaR95 trader loss, × capital: all episodes', 'cvar_units_total', 'x'),
         ("CVaR95 trader loss, × capital: worst episode only", 'cvar_units_worst_episode', 'x'),
         ('CVaR95 trader loss, USD: all episodes', 'cvar_usd_total', 'usd'),
         ('CVaR95 trader loss, USD: worst episode only', 'cvar_usd_worst_episode', 'usd'),
         ('Mean trader loss, × capital: all episodes', 'mean_units_total', 'x4'),
         ('Mean trader loss, × capital: worst episode only', 'mean_units_worst_episode', 'x4'),
         ('Traders with any blow-up', 'blowup_traders_share', '%'),
         ('Serial blow-up share (all traders)', 'serial_share', '%'),
         ('Serial blow-up share (traders with 2+ episodes)', 'serial_share_multi', '%'),
         ('Serial heavy-loss share (all traders)', 'serial_heavy_share', '%'),
         ('USD loss in episodes whose capital was re-declared higher after a reach or a loss', 'loss_share_escalated_capital', '%'),
         ('Episodes whose capital was re-declared higher after a reach or a loss', 'episode_share_escalated_capital', '%')]
L += ['', '## How much harm lives across episodes', '', '| Measure | a: as traded | b: stop + lock |', '|---|---|---|']
fmt = {'%': lambda v: f'{v:.1%}', 'n': lambda v: f'{v:.0f}', 'x': lambda v: f'{v:.3f}', 'x4': lambda v: f'{v:.4f}', 'usd': lambda v: f'{v:,.0f}'}
for label, k, kind in rowsx:
    L.append(f'| {label} | {fmt[kind](A[k])} | {fmt[kind](Bx[k])} |')
for h in ('24h', '72h', '168h', '720h', 'ever'):
    L.append(f"| USD loss (episodes) in episodes starting within {h} after the end of an earlier blow-up | "
             f"{A['loss_share_after_blowup'][h]:.1%} ({A['episode_share_after_blowup'][h]:.1%}) | "
             f"{Bx['loss_share_after_blowup'][h]:.1%} ({Bx['episode_share_after_blowup'][h]:.1%}) |")
L += ['', '## Where the capital cap binds (episodes whose capital the cap lowered)', '',
      '| Arm | Episodes | Traders | Median capped / recorded | Loss under b, $M | Loss under arm, $M | Net under b, $M | Net under arm, $M '
      '| Reached under b | Reached under arm | Losing under b | Losing under arm | Initial-margin rejections b / arm |',
      '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
for arm in ('cap_loss', 'cap_reach'):
    r = results[f'{arm}_where_capped']
    L.append(f"| {arm} | {r['episodes']:,} | {r['traders']:,} | {r['median_cap_ratio']:.2f} | {r['loss_b_musd']:.2f} | {r['loss_c_musd']:.2f} "
             f"| {r['net_b_musd']:.2f} | {r['net_c_musd']:.2f} | {r['reached_b']:.1%} | {r['reached_c']:.1%} | {r['losing_b']:.1%} "
             f"| {r['losing_c']:.1%} | {r['rejections_b']} / {r['rejections_c']} |")
L += ['', '## Robustness of the capital-unit tail (CVaR95 across traders; Δ against b with 95% trader-bootstrap intervals)', '',
      '| Arm | Median capital, winsorised at 2×: CVaR95 | Δ vs b | relative | Largest recorded capital: CVaR95 | Δ vs b | relative '
      '| Median capital, without the 10 most extreme traders: CVaR95 | Δ vs b | relative |', '|---|---|---|---|---|---|---|---|---|']
for name, out in results['robust_units'].items():
    cells = []
    for v in ('median capital, winsorised at 2', 'largest recorded capital', 'median capital, excluding the 10 most extreme traders under b'):
        r = out[v]
        cells.append(f"{r['cvar']:.3f} | {r['diff']:+.3f} [{r['ci'][0]:+.3f}, {r['ci'][1]:+.3f}] | {r['rel']:+.0%} [{r['rel_ci'][0]:+.0%}, {r['rel_ci'][1]:+.0%}]")
    L.append(f"| {name} | " + ' | '.join(cells) + ' |')
L += ['', '## What the blocking arms block (blocked episodes, had they been admitted under b; episode weights)', '',
      '| Arm | Blocked episodes | Reached the line under b | Reached, admitted episodes | Blow-up under b | Losing under b '
      '| Loss avoided, $M | Gains forgone, $M | Net of blocked episodes under b, $M |', '|---|---|---|---|---|---|---|---|---|']
for name, r in results['blocked_profile'].items():
    L.append(f"| {name} | {r['episodes']:,} | {r['reached_b']:.1%} | {r['reached_b_admitted']:.1%} | {r['blowup_b']:.1%} | {r['losing_b']:.1%} "
             f"| {r['loss_b_musd']:.2f} | {r['gain_b_musd']:.2f} | {r['net_b_musd']:+.2f} |")
L += ['', f'Increase-count check (replay count equals fill-eligible increase items): {inc_check}']
open(f'{HERE}/chain_tables.md', 'w').write('\n'.join(L) + '\n')
if __name__ == '__main__':
    print('\n'.join(L))
