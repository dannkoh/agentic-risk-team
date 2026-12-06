"""Write results.md from side_by_side.csv, scores_long.csv and reproduction.csv. Every number in the page is read from those files by this
script. Run after collect.py and reproduce.py. Standard library only. Usage: python3 -B make_results.py"""
import csv
import glob
import json
import os
import re
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{HERE}/out'
EXP = os.environ.get('EXP_ROOT', os.path.abspath(f'{HERE}/../..'))


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


with open(f'{HERE}/side_by_side.csv') as f:
    SIDE = list(csv.DictReader(f))
with open(f'{HERE}/reproduction.csv') as f:
    REP = list(csv.DictReader(f))
with open(f'{HERE}/scores_long.csv') as f:
    LONG = {(r['study'], r['target'], r['features'], r['model'], r['scored_on'], r['split'], r['subset']): r for r in csv.DictReader(f)}
IDX = {(r['study'], r['target'], r['features'], r['model'], r['scored_on'], r['subset']): r for r in SIDE}


def n(v, d=3, sign=False):
    v = fl(v)
    if v is None or v != v:
        return ''
    return f'{v:+.{d}f}' if sign else f'{v:.{d}f}'


def g(key, col, d=3, sign=False):
    return n(IDX[key][col], d, sign)


def iv(r, name, kind, d=3):
    lo, hi = r.get(f'{name}_{kind}_lo', ''), r.get(f'{name}_{kind}_hi', '')
    return f'{n(lo, d, True)}, {n(hi, d, True)}' if lo != '' else ''


def both(r, name, d=3):
    a, b = iv(r, name, 'trader', d), iv(r, name, 'day', d)
    return f't {a}; d {b}' if a else ''


def excl(r, name):
    """Whether both intervals of a named quantity lie above zero."""
    lo = [fl(r.get(f'{name}_trader_lo')), fl(r.get(f'{name}_day_lo'))]
    return all(x is not None and x > 0 for x in lo)


def table(head, rows):
    s = '| ' + ' | '.join(head) + ' |\n|' + '---|' * len(head) + '\n'
    return s + ''.join('| ' + ' | '.join(str(x) for x in r) + ' |\n' for r in rows)


MAIN = [('tree gate', ('hazard', 'y24', 'A+S+T', 'hgb', 'y24')), ('logistic gate', ('hazard', 'y24', 'A+S+T', 'logistic', 'y24')),
        ('position-only gate', ('hazard', 'y24', 'A', 'logistic', 'y24')), ('barrier gate', ('barrier', 'y24', 'p_arith', 'formula', 'y24')),
        ('half-loss gate on the half-loss label', ('hazard', 'y_half', 'A+S+T', 'hgb', 'y_half')), ('barrier on the half-loss label', ('barrier', 'y_half', 'p_arith', 'formula', 'y_half')),
        ('collateral-weighted', ('collateral', 'y24', 'A+S+T', 'hgb_collateral_weighted', 'y24')),
        ('tree gate on the fixed-position label', ('hazard', 'y24', 'A+S+T', 'hgb', 'y_frozen24')), ('logistic gate on the fixed-position label', ('hazard', 'y24', 'A+S+T', 'logistic', 'y_frozen24')),
        ('position-only gate on the fixed-position label', ('hazard', 'y24', 'A', 'logistic', 'y_frozen24')), ('barrier on the fixed-position label', ('barrier', 'y_frozen24', 'p_arith', 'formula', 'y_frozen24'))]


def main_auroc(sub):
    rows = []
    for name, k in MAIN:
        r = IDX[k + (sub,)]
        rows.append([name, n(r['auroc_train']), n(r['auroc_validation']), n(r['auroc_ts_september']), n(r['auroc_test']),
                     n(r['barrier_auroc_train']), n(r['barrier_auroc_validation']), n(r['barrier_auroc_ts_september']), n(r['barrier_auroc_test']),
                     n(r['lead_validation'], 3, True), n(r['lead_ts_september'], 3, True), n(r['lead_test'], 3, True), both(r, 'lead_test')])
    return table(['Model', 'AUROC train', 'validation', 'September', 'test', 'Barrier train', 'validation', 'September', 'test', 'Lead validation', 'September', 'test', 'Lead test, 95% trader and day'], rows)


