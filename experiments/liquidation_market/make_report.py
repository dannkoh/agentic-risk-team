"""Tables for results.md (results/tables.md), the published feature mapping (feature_groups.csv) and paper.json."""
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from market_features import MDIR, MDIR_LONG, MMAG, mapping  # noqa: E402

R = f'{HERE}/results'
TARGETS = ['y24', 'y_ep', 'y_frozen24']
pd.DataFrame(mapping()).to_csv(f'{HERE}/feature_groups.csv', index=False)

sc = {t: pd.read_csv(f'{R}/scores_{t}.csv') for t in TARGETS if os.path.exists(f'{R}/scores_{t}.csv')}
ga = {t: pd.read_csv(f'{R}/gains_{t}.csv') for t in TARGETS if os.path.exists(f'{R}/gains_{t}.csv')}
im = {t: pd.read_csv(f'{R}/importance_{t}.csv') for t in TARGETS if os.path.exists(f'{R}/importance_{t}.csv')}
san = {t: json.load(open(f'{R}/sanity_{t}.json')) for t in TARGETS if os.path.exists(f'{R}/sanity_{t}.json')}
prep = json.load(open(f'{R}/prepare.json'))
dirn = pd.read_csv(f'{R}/direction.csv') if os.path.exists(f'{R}/direction.csv') else None
dinfo = json.load(open(f'{R}/direction.json')) if os.path.exists(f'{R}/direction.json') else None
strat = pd.read_csv(f'{R}/stratified_logistic.csv') if os.path.exists(f'{R}/stratified_logistic.csv') else None
srates = pd.read_csv(f'{R}/stratified_rates.csv') if os.path.exists(f'{R}/stratified_rates.csv') else None


def S(t, f, m, sub='all'):
    d = sc[t]
    return d[(d.features == f) & (d.model == m) & (d.subset == sub)].iloc[0]


def G(t, a, b, sub='all'):
    d = ga[t]
    r = d[(d.a == a) & (d.b == b) & (d.subset == sub)]
    return r.iloc[0] if len(r) else None


f3 = lambda v, lo, hi, k=3: f'{v:.{k}f} [{lo:.{k}f}, {hi:.{k}f}]'
pc = lambda v, lo, hi: f'{v:+.1%} [{lo:+.1%}, {hi:+.1%}]'
L = []
SETS_SHOW = ['arith_cal|logistic', 'A|logistic', 'A|hgb', 'A+S+T|logistic', 'A+S+T|hgb', 'A+S+T+Mmag|logistic', 'A+S+T+Mmag|hgb',
             'A+S+T+Mdir|logistic', 'A+S+T+Mdir|hgb', 'A+S+T+Mall|logistic', 'A+S+T+Mall|hgb', 'A+Mdir|logistic', 'A+Mdir|hgb',
             'A+S+T+Mdir_long|logistic', 'A+S+T+Mdir_long|hgb']
for t in sc:
    for sub in ('all', 'in_band'):
        L += [f'### Scores, {t}, {sub} (trader CI; day CI)', '', '| Features | Model | AUROC [trader CI] [day CI] | Log loss | Brier [trader CI] |', '|---|---|---|---|---|']
        for k in SETS_SHOW:
            f, m = k.split('|')
            r = S(t, f, m, sub)
            L.append(f'| {f} | {m} | {r.auroc:.3f} [{r.auroc_lo:.3f}, {r.auroc_hi:.3f}] [{r.auroc_lo_day:.3f}, {r.auroc_hi_day:.3f}] | {r.logloss:.4f} | '
                     f'{r.brier:.4f} [{r.brier_lo:.4f}, {r.brier_hi:.4f}] |')
        L.append('')

COMP = [('A+S+T+Mmag', 'A+S+T'), ('A+S+T+Mdir', 'A+S+T'), ('A+S+T+Mall', 'A+S+T'), ('A+S+T+Mall', 'A+S+T+Mmag'), ('A+Mdir', 'A'),
        ('A+S+T+Mdir_long', 'A+S+T'),
        ('A+S+T+Mdir | mirrored', 'A+S+T'), ('A+S+T+Mdir', 'A+S+T+Mdir | mirrored'), ('A+S+T+Mall', 'A+S+T+Mall | mirrored'),
        ('A+Mdir', 'A+Mdir | mirrored'), ('A+S+T+Mdir_long', 'A+S+T+Mdir_long | mirrored'),
        ('A+S+T+Mdir | shift 7d', 'A+S+T'), ('A+S+T+Mdir', 'A+S+T+Mdir | shift 7d'), ('A+S+T+Mall | shift 7d', 'A+S+T'),
        ('A+S+T+Mdir_long | shift 7d', 'A+S+T'), ('A+S+T+Mdir_long', 'A+S+T+Mdir_long | shift 7d'),
        ('A+S+T+Mdir | day-open', 'A+S+T'), ('A+S+T+Mdir', 'A+S+T+Mdir | day-open'),
        ('A+S+T+Mdir | shuffled in day x asset x side', 'A+S+T'), ('A+S+T+Mdir', 'A+S+T+Mdir | shuffled in day x asset x side')]
