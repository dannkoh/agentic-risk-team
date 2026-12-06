"""The learned-policy agent inside the simulated-liquidation engine (fixed engine, LIQ_FIXES='AB').

Development period only; replays only the test quarter (episodes starting and ending 2024-10-01 .. 2025-01-01). The
hazard models were fitted on decisions of episodes starting 2024-07-01 .. 2024-09-30.

What is here
------------
* ``Scorers``: three scores of a candidate (grid-sized) order, all computed from the leg's state after the order at
  the open of the decision minute:
    G1 'hgb'   - the students' hazard model, HistGradientBoosting on arithmetic + state + trader trait (A+S+T), y24;
    G2 'lrA'   - the arithmetic-only logistic regression (set A, 14 columns), y24;
    G3 'arith' - the fit-free zero-drift first-passage probability 2 Phi(-dist / sigma_day) (24 h), used as log p
                 without the 1e-6 floor of the stored p_arith (same ranking, no ties).
  Features are built exactly as liquidation_hazard/build_rows.py builds them (same EWMA sigma, holding-cost rate, trait
  table); ``fast_transform`` reproduces hazard_model.transform column for column and the logistic is evaluated with
  the stored standardization (checked against HazardModel.predict in thresholds.py).
* ``EpisodeInfo``: per-item quantities that do not depend on the policy (order kind, hour, weekday, adds so far as
  recorded, leg opening time as recorded, legs in the decision, fee rate, holding-cost rate, sigma, trait row).
* ``gate(scorer, name, thr)``: a size hook: score the order at tenths 1.0 .. 0.1 and keep the largest tenth whose
  score <= thr (refuse if none). Scores are cached per episode on the exact leg/account state, so arms that have not
  diverged from each other reuse the same model call.
* ``probe``: an always-admit size hook used for R0 that records every order's f = 1 features, scores and the leg
  lifetime it went into (for the as-traded sanity check and the oracle's labels).
* ``oracle(...)`` / ``chance``: the ceiling and the random control.
"""
import os
import sys
import zlib

import numpy as np
import pandas as pd
from scipy.special import expit, logit
from scipy.stats import norm

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE_DIR = os.path.join(os.path.dirname(HERE), 'liquidation_engine')
HAZ_DIR = os.path.join(os.path.dirname(HERE), 'liquidation_hazard')
HAZ_WORK = os.environ.get('HZ_WORK', f'{HAZ_DIR}/work')
os.environ.setdefault('LIQ_FIXES', 'AB')
for p in (ENGINE_DIR, HAZ_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)
import sim_engine_fixed as se                                                    # noqa: E402  (read-only; the verifier's fixed engine)
from hazard_model import HazardModel, SETS, TRAIT_RAW                            # noqa: E402  (read-only)

assert se.FIX_REFUSED and se.FIX_RELFRAC, 'the fixed engine must run with LIQ_FIXES=AB'
GRID = se.GRID                       # tenths 1.0 .. 0.0
TENTHS = GRID[:-1]                   # 1.0 .. 0.1 (0 is always admissible)
MINUTE, HOUR, DAY = 60_000, 3_600_000, 86_400_000
SPLIT = int(pd.Timestamp(os.environ.get('POL_SPLIT', '2024-10-01'), tz='UTC').timestamp() * 1000)   # replays cover episodes from here
HALF_LIFE_MIN, HORIZON_MIN = 60, 1440
V1_FEE, V2_FEE, V1_LIQ_USD = 0.001, 0.0007, 5.0
WORK = os.environ.get('POL_WORK', f'{HERE}/work')


# ---------- process-wide context ----------

def ewma_sigma(prices):
    """build_rows.ewma_sigma: EWMA volatility of minute log close returns, 60-minute half-life; [i] uses closes up to i."""
    lr = np.vstack([np.zeros((1, 2)), np.diff(np.log(prices.closes), axis=0)])
    lam = 0.5 ** (1.0 / HALF_LIFE_MIN)
    var = np.empty_like(lr)
    var[0] = (lr[1:HALF_LIFE_MIN + 1] ** 2).mean(axis=0)
    for i in range(1, len(lr)):
        var[i] = lam * var[i - 1] + (1 - lam) * lr[i] ** 2
    return np.sqrt(var)