def main_decay(sub):
    rows = []
    for name, k in MAIN:
        r = IDX[k + (sub,)]
        rows.append([name, n(r['train_minus_validation'], 3, True), n(r['validation_minus_test'], 3, True), n(r['barrier_validation_minus_test'], 3, True), n(r['excess_decay'], 3, True),
                     both(r, 'excess_decay'), n(r['accuracy_validation']), n(r['barrier_accuracy_validation']), n(r['majority_accuracy_validation']),
                     n(r['accuracy_test']), n(r['barrier_accuracy_test']), n(r['majority_accuracy_test'])])
    return table(['Model', 'Train minus validation', 'Validation minus test', 'Barrier validation minus test', 'Excess decay', 'Excess decay, 95% trader and day',
                  'Accuracy validation', 'Barrier', 'Majority', 'Accuracy test', 'Barrier', 'Majority'], rows)


def study_table(study):
    rows = []
    keys = []
    for r in SIDE:
        if r['study'] == study and r['subset'] == 'all':
            keys.append((r['target'], r['features'], r['model'], r['scored_on']))
    for t, f_, m, lab in keys:
        a, b = IDX[(study, t, f_, m, lab, 'all')], IDX[(study, t, f_, m, lab, 'in_band')]
        it = a['iterations'] if a['iterations'] != '' else a['C']
        it = it.split('.')[0] if a['iterations'] != '' else it
        rows.append([f'{t} on {lab}' if t != lab else lab, f_, m, it, n(a['auroc_train']), n(a['auroc_validation']), n(a['auroc_ts_september']), n(a['auroc_test']),
                     n(a['barrier_auroc_validation']), n(a['barrier_auroc_ts_september']), n(a['barrier_auroc_test']), n(a['lead_validation'], 3, True), n(a['lead_test'], 3, True), both(a, 'lead_test'),
                     n(a['excess_decay'], 3, True), iv(a, 'excess_decay', 'day'), n(b['auroc_validation']), n(b['auroc_test']), n(b['barrier_auroc_test']), n(b['lead_test'], 3, True), iv(b, 'lead_test', 'day'),
                     n(a['accuracy_test']), n(a['barrier_accuracy_test']), n(a['majority_accuracy_test'])])
    return table(['Label', 'Features', 'Model', 'Iterations or C', 'AUROC train', 'validation', 'September', 'test', 'Barrier validation', 'September', 'test', 'Lead validation', 'Lead test',
                  'Lead test intervals', 'Excess decay', 'Day interval', 'Band AUROC validation', 'Band test', 'Band barrier test', 'Band lead test', 'Band day interval', 'Accuracy test', 'Barrier', 'Majority'], rows)


STUDIES = [
    ('hazard', 'liquidation_hazard/fit_models.py', 'y24, y_ep and y_half on A, A+S and A+S+T with logistic and trees, plus the one-input recalibrated barrier, and the fixed-position label fitted directly as market128 did. Models fitted on y24 are also scored on the fixed-position label, as the paper\'s model table does.'),
    ('hazard_embargo', 'liquidation_hazard/fit_models.py embargo', 'The same fits with training episodes that end after 2024-09-30 dropped. There is no time split here.'),
    ('capacity', 'model_capacity/fit.py', 'y24 trees on A+S+T with larger leaves and a 3,000-iteration cap. Leaf 100 at cap 600 is the hazard tree. Leaf 500 stops below 600 iterations, so its two caps are one fit.'),
    ('collateral', 'collateral_gate/fit_gc.py', 'y24 trees on A+S+T fitted with weights w times collateral. Selection uses the collateral weights and scoring here uses w like every other row.'),
    ('stops', 'liquidation_stops/fit_models.py', 'The resting-order block O over A and over A+S+T.'),
    ('market128', 'market128/fit.py', 'The 128 shared market features and their shuffled copies on y24 and the fixed-position label. The logistic rows are the unstable fits discussed in reproduction.md.'),
    ('liq_market', 'liquidation_market/fit_market.py', 'The market blocks over the hazard features with the time-shift, day-open and shuffle placebos. Its y_frozen24 is its own Binance touch label with censored rows dropped, and never met the test quarter. The logistic rows ran on the Mac that produced the published run.'),
    ('regime', 'feature_families/regime/evaluate.py', 'The regime block. A, A+S+T and y_ep A are the hazard rows and are not refitted.'),
    ('crowding', 'feature_families/crowding/evaluate.py', 'The crowding block and its two shuffles. A, A+S+T and y_ep A are the hazard rows and are not refitted.'),
    ('isolation', 'liquidation_isolation/t4_placebo.py', 'A+S+T with the S+T block of the training rows shuffled within formula decile and day. Test rows keep their own S+T, while train, validation and September rows are the shuffled ones.'),
    ('path', 'feature_families/path/evaluate.py, confirm fits', 'y24 trees on A, the base path columns and one screened composite. The experiment stopped before scoring any on the test quarter, so these have no test column.'),
    ('path_base', 'feature_families/path/evaluate.py, base fit', 'The A+path fit the confirm fits are measured against. No test column.'),
    ('persistence', 'trader_persistence/p3_predict.py', 'Three episode labels on six trader-history feature sets. One row per episode, and the barrier is p_arith at the first decision, so it only speaks to liq. Its lead on reached and big_loss is not model edge over a forecast of that event.'),
]