for t in ga:
    for sub in ('all', 'in_band'):
        for m in ('hgb', 'logistic'):
            L += [f'### Paired gains, {t}, {sub}, {m} (A over B; Brier skill = 1 - Brier(A)/Brier(B))', '',
                  '| A | B | Brier skill [trader] | [day] | [week] | dAUROC [trader] | [day] | dLog loss |', '|---|---|---|---|---|---|---|---|']
            for a, b in COMP + [(x, 'arith_cal') for x in ('A+S+T', 'A+S+T+Mdir', 'A+S+T+Mall', 'A+S+T+Mdir_long')]:
                bb = 'arith_cal / logistic' if b == 'arith_cal' else f'{b} / {m}'
                g = G(t, f'{a} / {m}', bb, sub)
                if g is None:
                    continue
                L.append(f'| {a} | {bb.replace(" / " + m, "")} | {g.brier_skill:+.2%} [{g.brier_skill_lo:+.2%}, {g.brier_skill_hi:+.2%}] | '
                         f'[{g.brier_skill_lo_day:+.2%}, {g.brier_skill_hi_day:+.2%}] | [{g.brier_skill_lo_week:+.2%}, {g.brier_skill_hi_week:+.2%}] | '
                         f'{g.d_auroc:+.4f} [{g.d_auroc_lo:+.4f}, {g.d_auroc_hi:+.4f}] | [{g.d_auroc_lo_day:+.4f}, {g.d_auroc_hi_day:+.4f}] | {g.d_logloss:+.4f} |')
            L.append('')

for t in im:
    d = im[t]
    L += [f'### Permutation importance, {t} (increase in weighted test log loss; groups 5 repeats)', '', '| Features | Model | A | S | T | Mdir | Mmag | Mdir_long |', '|---|---|---|---|---|---|---|---|']
    for (f, m), g in d[d.level == 'group'].groupby(['features', 'model'], sort=False):
        v = {r['name']: f'{r.logloss_increase:.4f}' for _, r in g.iterrows()}
        L.append(f'| {f} | {m} | ' + ' | '.join(v.get(k, '') for k in ('A', 'S', 'T', 'Mdir', 'Mmag', 'Mdir_long')) + ' |')
    ft = d[d.level == 'feature'].sort_values('logloss_increase', ascending=False)
    for f in ft.features.unique():
        top = ft[ft.features == f].head(12)
        L += ['', f'Top single columns in {f} (HGB): ' + ', '.join(f'`{r["name"]}` {r.logloss_increase:.4f}' for _, r in top.iterrows())]
    L.append('')

if dirn is not None:
    L += ['### Raw directional predictability (test quarter; day-block CI)', '',
          '| Asset | Horizon | Score | Up share (test) | AUROC [CI] | Accuracy [CI] | Accuracy - majority class [CI] |', '|---|---|---|---|---|---|---|']
    for _, r in dirn.iterrows():
        L.append(f'| {r.asset} | {r.horizon_min} min | {r.score} | {r.up_share_test:.3f} | {f3(r.auroc, r.auroc_lo, r.auroc_hi)} | '
                 f'{f3(r.accuracy, r.accuracy_lo, r.accuracy_hi)} | {r.d_accuracy_vs_majority:+.3f} [{r.d_accuracy_vs_majority_lo:+.3f}, {r.d_accuracy_vs_majority_hi:+.3f}] |')
    L.append('')
if strat is not None:
    L += ['### Conditional association (no learned model): y24 ~ logit p_arith + z + |z|, z = side-aligned past return / its SD', '',
          '| Quarter | Horizon of z | Rows | coef z (direction) [trader] [day] | coef abs z (magnitude) [trader] [day] |', '|---|---|---|---|---|']
    for _, r in strat.iterrows():
        L.append(f'| {r.period} | {r.horizon} | {r.rows:,} | {r.coef_direction:+.3f} [{r.coef_direction_lo_trader:+.3f}, {r.coef_direction_hi_trader:+.3f}] '
                 f'[{r.coef_direction_lo_day:+.3f}, {r.coef_direction_hi_day:+.3f}] | {r.coef_magnitude:+.3f} [{r.coef_magnitude_lo_trader:+.3f}, '
                 f'{r.coef_magnitude_hi_trader:+.3f}] [{r.coef_magnitude_lo_day:+.3f}, {r.coef_magnitude_hi_day:+.3f}] |')
    L.append('')
if srates is not None:
    L += ['### y24 rate by p_arith band and tercile of the side-aligned past return (weighted)', '',
          '| Quarter | Horizon | p_arith band | Rows | Against (lowest third) | Middle | With (highest third) |', '|---|---|---|---|---|---|---|']
    for _, r in srates.iterrows():
        L.append(f'| {r.period} | {r.horizon} | {r.p_arith_band} | {r.rows:,} | {r["rate against the position (lowest third)"]:.3f} '
                 f'(p {r["mean p_arith against the position (lowest third)"]:.3f}) | {r["rate middle third"]:.3f} (p {r["mean p_arith middle third"]:.3f}) | '
                 f'{r["rate with the position (highest third)"]:.3f} (p {r["mean p_arith with the position (highest third)"]:.3f}) |')