class PolicyContext:
    def __init__(self):
        self.c = se.ctx()
        self.sigma = ewma_sigma(self.c.P)
        tr = pd.read_parquet(f'{HAZ_WORK}/episode_traits.parquet')
        self.traits = {(a, int(e)): {k: float(v) for k, v in zip(TRAIT_RAW, vals)}
                       for a, e, *vals in tr[['account', 'episode'] + TRAIT_RAW].itertuples(index=False)}
        self.trait_end = dict(zip(zip(tr.account, tr.episode.astype(int)), tr.start_ms))
        self.hm = HazardModel()
        self.scorers = Scorers(self.hm)


_PC = None


def pctx():
    global _PC
    if _PC is None:
        _PC = PolicyContext()
    return _PC


# ---------- feature transform (hazard_model.transform on arrays) ----------

def _log(x, lo=1e-4):
    return np.log(np.clip(np.asarray(x, float), lo, None))


def fast_transform(d):
    """d: dict of raw arrays (same length) -> 2D array with the A+S+T model columns in SETS order."""
    out = {}
    out['log_C'] = _log(d['C'], 1e-6)
    out['log_S'] = _log(d['S'], 1e-6)
    out['log_lev'] = _log(d['lev'])
    out['buffer'] = np.clip(d['buffer'], -5, 20)
    out['log_rem_S'] = _log(d['rem_S'])
    out['log_dist'] = _log(d['dist'])
    out['log_sigma_day'] = _log(d['sigma_day'], 1e-5)
    out['log_dist_sigma'] = _log(d['dist_sigma'], 1e-3)
    out['logit_p_arith'] = logit(np.clip(d['p_arith'], 1e-6, 1 - 1e-6))
    out['fee_rate'] = np.clip(d['fee_rate'], 0, 0.02)
    out['fee_close_rate'] = d['fee_close_rate']
    out['hold_rate_day'] = d['hold_rate_day']
    out['log_notional'] = _log(d['order_notional'], 1e-6)
    out['order_vs_S'] = np.clip(d['order_vs_S'], 0, 1)
    for c in ['asset_eth', 'side_long', 'protocol_v1', 'order_kind', 'volatile_collateral', 'hour', 'weekday', 'open_legs',
              'leg_share_acct', 'is_add', 'legs_in_decision']:
        out[c] = d[c]
    out['log_acct_coll'] = _log(d['acct_coll'], 1e-6)
    out['unreal_ret'] = np.clip(d['unreal_ret'], -1, 1)
    out['log1p_adds_so_far'] = np.log1p(np.clip(d['adds_so_far'], 0, None))
    out['log1p_hours_in_episode'] = np.log1p(np.clip(d['hours_in_episode'], 0, None))
    out['log1p_hours_leg_open'] = np.log1p(np.clip(d['hours_leg_open'], 0, None))
    out['log1p_t_n_prev'] = np.log1p(np.clip(d['t_n_prev'], 0, None))
    for c in ['t_share_liq', 't_share_half', 't_share_adds_losing', 't_adds_per_episode', 't_eps_per_week']:
        out[c] = d[c]
    out['log_t_med_lev'] = _log(d['t_med_lev'])
    out['log_t_med_posted'] = _log(d['t_med_posted'], 1e-6)
    out['log1p_t_hours_since_prev'] = np.log1p(np.clip(d['t_hours_since_prev'], 0, None))
    n = len(np.atleast_1d(d['S']))
    X = np.column_stack([np.broadcast_to(np.asarray(out[c], float), (n,)) for c in SETS['A+S+T']])
    X[~np.isfinite(X)] = np.nan
    return X