cfg = defaultdict(set)
for r in SIDE:
    cfg[r['study']].add(r['tag'])
rep_by = defaultdict(list)
for r in REP:
    rep_by[r['study']].append(r)
A = lambda s, t, f_, m, lab, sub: (s, t, f_, m, lab, sub)
TREE, LOGI, POS = ('hazard', 'y24', 'A+S+T', 'hgb', 'y24'), ('hazard', 'y24', 'A+S+T', 'logistic', 'y24'), ('hazard', 'y24', 'A', 'logistic', 'y24')
BAR = ('barrier', 'y24', 'p_arith', 'formula', 'y24')
tree, tree_b = IDX[TREE + ('all',)], IDX[TREE + ('in_band',)]
logi, logi_b = IDX[LOGI + ('all',)], IDX[LOGI + ('in_band',)]
pos, pos_b = IDX[POS + ('all',)], IDX[POS + ('in_band',)]
bar, bar_b = IDX[BAR + ('all',)], IDX[BAR + ('in_band',)]
fro = IDX[('hazard', 'y24', 'A+S+T', 'hgb', 'y_frozen24', 'all')]
frb = IDX[('barrier', 'y_frozen24', 'p_arith', 'formula', 'y_frozen24', 'all')]
fitfro = IDX[('hazard', 'y_frozen24', 'A+S+T', 'hgb', 'y_frozen24', 'all')]

# how often a model clears the barrier on the test quarter, y24 label, hazard-frame models fitted on the label, no placebos
y24_rows = [r for r in SIDE if r['study'] in ('hazard', 'stops', 'market128', 'liq_market', 'regime', 'crowding', 'capacity', 'collateral') and r['target'] == 'y24' and r['scored_on'] == 'y24'
            and r['test_scored'] == 'True' and 'placebo' not in r['note'] and r['features'] != 'arith_cal'
            and not (r['study'] == 'liq_market' and r['features'] in ('A', 'A+S+T')) and r['model'] != 'hgb_leaf500_cap3000']
ya, yb = [r for r in y24_rows if r['subset'] == 'all'], [r for r in y24_rows if r['subset'] == 'in_band']
ca, cb = sum(excl(r, 'lead_test') for r in ya), sum(excl(r, 'lead_test') for r in yb)
best = max(ya, key=lambda r: fl(r['lead_test']))
bestb = max(yb, key=lambda r: fl(r['lead_test']))
decay_pos = sum(excl(r, 'excess_decay') for r in ya)


def row_line(k, sub='all', col='auroc_test'):
    return n(IDX[k + (sub,)][col])


pl = [('crowding, real block', ('crowding', 'y24', 'A+crowding', 'hgb', 'y24')), ('crowding, shuffled within day, asset and side', ('crowding', 'y24', 'A+crowding shuffled (day x asset x side)', 'hgb', 'y24')),
      ('crowding, shuffled within period, asset and side', ('crowding', 'y24', 'A+crowding shuffled (period x asset x side)', 'hgb', 'y24')),
      ('regime, real block', ('regime', 'y24', 'A+R', 'hgb', 'y24')), ('regime, shuffled', ('regime', 'y24', 'A+R placebo', 'hgb', 'y24')),
      ('directional market block over A+S+T', ('liq_market', 'y24', 'A+S+T+Mdir', 'hgb', 'y24')), ('the same, shifted 7 days', ('liq_market', 'y24', 'A+S+T+Mdir | shift 7d', 'hgb', 'y24')),
      ('the same, shuffled within day, asset and side', ('liq_market', 'y24', 'A+S+T+Mdir | shuffled in day x asset x side', 'hgb', 'y24')),
      ('128 market features over A+S+T', ('market128', 'y24', 'A+S+T+M', 'hgb', 'y24')), ('the same, shuffled', ('market128', 'y24', 'A+S+T+M placebo', 'hgb', 'y24')),
      ('A+S+T, the tree gate', TREE), ('A+S+T with S+T shuffled in training, seed 0', ('isolation', 'y24', 'A+S+T placebo', 'hgb_seed0', 'y24')),
      ('resting orders O over A+S+T', ('stops', 'y24', 'A+S+T+O', 'hgb', 'y24')), ('resting orders O over A', ('stops', 'y24', 'A+O', 'hgb', 'y24')), ('A alone, trees', ('hazard', 'y24', 'A', 'hgb', 'y24'))]