open(f'{R}/tables.md', 'w').write('\n'.join(L) + '\n')


# ---------- paper.json ----------
def sc_d(t, f, m, sub='all'):
    r = S(t, f, m, sub)
    return {k: [round(float(r[k]), 4), round(float(r[f'{k}_lo']), 4), round(float(r[f'{k}_hi']), 4)] for k in ('auroc', 'logloss', 'brier')} | \
        dict(auroc_day_ci=[round(float(r.auroc_lo_day), 4), round(float(r.auroc_hi_day), 4)])


def g_d(t, a, b, sub='all'):
    g = G(t, a, b, sub)
    return dict(brier_skill=[round(float(g.brier_skill), 4), round(float(g.brier_skill_lo), 4), round(float(g.brier_skill_hi), 4)],
                brier_skill_day_ci=[round(float(g.brier_skill_lo_day), 4), round(float(g.brier_skill_hi_day), 4)],
                brier_skill_week_ci=[round(float(g.brier_skill_lo_week), 4), round(float(g.brier_skill_hi_week), 4)],
                d_auroc=[round(float(g.d_auroc), 4), round(float(g.d_auroc_lo), 4), round(float(g.d_auroc_hi), 4)],
                d_auroc_day_ci=[round(float(g.d_auroc_lo_day), 4), round(float(g.d_auroc_hi_day), 4)])


paper = dict(
    question='Does market information, including the technical indicators traders use, improve the prediction of GMX liquidation '
             'beyond the position, state and trader record, and is any gain directional?',
    data=dict(period='development H2 2024; rows and split of ../liquidation_hazard', rows=prep['rows'],
              train_rows=san['y24']['train_rows'], test_rows=san['y24']['test_rows'], test_days=san['y24']['test_days'],
              test_weeks=san['y24']['test_weeks'], market_cut='candle ends 2024-06-28T00:00Z..2025-01-01T00:00Z, 269,281 minutes per asset',
              groups=dict(Mdir=len(MDIR), Mmag=len(MMAG), Mdir_long=len(MDIR_LONG))),
    sanity=dict(baseline_preds_max_abs_diff={t: {k: v for k, v in san[t].items() if k.startswith('max_abs_diff')} for t in ('y24', 'y_ep')},
                features_vs_klines={s: prep[f'{s}_vs_klines'] for s in ('BTCUSDT', 'ETHUSDT')},
                max_candle_end_minus_t_src_ms=prep['max_candle_end_minus_t_src_ms'],
                frozen24_train=prep['frozen24_train'], frozen24_test=prep['frozen24_test']),
)
for t in sc:
    paper[f'scores_{t}'] = {f'{f}/{m}': sc_d(t, f, m) for f, m in (k.split('|') for k in SETS_SHOW)}
    paper[f'scores_in_band_{t}'] = {f'{f}/{m}': sc_d(t, f, m, 'in_band') for f, m in (k.split('|') for k in SETS_SHOW)}
    gg = {}
    for m in ('hgb', 'logistic'):
        for a, b in COMP:
            for sub in ('all', 'in_band'):
                if G(t, f'{a} / {m}', f'{b} / {m}', sub) is not None:
                    gg[f'{a} over {b} / {m} / {sub}'] = g_d(t, f'{a} / {m}', f'{b} / {m}', sub)
        for a in ('A+S+T', 'A+S+T+Mdir', 'A+S+T+Mall', 'A+S+T+Mdir_long'):
            for sub in ('all', 'in_band'):
                gg[f'{a} over arith_cal / {m} / {sub}'] = g_d(t, f'{a} / {m}', 'arith_cal / logistic', sub)
    paper[f'gains_{t}'] = gg
    if t in im:
        d = im[t]
        paper[f'importance_groups_{t}'] = {f'{r.features}/{r.model}/{r["name"]}': round(float(r.logloss_increase), 5) for _, r in d[d.level == 'group'].iterrows()}
if dirn is not None:
    paper['direction'] = {f'{r.asset}/{r.horizon_min}/{r.score}': dict(auroc=[round(r.auroc, 4), round(r.auroc_lo, 4), round(r.auroc_hi, 4)],
                                                                      accuracy=[round(r.accuracy, 4), round(r.accuracy_lo, 4), round(r.accuracy_hi, 4)],
                                                                      d_accuracy_vs_majority=[round(r.d_accuracy_vs_majority, 4), round(r.d_accuracy_vs_majority_lo, 4),
                                                                                              round(r.d_accuracy_vs_majority_hi, 4)],
                                                                      up_share_test=round(r.up_share_test, 4)) for _, r in dirn.iterrows()}
    paper['direction_info'] = dinfo
if strat is not None:
    paper['conditional_association'] = strat.round(4).to_dict(orient='records')
json.dump(paper, open(f'{HERE}/paper.json', 'w'), indent=1, default=float)
print('\n'.join(L[:60]))