class Scorers:
    """G1 (HGB A+S+T), G2 (logistic on set A), G3 (raw first-passage probability) on a feature matrix."""
    COLS_A = [SETS['A+S+T'].index(c) for c in SETS['A']]

    def __init__(self, hm):
        self.hgb = hm.bundle['models'][('y24', 'A+S+T', 'hgb')]
        lr = hm.bundle['models'][('y24', 'A', 'logistic')]
        assert lr['cols'] == SETS['A']
        self.lr, self.prep = lr['model'], lr['prep']
        self.calls = 0

    def g1(self, X, raw):
        self.calls += 1
        return self.hgb.predict_proba(X)[:, 1]

    def g2(self, X, raw):
        blocks = []
        for j, c in zip(self.COLS_A, SETS['A']):
            p = self.prep[c]
            z = (np.clip(X[:, j], p['lo'], p['hi']) - p['mu']) / p['sd']
            if p['missing']:
                blocks.append(np.isnan(z).astype(float))
            blocks.append(np.nan_to_num(z))
        D = np.column_stack(blocks)
        return expit(D @ self.lr.coef_[0] + self.lr.intercept_[0])

    def g3(self, X, raw):
        """log of the zero-drift first-passage probability 2 Phi(-dist / sigma_day), unfloored (monotone in p)."""
        ds = np.asarray(raw['dist_sigma'], float)
        lp = np.minimum(np.log(2.0) + norm.logsf(ds), 0.0)
        return np.where(np.asarray(raw['dist'], float) <= 0, 0.0, lp)


def arithmetic_arrays(S, coll, C, E, P, side, v1, sigma_min, order_notional, fee_rate, hold_rate_day):
    """hazard_model.arithmetic, vectorised over candidate fractions."""
    fee_close_rate = V1_FEE if v1 else V2_FEE
    fee_close = fee_close_rate * S
    pnl = side * S * (P / E - 1)
    remaining = coll + pnl - fee_close
    thr = np.full_like(S, V1_LIQ_USD) if v1 else np.maximum(0.005 * S, 1.0)
    with np.errstate(divide='ignore', invalid='ignore'):
        P_liq = E * (1 - side * (coll - fee_close - thr) / S)
        dist = side * (P - P_liq) / P
        sig_day = sigma_min * np.sqrt(HORIZON_MIN)
        p = np.where(dist <= 0, 1.0, 2 * norm.cdf(-np.maximum(dist, 0) / sig_day))
        return dict(C=np.full_like(S, C), S=S, coll=coll, lev=S / C, buffer=remaining / C, rem_S=remaining / S, dist=dist,
                    sigma_day=np.full_like(S, sig_day), dist_sigma=dist / sig_day, p_arith=np.maximum(p, 1e-6),
                    fee_rate=np.full_like(S, fee_rate), fee_close_rate=np.full_like(S, fee_close_rate),
                    hold_rate_day=np.full_like(S, hold_rate_day), order_notional=order_notional, order_vs_S=order_notional / S)


# ---------- per-episode, policy-independent quantities ----------