pl_rows = []
for name, k in pl:
    a, b = IDX[k + ('all',)], IDX[k + ('in_band',)]
    pl_rows.append([name, a['iterations'].split('.')[0], n(a['auroc_validation']), n(a['auroc_ts_september']), n(a['auroc_test']), n(a['lead_test'], 3, True), iv(a, 'lead_test', 'day'),
                    n(b['auroc_validation']), n(b['auroc_ts_september']), n(b['auroc_test']), n(b['lead_test'], 3, True), iv(b, 'lead_test', 'day')])
cap_rows = []
for name, k in [('leaf 100, cap 600, the tree gate', TREE)] + [(f'leaf {l}, cap {c}', ('capacity', 'y24', 'A+S+T', f'hgb_leaf{l}_cap{c}', 'y24')) for l, c in ((100, 3000), (500, 600), (5690, 600), (5690, 3000))]:
    a, b = IDX[k + ('all',)], IDX[k + ('in_band',)]
    cap_rows.append([name, a['iterations'].split('.')[0], n(a['auroc_train']), n(a['auroc_validation']), n(a['auroc_ts_september']), n(a['auroc_test']), n(a['lead_test'], 3, True), n(b['auroc_test']), n(b['lead_test'], 3, True)])

new_test = [r for r in SIDE if r['test_scored'] == 'True' and r['test_published'] == 'False']
new_by = Counter((r['study'], r['subset']) for r in new_test)
never = sorted({r['tag'] for r in SIDE if r['test_scored'] == 'False'})
never_by = Counter(t.split('__')[0] for t in never)
rep_bad = [r for r in REP if r['match'] == 'False']
pct = LONG[('hazard', 'y24', 'A+S+T', 'hgb', 'y24', 'test_fit80', 'all')]
refit80 = pct['auroc']
ts_same = LONG[('hazard', 'y24', 'A+S+T', 'hgb', 'y24', 'ts_same_days', 'all')]
ts_same_b = LONG[('hazard', 'y24', 'A+S+T', 'hgb', 'y24', 'ts_same_days', 'in_band')]

with open(f'{EXP}/midterm_followups/market128/verify/v_misc.json') as f:
    MISC = json.load(f)
with open(f'{EXP}/midterm_followups/frozen_label/results.json') as f:
    TEST_DAYS = json.load(f)['meta']['test_days']
with open(f'{EXP}/feature_families/path/work/evaluate.log') as f:
    SCREENED = re.search(r'screened (\d+) composites', f.read()).group(1)
with open(f'{EXP}/midterm_followups/market128/timesplit.csv') as f:
    _ts = next(csv.DictReader(f))
TS_FIT, TS_HELD = int(_ts['fit_rows']), int(_ts['heldout_rows'])
len_tr = int(LONG[('hazard', 'y24', 'A+S+T', 'hgb', 'y24', 'train_refit', 'all')]['rows'])
cap_keys = [('capacity', 'y24', 'A+S+T', f'hgb_leaf{l}_cap{c}', 'y24') for l, c in ((100, 3000), (500, 600), (5690, 600), (5690, 3000))]
cap_move = max(abs(fl(IDX[k + ('all',)]['auroc_test']) - fl(tree['auroc_test'])) for k in cap_keys)
noise_m = []
for jf in glob.glob(f'{HERE}/diag/market128_blas1/*.json'):
    with open(jf) as f:
        a = {(r['scored_on'], r['split'], r['subset']): r['auroc'] for r in json.load(f)['scores']}
    with open(f'{OUT}/{os.path.basename(jf)}') as f:
        b = {(r['scored_on'], r['split'], r['subset']): r['auroc'] for r in json.load(f)['scores']}
    noise_m += [abs(a[k] - b[k]) for k in a if k[1] == 'test' and k[2] in ('all', 'in_band')]
