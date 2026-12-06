"""Trial register: one row per distinct configuration scored on development-period data (2024-07-01 .. 2025-01-01;
nothing from 2025 or later is read), plus the effective number of independent trials among the test-quarter policy arms.

Sources (read only; nothing outside this folder is written):
  A  test-quarter policy arms (19,421 episodes, 2024-10-01 .. 2025-01-01): liquidation_policy/work/arms_{main,team,match},
     verify/work/arms_{extra,capmonx}, midterm_followups/{g4_gate,dense_caps,account_stop,collateral_gate}/work/arms_*.
     Headline liq_avoided and orders_cut recomputed with liquidation_policy/analyze.py's estimator (trader-capped weights,
     trader and calendar-day bootstraps, 200 draws each, rng 0 and 1, the wider interval reported) and checked against
     frontier.csv / frontier_extra.csv for the 104 builder arms.
  B  development-half-year rule arms (53,701 episodes): liquidation_engine/verify/results_fixed.json (+ open_sensitivity).
  C  model fits (train 2024-07..09, scored on the test quarter): liquidation_hazard/results/{fits,fits_embargo,scores,
     scores_embargo}.csv, liquidation_stops/results/{fits,scores}.csv + verify/rule.log, liquidation_market/results/scores_*.csv,
     feature_families/{crowding,regime}/results/fits.csv, feature_families/path/work/{eval_interaction_screen.csv,evaluate.log},
     liquidation_isolation/results/t4_placebo_fits.json, trader_persistence/results/p3_fits*.csv,
     midterm_followups/model_capacity/work/fits*.csv, midterm_followups/collateral_gate/work/fit_gc_check.json.
  D  drawdown-mandate pipeline and side studies (53,701 development episodes): output/panel/deepseek/briefing.md tables,
     lock_and_cadence/summary.json, monitor_placebos/metrics.csv, reduction_convention/summary.json,
     real_leverage_cap/results.md, wallet_chain/chain_results.json, real_collateral/results.json.
first_scored = earliest modification time of the source files that carry the configuration (output/ is not under git), so it
is the last write of the first source, an upper bound on when the configuration was first scored.
python3 -B build_register.py -> trials.csv, work/policy_arm_headlines.csv, work/effective_trials_all.json, results.json
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
DATA_ROOT = os.environ.get('DATA_ROOT', os.path.join(REPO_ROOT, 'data'))
import glob
import json
import os
import re
import time
from datetime import datetime

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = REPO_ROOT + '/experiments'
OUT = REPO_ROOT
POL, MF = f'{EXP}/liquidation_policy', f'{EXP}/midterm_followups'
DAY, DRAWS = 86_400_000, 200
t0 = time.time()
rows = []


def mt(*pats):
    fs = [f for p in pats for f in glob.glob(p)]
    if not fs:
        return None, None
    f = min(fs, key=os.path.getmtime)
    return datetime.fromtimestamp(os.path.getmtime(f)).strftime('%Y-%m-%dT%H:%M'), os.path.relpath(f, OUT)


def add(**kw):
    base = dict(study='', family='', config='', parameters='', period='', n_scored='', first_scored='', first_scored_source='',
                rescored_in='', duplicate_of='', headline_metric='', headline_value=np.nan, headline_lo=np.nan, headline_hi=np.nan,
                headline_ci='', in_paper='no', in_paper_where='', kind='configuration', notes='')
    base.update(kw)
    rows.append(base)


# ---------------------------------------------------------------- A. test-quarter policy arms
SRC = {'main': f'{POL}/work/arms_main-*.parquet', 'team': f'{POL}/work/arms_team-*.parquet', 'match': f'{POL}/work/arms_match-*.parquet',
       'extra': f'{POL}/verify/work/arms_extra-*.parquet', 'capmonx': f'{POL}/verify/work/arms_capmonx-*.parquet',
       'g4main': f'{MF}/g4_gate/work/arms_g4main-*.parquet', 'g4team': f'{MF}/g4_gate/work/arms_g4team-*.parquet',
       'dense': f'{MF}/dense_caps/work/arms_dense-*.parquet', 'acct': f'{MF}/account_stop/work/arms_acct-*.parquet',
       'cgate_gc': f'{MF}/collateral_gate/work/arms_cgate_gc-*.parquet', 'cgate_ghge': f'{MF}/collateral_gate/work/arms_cgate_ghge-*.parquet'}
COLS = ['account', 'episode', 'arm', 'seed', 'start_ms', 'liq_events', 'cut_orders', 'increase_orders', 'destroyed']
frames, stage_of, rescored = [], {}, {}
for st, pat in SRC.items():
    fs = sorted(glob.glob(pat))
    assert len(fs) == 107, (st, len(fs))
    d = pd.concat([pd.read_parquet(f, columns=COLS) for f in fs], ignore_index=True)
    d['stage'] = st
    for a in d.arm.unique():
        if a in stage_of:                  # a configuration replayed again by a later stage: a rescore, not a new trial
            rescored.setdefault(a, []).append(st)
        else:
            stage_of[a] = st
    frames.append(d)
allrows = pd.concat(frames, ignore_index=True)
stage_of.pop('R0chk')                                 # account_stop's check row: the as-traded replay again
rescored.setdefault('R0', []).append('acct (R0chk)')
assert allrows.start_ms.max() < 1735689600000, 'an episode starts in 2025'
R0 = allrows[(allrows.arm == 'R0') & (allrows.stage == 'main')].sort_values(['account', 'episode']).reset_index(drop=True)
EPI = pd.MultiIndex.from_frame(R0[['account', 'episode']])
n_ep = len(R0)
assert n_ep == 19421
accounts, tcode = np.unique(R0.account, return_inverse=True)
w = np.minimum(1.0, 10.0 / np.bincount(tcode)[tcode])
days, dcode = np.unique(R0.start_ms // DAY, return_inverse=True)
rng_t, rng_d = np.random.default_rng(0), np.random.default_rng(1)
Ct = np.stack([np.bincount(rng_t.integers(0, len(accounts), len(accounts)), minlength=len(accounts)) for _ in range(DRAWS)])
Cd = np.stack([np.bincount(rng_d.integers(0, len(days), len(days)), minlength=len(days)) for _ in range(DRAWS)])
X = np.vstack([w[None, :], Ct[:, tcode] * w, Cd[:, dcode] * w])
L0, INC0 = R0.liq_events.to_numpy(float), R0.increase_orders.to_numpy(float)


def wider(v):
    t = np.percentile(v[1:1 + DRAWS], [2.5, 97.5])
    d = np.percentile(v[1 + DRAWS:], [2.5, 97.5])
    return (d, 'day') if d[1] - d[0] > t[1] - t[0] else (t, 'trader')


L, H = {}, []
for a, st in stage_of.items():
    g = allrows[(allrows.arm == a) & (allrows.stage == st)]
    if g.seed.nunique() > 1 or len(g) > n_ep:
        g = g.groupby(['account', 'episode'], sort=False)[['liq_events', 'cut_orders', 'destroyed']].mean().reset_index()
    g = g.set_index(['account', 'episode']).reindex(EPI)
    assert g.liq_events.notna().all(), a
    L[a] = g.liq_events.to_numpy(float)
    la = 1 - X @ L[a] / (X @ L0)
    oc = X @ g.cut_orders.to_numpy(float) / (X @ INC0)
    (la_lo, la_hi), lk = wider(la)
    (oc_lo, oc_hi), ok_ = wider(oc)
    H.append(dict(arm=a, stage=st, liq_avoided=la[0], liq_avoided_lo=la_lo, liq_avoided_hi=la_hi, liq_ci=lk,
                  orders_cut=oc[0], orders_cut_lo=oc_lo, orders_cut_hi=oc_hi, orders_ci=ok_))
H = pd.DataFrame(H)
# check the builder arms against the published frontiers
fr = pd.concat([pd.read_csv(f'{POL}/frontier.csv'), pd.read_csv(f'{POL}/verify/frontier_extra.csv')]).drop_duplicates('arm')
chk = H.merge(fr[['arm', 'liq_avoided', 'orders_cut']], on='arm', suffixes=('', '_fr'))
repro = dict(arms_checked=int(len(chk)), max_abs_liq_avoided=float((chk.liq_avoided - chk.liq_avoided_fr).abs().max()),
             max_abs_orders_cut=float((chk.orders_cut - chk.orders_cut_fr).abs().max()))
# rescored arms: do they reproduce the first scoring?
for a, sts in rescored.items():
    for st in sts:
        g = allrows[(allrows.arm == a) & (allrows.stage == st)].set_index(['account', 'episode']).reindex(EPI)
        repro[f'rescore {a} in {st}: max abs liq_events diff'] = float(np.abs(g.liq_events.to_numpy(float) - L[a]).max())
for a in ('R0chk',):
    g = allrows[allrows.arm == a].set_index(['account', 'episode']).reindex(EPI)
    repro['R0chk vs R0 max abs liq_events diff'] = float(np.abs(g.liq_events.to_numpy(float) - L0).max())
H.to_csv(f'{HERE}/work/policy_arm_headlines.csv', index=False)
print('A: policy arms', len(H), repro, f'{time.time() - t0:.0f}s', flush=True)


def pol_family(a):
    if a in ('R0', 'R0chk'):
        return 'as_traded'
    p = a.split('_')[0]
    return {'cap': 'cap', 'capmon': 'cap+monitor', 'mon': 'monitor', 'legstop': 'leg_stop', 'chance': 'control_chance',
            'oracle': 'control_oracle', 'oracleep': 'control_oracle', 'g1': 'gate_G1', 'g2': 'gate_G2', 'g3': 'gate_G3',
            'g4': 'gate_G4', 'g1mon': 'gate_G1+monitor', 'g2mon': 'gate_G2+monitor', 'g3mon': 'gate_G3+monitor',
            'g4mon': 'gate_G4+monitor', 'g1e': 'gate_G1_embargo', 'g2e': 'gate_G2_embargo', 'gc': 'gate_GC_collateral_weighted',
            'gh': 'gate_GH_half_collateral', 'ge': 'gate_GE_expected_loss', 'acct': 'account_stop',
            'acctmon': 'account_stop+monitor'}.get(p, p)


STUDY = {'main': 'liquidation_policy', 'team': 'liquidation_policy', 'match': 'liquidation_policy',
         'extra': 'liquidation_policy/verify', 'capmonx': 'liquidation_policy/verify', 'g4main': 'midterm_followups/g4_gate',
         'g4team': 'midterm_followups/g4_gate', 'dense': 'midterm_followups/dense_caps', 'acct': 'midterm_followups/account_stop',
         'cgate_gc': 'midterm_followups/collateral_gate', 'cgate_ghge': 'midterm_followups/collateral_gate'}
# arms quoted in the paper (sections/6_experiments.tex, appendix/D_results.tex), by the orders-cut level they are reported at
oc_of = dict(zip(H.arm, H.orders_cut))


def near(a, lv, tol=0.006):
    return abs(oc_of.get(a, 9) - lv) < tol


PAPER_POL = {'R0': 'text+table (0.53 per episode, $42.8M)', 'mon_m5_15': 'table tab:policy (trim alone 81.0)',
             'cap_N60': 'text (60x cap: 16.0% cut, 18.0% avoided)', 'capmon_N60': 'text (60x cap + trim: 13.8%, 90.1%)'}
for a in H.arm:
    f = pol_family(a)
    if f == 'gate_G1' and (near(a, 0.149) or near(a, 0.33, 0.02) or near(a, 0.47, 0.02) or near(a, 0.091) or near(a, 0.224)):
        PAPER_POL[a] = f'table tab:policy / text (orders cut {oc_of[a]:.1%})'
    if f == 'gate_G1+monitor' and (near(a, 0.129) or near(a, 0.30, 0.02) or near(a, 0.45, 0.02)):
        PAPER_POL[a] = f'table tab:policy (learned gate and trim, orders cut {oc_of[a]:.1%})'
for a, lv in (('chance_g1_q0.1', '15%: 8.1'), ('chance_g1_q0.22', '33%: 22.7'), ('chance_g1_q0.3', '47%: 34.3')):
    PAPER_POL[a] = f'table tab:policy (random cuts at {lv})'
PAPER_POL['oracle_g1_q0.1'] = 'table tab:policy (perfect foresight, 15%: 82.0)'
BUILDER = ('main', 'team', 'match', 'extra', 'capmonx')
for a, st in stage_of.items():
    h = H.set_index('arm').loc[a]
    f = pol_family(a)
    where = PAPER_POL.get(a, '')
    inp = 'yes' if where else ('no' if st not in BUILDER else 'figure' if f in ('cap', 'gate_G1', 'gate_G2', 'gate_G3') else
                               ('interpolated' if f in ('cap+monitor', 'gate_G1+monitor', 'gate_G2+monitor', 'gate_G3+monitor',
                                                         'control_chance', 'control_oracle', 'gate_G1_embargo') else
                                ('count_only' if st in ('main', 'team', 'match', 'extra', 'capmonx') else 'no')))
    if not where and inp == 'interpolated':
        where = 'enters an interpolated frontier or matched comparison quoted in the text, not quoted itself'
    if not where and inp == 'figure':
        where = 'fig:frontier (every threshold / the cap frontier)'
    if not where and inp == 'count_only':
        where = 'counted in "107 policy arms" (sections/7_progress.tex)'
    ts, src = mt(SRC[st])
    m = re.search(r'_(q[\d.]+|N\d+|phi\d+|f\d+|m\d+_\d+)$', a)
    add(study=STUDY[st], family=f, config=a, parameters=m.group(1) if m else '', period='test quarter 2024-10-01..2025-01-01',
        n_scored=f'{n_ep} episodes', first_scored=ts, first_scored_source=src, rescored_in=';'.join(rescored.get(a, [])),
        headline_metric='liq_avoided (orders_cut in notes)', headline_value=h.liq_avoided, headline_lo=h.liq_avoided_lo,
        headline_hi=h.liq_avoided_hi, headline_ci=f'95% {h.liq_ci} bootstrap (wider)', in_paper=inp, in_paper_where=where,
        kind='control' if f.startswith('control') or f == 'as_traded' else 'configuration',
        notes=f'orders_cut {h.orders_cut:.4f} [{h.orders_cut_lo:.4f}, {h.orders_cut_hi:.4f}] {h.orders_ci}' +
        ('; identical outcome to the q0.22 oracle (the oracle saturates at the ~15% of orders on legs R0 liquidates)' if a.startswith('oracle') and a.endswith('q0.3') else ''))

# ---------------------------------------------------------------- B. development-half-year rule arms (liquidation engine)
E = f'{EXP}/liquidation_engine'
rf = json.load(open(f'{E}/verify/results_fixed.json'))
ts_main, src_main = mt(f'{E}/work/arms_main-*.parquet')
PAPER_ENG = {'R0_as_traded': 'table tab:rules (as traded)', 'R0r_recorded': 'text ($85.4M ledger)', 'R2_leg_N5': 'table tab:rules',
             'R2_leg_N10': 'table tab:rules + abstract', 'R2_leg_N20': 'table tab:rules', 'R2_leg_N50': 'table tab:rules',
             'R1_leg_f50': 'table tab:rules (exit floor 50%)', 'R4_m5_15': 'table tab:rules + abstract (trim 15 min)',
             'R4_m5_120': 'table tab:rules (trim 120 min)', 'R7b_N20_m5_15': 'table tab:rules (cap 20C and trim)',
             'R1_acct_phi25': 'table tab:rules (account stop 25% of K)', 'R8_declared_stop': 'table tab:rules (earlier mandate)',
             'R6_chance': 'table tab:rules (random cuts at cap 10C rate)'}
for a, v in rf['arms'].items():
    la = v.get('liq_avoided')
    val, (lo, hi) = (la[0], la[1]) if isinstance(la, list) else (np.nan, (np.nan, np.nan))
    fam = {'R0': 'as_traded', 'R1': 'stop (leg / account)', 'R2': 'cap (leg / account)', 'R3': 'drawdown gate / loss lock',
           'R4': 'monitor (distance trim)', 'R5': 'first book only', 'R6': 'control_chance', 'R7': 'combination',
           'R8': 'declared-line stop (drawdown mandate)'}[a[:2]]
    if a.endswith('_scaled'):
        fam += ' (scaled variant)'
    add(study='liquidation_engine', family=fam, config=a, parameters=a.split('_', 1)[1] if '_' in a else '',
        period='development 2024-07-01..2025-01-01', n_scored='53,701 episodes', first_scored=ts_main, first_scored_source=src_main,
        rescored_in='liquidation_engine/verify fixed_A (24 shards), fixed_AB (all; the reported version)',
        headline_metric='liq_avoided (fixed engine AB)', headline_value=val, headline_lo=lo, headline_hi=hi,
        headline_ci='95% trader bootstrap', in_paper='yes' if a in PAPER_ENG else 'count_only',
        in_paper_where=PAPER_ENG.get(a, 'counted in "51 rule arms" (sections/7_progress.tex)'),
        kind='control' if a[:2] in ('R0', 'R6') else 'configuration')
ts_open, src_open = mt(f'{E}/work/arms_open-*.parquet')
for a in rf['open_sensitivity']['arms']:
    add(study='liquidation_engine', family='open-price sensitivity', config=f'{a}|open', parameters='fills/marks at minute open',
        period='development, 20 shards', n_scored=f"{rf['open_sensitivity']['episodes']} episodes", first_scored=ts_open,
        first_scored_source=src_open, headline_metric='see liquidation_engine/verify/results_fixed.json open_sensitivity',
        in_paper='no', kind='sensitivity')

# ---------------------------------------------------------------- C. model fits
HZ, ST = f'{EXP}/liquidation_hazard', f'{EXP}/liquidation_stops'
seen = {}


def score_lookup(path, subset='all'):
    s = pd.read_csv(path)
    s = s[s.subset == subset]
    return {(r.target, r.features, getattr(r, 'model', 'hgb')): (r.auroc, r.auroc_lo, r.auroc_hi) for r in s.itertuples()}


PAPER_FIT = {('y24', 'arith_raw', 'formula'): 'table tab:model (first passage raw)',
             ('y24', 'arith_cal', 'logistic'): 'table tab:model (recalibrated)', ('y24', 'A', 'logistic'): 'table tab:model',
             ('y24', 'A', 'hgb'): 'table tab:model', ('y24', 'A+S', 'hgb'): 'table tab:model',
             ('y24', 'A+S+T', 'hgb'): 'table tab:model (learned gate model)', ('y24', 'A+S+T', 'logistic'): 'table tab:model',
             ('y24', 'A+O', 'logistic'): 'table tab:model (logistic, position and orders)',
             ('y24', 'A+S+T+O', 'hgb'): 'table tab:model', ('y24', 'A+S+T+O', 'logistic'): 'table tab:model'}


def fit_row(study, key, src_glob, auc, variant='', fam='hazard model', extra='', grid=''):
    t, f, m = key
    cfg = f'{t}|{f}|{m}' + (f'|{variant}' if variant else '')
    ts, src = mt(src_glob)
    dup = seen.get(cfg, '')
    if not dup:
        seen[cfg] = study
    where = PAPER_FIT.get(key, '') if not variant else ''
    add(study=study, family=fam, config=cfg, parameters=f'target {t}; inputs {f}; model {m}' + (f'; {variant}' if variant else '') + extra,
        period='train 2024-07..09 (fit, 20% traders for selection), scored 2024-10..12', n_scored='86,032 test decisions',
        first_scored=ts, first_scored_source=src, duplicate_of=dup, headline_metric='test AUROC (subset all)',
        headline_value=auc[0] if auc else np.nan, headline_lo=auc[1] if auc else np.nan, headline_hi=auc[2] if auc else np.nan,
        headline_ci='95% trader bootstrap' if auc else '', in_paper='yes' if where else ('count_only' if study == 'liquidation_hazard' and not variant else 'no'),
        in_paper_where=where or ('counted in "21 model fits" (sections/7_progress.tex)' if study == 'liquidation_hazard' and not variant else ''),
        kind='control' if 'placebo' in cfg or 'shuffled' in cfg else 'configuration', notes=grid)


sc = score_lookup(f'{HZ}/results/scores.csv')
for r in pd.read_csv(f'{HZ}/results/fits.csv').itertuples():
    fit_row('liquidation_hazard', (r.target, r.features, r.model), f'{HZ}/results/fits.csv', sc.get((r.target, r.features, r.model)),
            grid='logistic C chosen from {0.01,0.1,1,10} on held-out traders' if r.model == 'logistic' else 'HGB iterations chosen on held-out traders (max 600)')
for t in ('y24', 'y_ep', 'y_half'):
    fit_row('liquidation_hazard', (t, 'arith_raw', 'formula'), f'{HZ}/results/scores.csv', sc.get((t, 'arith_raw', 'formula')), fam='formula (no fit)')
sce = score_lookup(f'{HZ}/results/scores_embargo.csv')
for r in pd.read_csv(f'{HZ}/results/fits_embargo.csv').itertuples():
    fit_row('liquidation_hazard', (r.target, r.features, r.model), f'{HZ}/results/fits_embargo.csv', sce.get((r.target, r.features, r.model)),
            variant='embargo (train episodes ending after 2024-09-30 dropped)')
scs = score_lookup(f'{ST}/results/scores.csv')
for r in pd.read_csv(f'{ST}/results/fits.csv').itertuples():
    fit_row('liquidation_stops', (r.target, r.features, r.model), f'{ST}/results/fits.csv', scs.get((r.target, r.features, r.model)))
for nm, auc in (('formula+stop flag (2 params)', 0.8887), ('formula+stop flag+interaction (3 params)', 0.8887)):
    fit_row('liquidation_stops/verify', ('y24', nm, 'logistic'), f'{ST}/verify/rule.log', (auc, np.nan, np.nan))
rows[-2]['in_paper'], rows[-2]['in_paper_where'] = 'yes', 'table tab:model (recalibrated first passage and stop flag)'
for t in ('y24', 'y_ep'):
    scm = score_lookup(f'{EXP}/liquidation_market/results/scores_{t}.csv')
    for (tt, f, m), auc in scm.items():
        fit_row('liquidation_market', (tt, f, m), f'{EXP}/liquidation_market/results/scores_{t}.csv', auc, fam='hazard model + market features')
for fam_dir in ('crowding', 'regime'):
    p = f'{EXP}/feature_families/{fam_dir}/results/fits.csv'
    scf = score_lookup(f'{EXP}/feature_families/{fam_dir}/results/scores.csv') if os.path.exists(f'{EXP}/feature_families/{fam_dir}/results/scores.csv') else {}
    for r in pd.read_csv(p).itertuples():
        auc = next((v for (tt, f, m), v in scf.items() if tt == r.target and f == r.features), None)
        fit_row(f'feature_families/{fam_dir}', (r.target, r.features, 'hgb'), p, auc, fam=f'hazard model + {fam_dir} features')
scr = pd.read_csv(f'{EXP}/feature_families/path/work/eval_interaction_screen.csv')
ts_p, src_p = mt(f'{EXP}/feature_families/path/work/eval_interaction_screen.csv')
for r in scr.itertuples():
    add(study='feature_families/path', family='path-feature interaction screen', config=f'{r.a}|{r.op}|{r.b}', parameters=f'op {r.op}',
        period='train 2024-07..09, validation traders only', n_scored='validation rows', first_scored=ts_p, first_scored_source=src_p,
        headline_metric='validation screen gain (log loss)', headline_value=r.screen_gain, kind='screen')
conf = [l for l in open(f'{EXP}/feature_families/path/work/evaluate.log') if ' confirm ' in l]
ts_c, src_c = mt(f'{EXP}/feature_families/path/work/evaluate.log')
for l in conf:
    m = re.search(r'confirm (\S+): ([\d.]+)', l)
    add(study='feature_families/path', family='path-feature confirm fit', config=f'confirm|{m.group(1)}', period='train 2024-07..09, validation traders',
        n_scored='validation rows', first_scored=ts_c, first_scored_source=src_c, headline_metric='validation log loss', headline_value=float(m.group(2)))
for k, v in json.load(open(f'{EXP}/liquidation_isolation/results/t4_placebo_fits.json')).items():
    fit_row('liquidation_isolation', ('y24', 'A+S+T placebo (state/record shuffled in cells)', k), f'{EXP}/liquidation_isolation/results/t4_placebo_fits.json', None,
            fam='placebo refit')
for suf, var in (('', ''), ('_embargo', 'embargo')):
    p = f'{EXP}/trader_persistence/results/p3_fits{suf}.csv'
    sp = pd.read_csv(f'{EXP}/trader_persistence/results/p3_scores{suf}.csv')
    sp = sp[sp.subset == 'all']
    for r in pd.read_csv(p).itertuples():
        q = sp[(sp.target == r.target) & (sp.features == r.features) & (sp.model == r.model)]
        auc = None
        if len(q):
            ci = [float(x) for x in str(q.auroc_ci.iloc[0]).strip('()[]').split(',')]
            auc = (float(q.auroc.iloc[0]), ci[0], ci[1])
        fit_row('trader_persistence', (r.target, r.features, r.model), p, auc, variant=var, fam='episode-level trader model (drawdown targets)')
for p, tag in ((f'{MF}/model_capacity/work/fits.csv', 'cap600'), (f'{MF}/model_capacity/work/fits_cap3000.csv', 'cap3000')):
    for r in pd.read_csv(p).itertuples():
        if r.name in ('arith_cal', 'logistic') or (r.name == 'hgb_leaf100' and tag == 'cap600'):
            continue                                       # the builder's own fits, refitted bit for bit (rescore, not a trial)
        if r.name == 'hgb_leaf500' and tag == 'cap3000':
            continue                                       # 544 iterations < 600: identical to the cap600 fit
        fit_row('midterm_followups/model_capacity', ('y24', 'A+S+T', r.name), p, None, variant=f'{tag}, min_samples_leaf {int(r.min_samples_leaf)}',
                fam='hazard model capacity', extra=f'; val log loss {r.val_logloss:.5f}; iterations {int(r.iterations)}')
fit_row('midterm_followups/collateral_gate', ('y24', 'A+S+T', 'hgb'), f'{MF}/collateral_gate/work/fit_gc_check.json', None,
        variant='weights w x collateral (GC model)', fam='hazard model, collateral-weighted')
print('C: fits done', f'{time.time() - t0:.0f}s', flush=True)

# ---------------------------------------------------------------- D. drawdown-mandate pipeline and side studies
DD = 'development 2024-07-01..2025-01-01 (53,701 episodes)'
canon = {}


def dd_row(study, cfg, fam, src, val=np.nan, lo=np.nan, hi=np.nan, ci='', key=None, inp='no', where='', kind='configuration', metric='reached the line', notes=''):
    key = key or f'{study}|{cfg}'
    dup = canon.get(key, '')
    if not dup:
        canon[key] = f'{study}|{cfg}'
    ts, s = mt(src)
    if study == 'drawdown_pipeline' and fam.startswith('breach estimator'):
        ts, s = '2026-10-22T00:36', 'git cdc7f54 (pre-trade pipeline and development results; briefing.md tables)'
    elif study == 'drawdown_pipeline' and fam == 'ladder rung':
        ts, s = '2026-10-22T00:36', 'git cdc7f54 / b783f3e 2026-10-22T17:04 (ladder replay); briefing.md section 4.2'
    add(study=study, family=fam, config=cfg, period=DD, n_scored='53,701 episodes', first_scored=ts, first_scored_source=s,
        duplicate_of=dup, headline_metric=metric, headline_value=val, headline_lo=lo, headline_hi=hi, headline_ci=ci,
        in_paper=inp, in_paper_where=where, kind=kind, notes=notes)


BRIEF = f'{DATA_ROOT}/deepseek/briefing.md'
txt = open(BRIEF).read()


def md_table(after):
    i = txt.index(after)
    out = []
    for l in txt[i:].splitlines()[1:]:
        if l.startswith('|') and not l.startswith('|--') and not l.startswith('| --'):
            out.append([c.strip() for c in l.strip('|').split('|')])
        elif out and not l.startswith('|'):
            break
    return out[1:]


def pct(s):
    m = re.search(r'([\d.]+)%', s.replace('*', ''))
    return float(m.group(1)) / 100 if m else np.nan


APPC = 'appendix/C_diagnosis.tex'
for r in md_table('### 4.1 Breach estimators'):
    nm = r[0]
    dd_row('drawdown_pipeline', nm, 'breach estimator (120-min horizon)', BRIEF, val=float(r[3]), metric='AUROC (development)',
           inp='yes' if 'XGBoost' in nm else 'count_only', where=f'{APPC} (three estimators; XGBoost +2.7% Brier)' , kind='configuration')
LAD = {'As traded (no stop)': 'dd:as_traded', 'Stop only': 'dd:stop'}
INP_LAD = {'As traded (no stop)', 'Stop only', '2× declared-capital cap', 'Formula gate', 'XGBoost gate', 'Chance cuts matched to the XGBoost gate'}
for r in md_table('### 4.2 The system ladder'):
    nm = r[0] + (f' γ={r[1]}' if r[1] else '')
    inp = 'yes' if r[0] in INP_LAD or (r[0] == 'XGBoost gate + monitor' and r[1] in ('5%', '1%')) else 'count_only'
    dd_row('drawdown_pipeline', nm, 'ladder rung', BRIEF, val=pct(r[2]), key=LAD.get(r[0]), inp=inp,
           where=APPC if inp == 'yes' else 'ladder summarised in sections/4_problem_formulation.tex',
           kind='control' if r[0].startswith(('As traded', 'Chance')) else 'configuration')
S51 = {'As traded': 'dd:as_traded', "Only the episode's first decision admitted": 'dd:first_book', 'No adds into a losing leg': 'dd:no_loss_adds'}
for r in md_table('### 5.1 How much of the tail'):
    dd_row('drawdown_pipeline', r[0], 'later-orders rule (no stop)', BRIEF, val=pct(r[1]), key=S51.get(r[0]))
S52 = {'**gross ≤ 1× declared capital ("never above your usual size")**': 'dd:gross_1x', 'lock ≥2%': 'dd:lock_2%'}
for r in md_table('### 5.2 Rule frontier'):
    dd_row('drawdown_pipeline', r[0].replace('*', ''), 'rule frontier (no stop)', BRIEF, val=pct(r[1]), key=S52.get(r[0]))
S53 = {'Stop only': 'dd:stop', 'Stop + 1× gross cap': 'dd:stop+gross_1x', '… γ=5%': 'dd:stop+cppi γ=5%', '… γ=1%': 'dd:stop+cppi γ=1%'}
for r in md_table('### 5.3 A closed-form'):
    nm = r[0] if not r[0].startswith('…') else 'Stop + CPPI gate + monitor ' + r[0][2:]
    dd_row('drawdown_pipeline', nm, 'CPPI gate / monitor (with stop)', BRIEF, val=pct(r[1]), key=S53.get(r[0]),
           inp='yes' if r[0] == '… γ=5%' else 'no', where=APPC + ' (closed-form rule within a point of γ=5%)' if r[0] == '… γ=5%' else '')
lc = json.load(open(f'{EXP}/lock_and_cadence/summary.json'))
for a, v in lc['arms'].items():
    key = {'as_traded': 'dd:as_traded', 'lock': 'dd:stop'}.get(a)
    inp = 'yes' if a in ('lock', 'restart') else 'no'
    dd_row('lock_and_cadence', a, 'stop variant / CPPI cadence', f'{EXP}/lock_and_cadence/summary.json', v['reached']['point'], v['reached']['lo'],
           v['reached']['hi'], '95% trader bootstrap', key=key, inp=inp, where=APPC + ' (lock vs restart)' if inp == 'yes' else '')
mp = pd.read_csv(f'{EXP}/monitor_placebos/metrics.csv')
for r in mp.itertuples():
    key = {'as_traded': 'dd:as_traded', 'stop': 'dd:stop'}.get(r.group)
    inp = 'yes' if r.group.startswith(('random_', 'const_')) else 'no'
    dd_row('monitor_placebos', r.group, 'monitor placebo', f'{EXP}/monitor_placebos/metrics.csv', r.reached, r.reached_lo, r.reached_hi,
           '95% trader bootstrap', key=key, inp=inp, where=APPC + ' (random or constant trims, as a group)' if inp == 'yes' else '',
           kind='control' if r.group.startswith('random_') else 'configuration')
rc = json.load(open(f'{EXP}/reduction_convention/summary.json'))
RCK = {'as_traded': 'dd:as_traded', 'stop': 'dd:stop', 'first_book': 'dd:first_book', 'no_loss_adds': 'dd:no_loss_adds', 'gross_1x': 'dd:gross_1x',
       'lock_2%': 'dd:lock_2%', 'stop+gross_1x': 'dd:stop+gross_1x', 'stop+cppi_gate+monitor γ=5%': 'dd:stop+cppi γ=5%',
       'stop+cppi_gate+monitor γ=1%': 'dd:stop+cppi γ=1%'}
for v in rc['levels']:
    a, cv = v['arm'], v['convention']
    key = RCK.get(a) if cv == 'fraction' else None
    dd_row('reduction_convention', f'{a}|{cv}', 'reduction convention', f'{EXP}/reduction_convention/summary.json', v['reached'],
           v['reached_ci'][0], v['reached_ci'][1], '95% trader bootstrap', key=key, kind='derived' if a.startswith('hindsight') else 'configuration')
RL = [('As traded', 'dd:as_traded'), ('Stop (with lock)', 'dd:stop')]
for l in open(f'{EXP}/real_leverage_cap/results.md'):
    if l.startswith('| ') and not l.startswith('| Arm') and '%' in l:
        c = [x.strip() for x in l.strip().strip('|').split('|')]
        dd_row('real_leverage_cap', c[0], 'real-leverage cap (drawdown metrics)', f'{EXP}/real_leverage_cap/results.md', pct(c[1]), key=dict(RL).get(c[0]))
wc = json.load(open(f'{EXP}/wallet_chain/chain_results.json'))
for a, v in wc['arms'].items():
    key = {'a: as traded': 'dd:as_traded', 'b: stop + lock (recorded capital)': 'dd:stop'}.get(a)
    dd_row('wallet_chain', a, 'cross-episode rule', f'{EXP}/wallet_chain/chain_results.json', v.get('cvar_loss_units', np.nan), key=key,
           metric='CVaR of trader loss (units of capital)', kind='bound' if a.startswith('bound') else 'configuration')
rcl = json.load(open(f'{EXP}/real_collateral/results.json'))
for a, v in rcl['step2'].items():
    w60 = v.get('within60')
    val, lo, hi = (w60[0], w60[1][0], w60[1][1]) if isinstance(w60, list) else (np.nan, np.nan, np.nan)
    dd_row('real_collateral', f'liquidation rule {a}', 'liquidation-rule calibration', f'{EXP}/real_collateral/results.json', val, lo, hi,
           '95% trader bootstrap', metric='simulated liquidation within 60 min of the recorded one')
for a, v in rcl['step3'].items():
    la = v.get('liquidations_avoided')
    val, lo, hi = (la[0], la[1][0], la[1][1]) if isinstance(la, list) else (np.nan, np.nan, np.nan)
    inp = 'yes' if a in ('stop', 'coll_25') else 'no'
    dd_row('real_collateral', a, 'stop on declared line / committed collateral', f'{EXP}/real_collateral/results.json', val, lo, hi,
           '95% trader bootstrap', key='dd:stop' if a == 'stop' else None, metric='recorded liquidations avoided', inp=inp,
           where=APPC + (' (stop avoids 28.4%)' if a == 'stop' else ' (25% of committed collateral avoids 90.0%)') if inp == 'yes' else '')
print('D: drawdown done', f'{time.time() - t0:.0f}s', flush=True)

T = pd.DataFrame(rows)
T.insert(0, 'trial_id', [f'T{i:04d}' for i in range(1, len(T) + 1)])
T['distinct'] = T.duplicate_of.eq('')
# embargo refit quoted in sections/6_experiments.tex ("raises the lead at 15% to 4.7 points"): the G1 model refit and its ~15% arm
emb = T.config.eq('y24|A+S+T|hgb|embargo (train episodes ending after 2024-09-30 dropped)')
T.loc[emb, ['in_paper', 'in_paper_where']] = ['yes', 'text (embargo refit behind the 4.7-point lead)']
g1e = T.family.eq('gate_G1_embargo')
if g1e.any():
    oc = T.loc[g1e, 'notes'].str.extract(r'orders_cut ([\d.]+)')[0].astype(float)
    i = (oc - 0.15).abs().idxmin()
    T.loc[i, ['in_paper', 'in_paper_where']] = ['yes', f'text (embargo gate at {oc[i]:.1%} cut: lead over cap 4.7 [3.5, 5.9])']
T.to_csv(f'{HERE}/trials.csv', index=False)

# ---------------------------------------------------------------- effective number of independent trials, all test-quarter policy arms
pol = [a for a in stage_of if a not in ('R0',)]


def wcorr(Y, wt):
    s = wt.sum()
    mu = wt @ Y / s
    Z = Y - mu
    C = (Z * wt[:, None]).T @ Z / s
    sd = np.sqrt(np.diag(C))
    ok = sd > 0
    R = np.full_like(C, np.nan)
    R[np.ix_(ok, ok)] = C[np.ix_(ok, ok)] / np.outer(sd[ok], sd[ok])
    return R, ok


def meff(R):
    lam = np.clip(np.linalg.eigvalsh(R), 0, None)
    M = len(lam)
    cs = np.cumsum(np.sort(lam)[::-1]) / lam.sum()
    return dict(nyholt=float(1 + (M - 1) * (1 - np.var(lam, ddof=1) / M)), li_ji=float(np.sum((lam >= 1) + (lam - np.floor(lam)))),
                galwey=float(np.sum(np.sqrt(lam)) ** 2 / lam.sum()), simpleM_995=int(np.searchsorted(cs, 0.995) + 1))


CUTS = (0.99, 0.95, 0.9, 0.8, 0.5)


def nclus(R):
    Dm = 1 - R
    np.fill_diagonal(Dm, 0)
    Z = linkage(squareform(np.clip((Dm + Dm.T) / 2, 0, None), checks=False), method='average')
    return {str(c): int(fcluster(Z, t=1 - c, criterion='distance').max()) for c in CUTS}


def analyse(names):
    Y = np.column_stack([L0 - L[a] for a in names])
    R, ok = wcorr(Y, X[0])
    keep = [n for n, k in zip(names, ok) if k]
    Rk = R[np.ix_(ok, ok)]
    out = dict(M=int(ok.sum()), dropped_zero_variance=[n for n, k in zip(names, ok) if not k], **meff(Rk), clusters=nclus(Rk))
    dr = {k: [] for k in ('nyholt', 'li_ji', 'galwey', 'simpleM_995')}
    dc = {str(c): [] for c in CUTS}
    for r in range(1, 1 + 2 * DRAWS):
        Rb, okb = wcorr(Y[:, ok], X[r])
        Rb = Rb[np.ix_(okb, okb)]
        for k, v in meff(Rb).items():
            dr[k].append(v)
        for k, v in nclus(Rb).items():
            dc[k].append(v)
    iv = {}
    for k, v in list(dr.items()) + [(f'clusters_{c}', v) for c, v in dc.items()]:
        v = np.asarray(v, float)
        t, d = np.quantile(v[:DRAWS], [0.025, 0.975]), np.quantile(v[DRAWS:], [0.025, 0.975])
        iv[k] = dict(reported=(d if d[1] - d[0] > t[1] - t[0] else t).tolist(), wider='day' if d[1] - d[0] > t[1] - t[0] else 'trader')
    out['intervals'] = iv
    return out


EFF = {}
EFF['dL_all_test_quarter_policy_arms'] = analyse(pol)
EFF['dL_all_excluding_chance_oracle'] = analyse([a for a in pol if not a.startswith(('chance', 'oracle'))])
EFF['dL_gates_only_all'] = analyse([a for a in pol if a.split('_')[0] in ('g1', 'g2', 'g3', 'g4', 'g1e', 'g2e', 'gc', 'gh', 'ge')])
for k, v in EFF.items():
    print(k, {x: v[x] for x in ('M', 'nyholt', 'li_ji', 'galwey', 'simpleM_995')}, v['clusters'], flush=True)
json.dump(dict(EFF, meta=dict(arms=pol, stage_of=stage_of, outcome='per-episode liquidations avoided, R0 minus arm',
                              weights='w = min(1, 10 / trader test-quarter episodes)', draws_each=DRAWS, reproduction=repro)),
          open(f'{HERE}/work/effective_trials_all.json', 'w'), indent=1)

# ---------------------------------------------------------------- summary
D = T[T.distinct]
summary = dict(
    rows=int(len(T)), distinct=int(len(D)), duplicates_or_rescores=int((~T.distinct).sum()),
    by_kind=D.kind.value_counts().to_dict(),
    by_study=D.study.value_counts().to_dict(),
    by_study_family=D.groupby(['study', 'family']).size().rename('n').reset_index().to_dict('records'),
    by_in_paper=D.in_paper.value_counts().to_dict(),
    test_quarter_policy_arms=dict(distinct_incl_R0=int(len(stage_of)), builder=int(sum(s in ('main', 'team', 'match', 'extra', 'capmonx') for s in stage_of.values())),
                                  midterm_followups=int(sum(s not in ('main', 'team', 'match', 'extra', 'capmonx') for s in stage_of.values())),
                                  rescored_arms={a: s for a, s in rescored.items()}, reproduction=repro),
    seconds=round(time.time() - t0, 1))
json.dump(summary, open(f'{HERE}/work/register_summary.json', 'w'), indent=1, default=str)
print(json.dumps({k: summary[k] for k in ('rows', 'distinct', 'duplicates_or_rescores', 'by_kind', 'by_study', 'by_in_paper')}, indent=1, default=str))
print('done', f'{time.time() - t0:.0f}s')