class EpisodeInfo:
    def __init__(self, episode, rows, pc):
        self.episode = episode
        P, cal = pc.c.P, pc.c.cal
        self.trait = pc.traits.get((episode['account'], int(episode['episode'])), {k: np.nan for k in TRAIT_RAW})
        rows = sorted(rows, key=lambda r: r['item'])
        self.t_ep_start = rows[0]['t_dec'] if rows else episode['start_ms']
        first_src, n_inc = {}, {}
        legs_at = {}
        for r in rows:
            if r['kind'] == 'increase':
                legs_at.setdefault(r['t_dec'], set()).add(r['leg_id'])
        self.item = {}
        for r in rows:
            lid = r['leg_id']
            first_src.setdefault(lid, r['t_src'])
            if r['kind'] != 'increase':
                continue
            t = int(r['t_dec'])
            kg = (t - P.first_ms) // MINUTE
            a = se.ASSETS[r['asset']]
            v1 = r['protocol'] == 'v1'
            if v1:
                curve = cal.v1.get(r['token'])
                hold = (np.interp(t, *curve) - np.interp(t - DAY, *curve)) / 1e6 if curve is not None else 0.0
            else:
                cum = cal.v2.get(f"{lid.split(':')[2]}|{int(r['side'])}")
                hold = (np.interp(t, cal.grid, cum) - np.interp(t - DAY, cal.grid, cum)) if cum is not None else 0.0
            fee = r['fees'] if np.isfinite(r['fees']) else 0.0
            tt = pd.Timestamp(t, unit='ms', tz='UTC')
            self.item[r['item']] = dict(
                t=t, a=a, side=int(r['side']), v1=v1, sigma_min=float(pc.sigma[max(kg - 1, 0), a]), hold=float(hold),
                fee_rate=fee / r['notional'] if r['notional'] else np.nan, adds_so_far=float(n_inc.get(lid, 0)),
                t_leg_open=first_src[lid], legs_in_decision=float(len(legs_at[r['t_dec']])),
                order_kind=2.0 if v1 else (1.0 if r['order_type'] == 3 else 0.0), hour=float(tt.hour), weekday=float(tt.weekday()),
                asset_eth=float(r['asset'] == 'ETH'), side_long=float(r['side'] > 0), protocol_v1=float(v1),
                volatile_collateral=float(r['under'] != 'USD'))
            n_inc[lid] = n_inc.get(lid, 0) + 1


def candidate_state(replay, r, k, t, notional, ei, tenths=TENTHS):
    """Raw features of the leg after the order at each candidate tenth, and a key identifying the state.
    Returns None when the order is not gated (carry-in, unsimulable, non-positive size delta)."""
    info = replay.recs[r['_item']]
    if info['carry_in'] or not info['simulable'] or info['dS'] <= 0:
        return None
    it = ei.item[r['_item']]
    L = replay.current_leg(info['leg_id'])
    held = L is not None and L['S'] > 0
    a, side = it['a'], it['side']
    P = replay.opens[k, a]
    dS = info['dS']
    feerate = V1_FEE if it['v1'] else V2_FEE
    p = info['p_exec']
    if not (np.isfinite(p) and abs(p / P - 1) <= se.EXEC_TOL):
        p = P
    f = np.asarray(tenths, float)
    oc, top = info['order_coll'], info['topup']
    st = info['st']
    if held:
        cv0, acc, _, _ = replay.leg_view(L, k)
        cv = cv0 - acc - min(info['withdraw'], max(cv0 - acc, 0.0))
        S_held, E_held = L['S'], L['E']
        S = S_held + f * dS
        E = S / (S_held / E_held + f * dS / p)
        coll = cv + oc + top - feerate * f * dS
        exact1 = L['exact'] and abs(info['pre_size'] - L['S']) <= 1e-6 * max(L['S'], 1.0)
        C = max(L['win'], 0.0) + oc + top
        unreal = side * (P / E_held - 1)
        key_leg = (round(S_held, 6), round(cv, 6), round(E_held, 8), bool(exact1), round(L['win'], 6))
    else:
        S_held = 0.0
        S = f * dS
        E = np.full_like(f, p)
        coll = oc + top - feerate * f * dS
        exact1 = bool(info['first'] or info['pre_size'] <= 0)
        C = oc + top
        unreal = 0.0
        key_leg = (bool(exact1),)
    if exact1 and f[0] >= 1 and np.isfinite(st.get('S', np.nan)) and st['S'] > 0:   # f = 1 on an as-recorded leg: the record's own post state
        S, E, coll = S.copy(), E.copy(), coll.copy()
        S[0], E[0], coll[0] = st['S'], st['E'], st['coll']
    C = max(C, 1e-6)
    others = 0.0
    n_open = 0
    for key, M in replay.book.items():
        if M['S'] > 0 and (L is None or M is not L):
            others += replay._coll_val(M, k)
            n_open += 1
    acct = others + np.maximum(coll, 0.0)
    order_notional = f * notional
    raw = arithmetic_arrays(S, coll, C, E, P, side, it['v1'], it['sigma_min'], order_notional, it['fee_rate'], it['hold'])
    raw.update(asset_eth=it['asset_eth'], side_long=it['side_long'], protocol_v1=it['protocol_v1'], order_kind=it['order_kind'],
               volatile_collateral=it['volatile_collateral'], hour=it['hour'], weekday=it['weekday'],
               open_legs=float(max(n_open + 1, 1)), acct_coll=acct, leg_share_acct=coll / np.maximum(acct, coll),
               is_add=float(held), unreal_ret=unreal, adds_so_far=it['adds_so_far'],
               hours_in_episode=(t - ei.t_ep_start) / HOUR, hours_leg_open=((t - it['t_leg_open']) / HOUR) if held else 0.0,
               legs_in_decision=it['legs_in_decision'], **ei.trait)
    key = (r['_item'], key_leg, n_open, round(others, 4), round(notional, 6))
    return raw, key