noise_max = max(noise_m) if noise_m else float('nan')
t4_gap = max(abs(float(r['diff'])) for r in REP if r['cause'] == 'formula rank')
prev = {s_: fl(LONG[('hazard', 'y24', 'A+S+T', 'hgb', 'y24', s_, 'all')]['prevalence']) for s_ in ('train_refit', 'test')}

o = []
o.append('# Train, validation and test scores for every liquidation model\n')
o.append('Every number on this page is read by `make_results.py` from `side_by_side.csv`, `scores_long.csv` and `reproduction.csv`, which come from the fits in `out/`. `reproduction.md` holds the comparison with published values and the cause of the logistic differences. `recorded.md` holds the drawdown-line models, which have no train or validation AUROC and no barrier.\n')
o.append('## What was run\n')
o.append(f'We refitted {len({r["tag"] for r in SIDE})} configurations with each experiment\'s own procedure and scored every one on every split beside the barrier probability on the same rows. Trees ran on the cluster, in Slurm jobs 365498 and 365917 and a few gate runs through srun, and they match across machines. Logistic fits ran where their experiment ran, because their stopping point depends on the numerical environment (`reproduction.md`). So `market128` logistic fits ran on the cluster with OpenBLAS at 4 threads and all other logistic fits ran on the Mac. No row from 2025 onwards was read.\n')
rows = []
for s, src, _ in STUDIES:
    rr = rep_by.get(s, [])
    rows.append([s, src, len(cfg[s]), len(cfg[s]) - never_by.get(s, 0), len(rr), sum(r['match'] == 'False' for r in rr)])
o.append(table(['Study', 'Source', 'Configurations', 'Scored on test', 'Published values compared', 'Differ by more than 1e-6'], rows))
o.append(f'\nAcross all sources {len(REP)} published values were compared and {len(rep_bad)} differ. All of those are differences of definition explained in `reproduction.md`, and none is a harness bug. Values that an earlier study carries are counted under that study in the table, so the counts are attributions and not one row per experiment.\n')
o.append('## How to read the columns\n')
o.append('Train is the 80% model on its own rows, so it is an in-sample score of the model that chose the iterations or C and not of the model the paper scores. The full refit on all training rows is `train_refit` in `scores_long.csv`.\n')
o.append('Validation is the 80% model on the held-out 20% of training traders, on the same calendar days as the fit. Iterations and C are chosen on it, so it is mildly optimistic for the model and not for the barrier, which has no fitted parameter.\n')
o.append('September (`ts_september`) is a model fitted on all July and August traders at the iterations or C chosen there and scored on every September row. `ts_same_days`, in `scores_long.csv`, is the July and August fit scored on its held-out traders. Test is the full refit on the October to December quarter, which is the score the paper reports, and `test_fit80` in `scores_long.csv` is the 80% model on the same quarter.\n')
o.append('The barrier is p_arith, a closed-form first-passage probability with no fitted parameter, scored on exactly the same rows, so any change in its score between splits is a change of population. Its AUROC is on the published clip at 1e-6. Lead is the model minus the barrier on one split. `in_band` keeps rows with p_arith in [1%, 30%], which removes the rows the barrier sorts easily, so band scores are lower and band leads larger by construction.\n')
o.append('Train minus validation, validation minus test and the barrier\'s validation minus test are AUROC differences. Excess decay is the model\'s validation minus test less the barrier\'s, which is the validation lead minus the test lead, so a positive value says validation overstated the lead on test. Its interval pairs test draw b with validation draw b as `model_capacity/score.py` does, and since the two draws resample different rows that pairing only combines them. Intervals are the 2.5 and 97.5 percentiles of 200 whole-trader draws (t) and 200 calendar-day draws (d). Test uses the seeds of the published runs.\n')
o.append('Accuracy is the weighted share correct at p >= 0.5 and Majority is always predicting the larger class on those rows. The barrier is not calibrated, so its accuracy at 0.5 mostly measures that, and AUROC does not. All metrics are weighted by w. `test_scored` says whether a row has a test column at all and `test_published` whether a published test AUROC exists for it.\n')
o.append('## Main table\n')
o.append('These are the paper\'s models. All rows.\n')
o.append(main_auroc('all'))
o.append('\nThe band, p_arith in [1%, 30%].\n')
o.append(main_auroc('in_band'))
o.append('\nGaps and accuracy, all rows.\n')
o.append(main_decay('all'))
o.append('\nGaps and accuracy, the band.\n')
o.append(main_decay('in_band'))
o.append('\n## What the table shows for the question asked\n')
o.append(f'On all rows the edge over the barrier is small, and it is already small before the test quarter. The tree gate leads by {n(tree["lead_validation"],3,True)} on validation, {n(tree["lead_ts_september"],3,True)} on September and {n(tree["lead_test"],3,True)} on test (t {iv(tree,"lead_test","trader")}; d {iv(tree,"lead_test","day")}). The logistic gate leads by {n(logi["lead_test"],3,True)} on test and the position-only logistic by {n(pos["lead_test"],3,True)}. Most of the validation lead has gone by September, the first split scored away from the fit\'s episode starts, so the fall is not a fourth-quarter effect alone. A fit of the same size shows this directly, since the July and August tree leads by {fl(ts_same["auroc"]) - fl(ts_same["barrier_auroc"]):+.3f} on its held-out traders on the same days and by {n(tree["lead_ts_september"],3,True)} on September. The excess decay of the tree gate is {n(tree["excess_decay"],3,True)} (t {iv(tree,"excess_decay","trader")}; d {iv(tree,"excess_decay","day")}), which says validation overstates its lead, and {decay_pos} of the {len(ya)} models below have an excess decay with both intervals above zero. At p >= 0.5 the tree gate is right on {n(tree["accuracy_test"])} of test weight against {n(tree["majority_accuracy_test"])} for the majority class, and the logistic gate on {n(logi["accuracy_test"])}.\n')
o.append(f'The picture differs inside the band, where the barrier has little range. There the tree gate has AUROC {n(tree_b["auroc_test"])} against {n(bar_b["auroc_test"])} for the barrier, a lead of {n(tree_b["lead_test"],3,True)} (t {iv(tree_b,"lead_test","trader")}; d {iv(tree_b,"lead_test","day")}), and September agrees at {n(tree_b["lead_ts_september"],3,True)}. The position-only logistic has {n(pos_b["lead_test"],3,True)} there. That lead is ranking inside the band and does not become accuracy at 0.5, where the tree gate scores {n(tree_b["accuracy_test"])} against a majority rate of {n(tree_b["majority_accuracy_test"])}.\n')
fm = IDX[('market128', 'y_frozen24', 'A+S+T+M', 'hgb', 'y_frozen24', 'all')]
fp = IDX[('market128', 'y_frozen24', 'A+S+T+M placebo', 'hgb', 'y_frozen24', 'all')]
o.append(f'On the fixed-position label, which removes what the trader did afterwards, the barrier is hard to beat. The tree gate scores {n(fro["auroc_test"])} against {n(frb["auroc_test"])}, a lead of {n(fro["lead_test"],3,True)}, and a tree fitted directly on that label scores {n(fitfro["auroc_test"])}. Only the market blocks fitted on that label pass it, with A+S+T+M trees at {n(fm["auroc_test"])} on test and {n(fm["auroc_validation"])} on validation and their shuffled copy at {n(fp["auroc_test"])} on test and {n(fp["auroc_validation"])} on validation.\n')
o.append(f'Among the {len(ya)} distinct non-placebo y24 models fitted on the decision rows, {ca} have a test lead whose trader and day intervals both lie above zero on all rows, and {cb} in the band. The largest all-row lead is {n(best["lead_test"],3,True)} ({best["study"]}, {best["features"]}, {best["model"]}) and the largest band lead is {n(bestb["lead_test"],3,True)} ({bestb["study"]}, {bestb["features"]}, {bestb["model"]}). No interval on this page is adjusted for the number of rows.\n')
o.append(f'More capacity does not move the test score. The trees already overfit, with train minus validation at {n(tree["train_minus_validation"],3,True)} for the tree gate against {n(logi["train_minus_validation"],3,True)} for the logistic gate, and larger leaves or a longer cap change the test AUROC by at most {cap_move:.4f}. The table below is y24 on A+S+T. The learning curve is a separate study and is not on this page.\n')
o.append(table(['Trees', 'Iterations', 'AUROC train', 'validation', 'September', 'test', 'Lead test', 'Band test', 'Band lead test'], cap_rows))
A1 = IDX[('hazard', 'y24', 'A', 'hgb', 'y24', 'all')]
ISO = IDX[('isolation', 'y24', 'A+S+T placebo', 'hgb_seed0', 'y24', 'all')]
ISOB = IDX[('isolation', 'y24', 'A+S+T placebo', 'hgb_seed0', 'y24', 'in_band')]
AO = IDX[('stops', 'y24', 'A+S+T+O', 'hgb', 'y24', 'all')]
AOB = IDX[('stops', 'y24', 'A+S+T+O', 'hgb', 'y24', 'in_band')]
o.append(f'\nThe feature blocks are not all alike, and the placebos are the check. Position alone on trees scores {n(A1["lead_test"],3,True)} against the barrier on test. Adding S+T gives {n(tree["lead_test"],3,True)}, and the same fit with S+T shuffled in training gives {n(ISO["lead_test"],3,True)}, or {n(tree_b["lead_test"],3,True)} against {n(ISOB["lead_test"],3,True)} in the band, so S+T carries something. Resting orders over A+S+T give the largest all-row lead at {n(AO["lead_test"],3,True)} and {n(AOB["lead_test"],3,True)} in the band. Crowding, regime and the directional market block score about the same as their shuffled copies on test or below them, even though validation mostly favours the real block, which would fit a block that mostly identifies dates, although this page does not test that. The 128-feature block over A+S+T is the exception, above its shuffled copy on test as well. The table below sets these side by side.\n')
o.append(table(['y24, trees', 'Iterations', 'AUROC validation', 'September', 'test', 'Lead test', 'Day interval', 'Band validation', 'Band September', 'Band test', 'Band lead test', 'Day interval'], pl_rows))
lq = [r for r in SIDE if r['study'] == 'persistence' and r['target'] == 'liq' and r['subset'] == 'all']
lq1 = max(lq, key=lambda r: fl(r['lead_test']))
o.append(f'\nAt the episode level, on `persistence` with the liq label, the barrier at the first decision scores {n(lq1["barrier_auroc_test"])} on test and the best row is {lq1["features"]} {lq1["model"]} at {n(lq1["auroc_test"])}, a lead of {n(lq1["lead_test"],3,True)} (t {iv(lq1,"lead_test","trader")}; d {iv(lq1,"lead_test","day")}). This scores an episode from its first decision, so it answers a different question from the decision rows.\n')
o.append('\nThese are single fits, and this page has no interval on the difference between a real block and its shuffled copy. The stored draws are paired across fits, so that table can be built without refitting. This page does not cover what a gate does to liquidations or collateral, which the replay reports.\n')
o.append('## Per-experiment tables\n')
o.append('Each study has one row per configuration and label. `side_by_side.md` has the same rows with both subsets in full and `side_by_side.csv` has every column.\n')
for s, src, desc in STUDIES:
    o.append(f'### {s}\n\n`{src}`. {desc}\n')
    o.append(study_table(s))
    o.append('')