class ScoreCache:
    """Per-episode cache of score vectors keyed by (scorer, order, exact state)."""

    def __init__(self):
        self.store, self.hits, self.misses = {}, 0, 0

    def scores(self, name, fn, raw, key):
        k = (name, key)
        v = self.store.get(k)
        if v is None:
            self.misses += 1
            X = fast_transform(raw)
            v = np.asarray(fn(X, raw), float)
            self.store[k] = v
        else:
            self.hits += 1
        return v


def gate(name, ei, cache, thr, pc=None):
    """Keep the largest tenth of the order whose score (after the order at that tenth) is <= thr; refuse if none."""
    pc = pc or pctx()
    fn = {'g1': pc.scorers.g1, 'g2': pc.scorers.g2, 'g3': pc.scorers.g3}[name]

    def size(replay, r, k, t, notional):
        cs = candidate_state(replay, r, k, t, notional, ei)
        if cs is None:
            return 1.0
        s = cache.scores(name, fn, *cs)
        ok = np.append(s <= thr, True)
        return float(GRID[np.argmax(ok)])
    return size


class Probe:
    """Always admit; record every gated order's f = 1 features and G1 / G2 / G3 scores, and the leg lifetime it joins."""

    def __init__(self, ei, cache, pc=None):
        self.ei, self.cache, self.pc = ei, cache, pc or pctx()
        self.rows = []

    def __call__(self, replay, r, k, t, notional):
        info = replay.recs[r['_item']]
        L = replay.current_leg(info['leg_id'])
        life = L['life'] if (L is not None and L['S'] > 0) else replay.life.get(info['leg_id'], -1) + 1
        cs = candidate_state(replay, r, k, t, notional, self.ei)
        row = dict(item=r['_item'], leg_id=info['leg_id'], life=life, t=t, notional=notional, gated=cs is not None)
        if cs is not None:
            raw, key = cs
            sc = {n: self.cache.scores(n, getattr(self.pc.scorers, n), raw, key) for n in ('g1', 'g2', 'g3')}
            row.update({n: float(v[0]) for n, v in sc.items()})
            for c in ('S', 'coll', 'C', 'lev', 'dist', 'dist_sigma', 'p_arith', 'sigma_day', 'rem_S', 'buffer', 'hold_rate_day',
                      'fee_rate', 'open_legs', 'acct_coll', 'unreal_ret', 'is_add', 'adds_so_far', 'hours_in_episode', 'hours_leg_open'):
                v = raw[c]
                row[c] = float(np.atleast_1d(v)[0])
        self.rows.append(row)
        return 1.0


def oracle(positive_items, q, rng):
    """Refuse an order whose leg (as traded, simulated) is venue-liquidated within 24 h, with probability q."""
    def size(replay, r, k, t, notional):
        if r['_item'] in positive_items and rng.random() < q:
            return 0.0
        return 1.0
    return size


def rng_for(seed, episode, salt=0):
    return np.random.default_rng([seed, salt, zlib.crc32(episode['account'].encode()), int(episode['episode'])])