o.append('## Caveats\n')
cav = [
    'Validation selection. Iterations and C are chosen on the validation rows, so validation scores are mildly optimistic for the fitted models and not for the barrier. Part of any validation lead is this selection.',
    'Train is the 80% model on its own rows, not the model the paper scores. `train_refit` in `scores_long.csv` is that model in sample.',
    f'Validation and test use different models. Validation is the 80% model and test the full refit, so validation minus test mixes the refit with the change of quarter. `test_fit80` separates them, and for the tree gate it scores {n(refit80)} on test against {n(tree["auroc_test"])} for the refit.',
    f'Validation shares calendar days with the fit. Market, regime and crowding features are largely shared across traders at a given time, so a model can learn dates and a held-out trader on the same day does not stop it. September is the date check on the training quarter, and it is not clean either, because periods are set by episode start. `market128/verify/v_misc.json` counts {MISC["timesplit_fit_rows_with_decision_in_September"]:,} July and August fit rows with decisions in September and {100 * MISC["timesplit_sept_rows_on_a_day_also_in_fit_rows"]:.1f}% of September rows on a day also present in the fit rows, so September still flatters date identification.',
    f'Training rows can reach into the test quarter. `market128/verify/v_misc.json` counts {MISC["train_rows_with_t_src_in_Q4"]:,} training rows with a source time in the fourth quarter and {MISC["traders_in_both_periods"]:,} traders in both periods. `hazard_embargo` drops the former.',
    f'The September fit is smaller. It uses episodes from July and August, {TS_FIT:,} fit rows and {TS_HELD:,} held-out rows against {len_tr:,} training rows for the full refit, so a lower September lead can also reflect less data. `ts_same_days` has the same size of fit and removes that part.',
    'Band scores are selected on the barrier. Removing the rows the barrier sorts easily lowers its score by construction, so band leads are larger than all-row leads without implying the model found more. Each study\'s band uses its own barrier, and `persistence` uses the first decision.',
    f'The barrier is not calibrated. Its mean prediction on y24 test rows is {fl(LONG[("hazard", "y24", "A+S+T", "hgb", "y24", "test", "all")]["barrier_mean_pred"]):.3f} against a base rate of {prev["test"]:.3f}, so its accuracy at 0.5 is low for that reason. The one-input recalibration `arith_cal` has nearly the same AUROC and is the calibrated comparison.',
    f'Intervals are not adjusted for the number of rows, and 200 draws make the tails coarse. The day interval is usually the wider one and is the fairer one for market features, because the test quarter has {TEST_DAYS} days. Excess-decay intervals combine resamples of different rows.',
    'Label differs across rows. `y_frozen24` in `hazard`, `stops`, `capacity` and `market128` is `frozen_label/work/frozen_labels.parquet`, the engine replay on all rows. In `liq_market` it is that experiment\'s own Binance touch label with censored rows dropped, so the two are not one column.',
    f'New looks at the test quarter. The rule was no new looks, and {len(new_test)} side-by-side rows have a test score with no published test AUROC to match, counted by study and subset in the table below. Most are the y_frozen24 scores of y24 models and band scores of `persistence`. `test_fit80` and the history subsets are also new test slices for several studies. Those test columns should be read as added looks. {len(never)} configurations have no test column at all, which are {", ".join(f"{k} {v}" for k, v in sorted(never_by.items()))}.',
    f'Logistic fits with market columns are numerically loose. The same convex problem stops at different points under different thread counts or machines, by up to {noise_max:.3f} in test AUROC in `market128`, and the chosen C can flip, so those rows should be read as bands and not digits. `out/` holds the version from each experiment\'s own environment, which reproduces the published value, and `reproduction.md` gives the size of the noise study by study. Neither version is the converged fit, and the converged fits were not scored on the test quarter. The logistic gate itself is stable. Trees are not affected.',
    f'`liq_market` published day intervals use the UTC day of the source time, and the harness uses the day of the episode start, so its day intervals differ from the published ones. `isolation` t4 ranks the barrier by -dist/sigma without the 1e-6 floor, which is why its formula AUROC and leads differ by {t4_gap:.1e}.',
    '`persistence` is one row per episode, weights are p3\'s, and the barrier at the first decision is a 24-hour first passage to liquidation, so its large leads on `reached` and `big_loss` are not edge over a forecast of those events. Only `liq` is comparable. Its published intervals use seed 17 and these use seed 0.',
    '`isolation` rows report train, validation and September on shuffled rows, and test on the rows\' own S+T.',
    f'`path` has no test column, its reproduction is on validation log loss to the five decimals logged, and the {len(cfg["path"])} composites were screened on validation from {SCREENED}.',
    '`regime` and `crowding` do not refit A, A+S+T or y_ep A, which are the hazard rows. `liq_market` refits A and A+S+T and they match hazard.',
    f'One test quarter. Every test score is one quarter, with a y24 base rate of {prev["test"]:.3f} against {prev["train_refit"]:.3f} on training rows, and the barrier also drops from validation to test on all rows, so part of every model\'s decay is shared.',
]
o.append(''.join(f'{i}. {c}\n' for i, c in enumerate(cav, start=1)))
o.append('\nTest scores with no published value, counted by study and subset.\n')
o.append(table(['Study', 'Subset', 'Rows'], [[a, b, c] for (a, b), c in sorted(new_by.items())]))
o.append('\n## Files\n')
o.append('`scores_long.csv` has every label, split, subset and metric. `side_by_side.csv` and `side_by_side.md` have one row per study, target, features, model, label and subset. `reproduction.csv` and `reproduction.md` compare published values. `reproduction_cluster_versions.csv` is the same comparison for the logistic versions first fitted on the cluster, which are kept in `diag/market128_blas1/` and `diag/cluster_logistic/`. `out/` holds the JSON scores and the npz predictions and draws, `collect.py`, `reproduce.py` and `make_results.py` rebuild the tables, and `tools/diag_lbfgs.py` with `diag/*.log` is the logistic diagnostic. The order is collect, reproduce, collect, make_results.\n')
with open(f'{HERE}/results.md', 'w') as f:
    f.write('\n'.join(o))
print('results.md written', len('\n'.join(o)))
