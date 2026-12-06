"""Collect score.py / extra.py outputs into results.json (no computation beyond reading the CSVs and JSONs)."""
import json
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = ['arith_cal', 'logistic', 'hgb_leaf100', 'hgb_leaf500', 'hgb_leaf5690']
HGBS = MODELS[2:]


def iv(r, c):
    return dict(point=float(r[c]), ci=[float(r[f'{c}_lo']), float(r[f'{c}_hi'])], wider=r.get(f'{c}_wider'),
                ci_trader=[float(r[f'{c}_trader_lo']), float(r[f'{c}_trader_hi'])] if f'{c}_trader_lo' in r else None,
                ci_day=[float(r[f'{c}_day_lo']), float(r[f'{c}_day_hi'])] if f'{c}_day_lo' in r else None)


def block(tag):
    sc = pd.read_csv(f'{HERE}/scores{tag}.csv')
    pr = pd.read_csv(f'{HERE}/paired{tag}.csv')
    gp = pd.read_csv(f'{HERE}/gaps{tag}.csv').set_index('model')
    cb = pd.read_csv(f'{HERE}/calibration{tag}.csv')
    fits = pd.read_csv(f'{HERE}/work/fits{tag}.csv').set_index('name')
    ex = json.load(open(f'{HERE}/extra{tag}.json'))
    src = dict(scores=f'scores{tag}.csv', paired=f'paired{tag}.csv', gaps=f'gaps{tag}.csv', calibration=f'calibration{tag}.csv',
               fits=f'work/fits{tag}.csv', extra=f'extra{tag}.json', val_curves=f'work/val_curve_hgb_leaf*{tag}.csv')
    out = dict(sources=src, models={}, test_vs_logistic={}, validation_vs_logistic={}, leaf_contrasts=ex['contrasts'],
               selection_optimism=ex['selection_optimism'])
    for k in MODELS:
        r_te = sc[(sc.split == 'test') & (sc.subset == 'all') & (sc.model == k)].iloc[0].to_dict()
        r_va = sc[(sc.split == 'validation') & (sc.subset == 'all') & (sc.model == k)].iloc[0].to_dict()
        c_te = cb[(cb.split == 'test') & (cb.model == k)].iloc[0].to_dict()
        c_va = cb[(cb.split == 'validation') & (cb.model == k)].iloc[0].to_dict()
        g = gp.loc[k].to_dict()
        f = fits.loc[k].to_dict()
        m = dict(test=dict(auroc=iv(r_te, 'auroc'), logloss=iv(r_te, 'logloss'), brier=iv(r_te, 'brier')),
                 validation=dict(auroc=iv(r_va, 'auroc'), logloss=iv(r_va, 'logloss'), brier=iv(r_va, 'brier')),
                 calibration_test=dict(slope=dict(point=c_te['slope'], ci=[c_te['slope_lo'], c_te['slope_hi']], wider=c_te['slope_wider']),
                                       intercept=c_te['intercept'], ece10=c_te['ece'], mean_pred=c_te['mean_pred'], base_rate=c_te['base_rate']),
                 calibration_validation=dict(slope=dict(point=c_va['slope'], ci=[c_va['slope_lo'], c_va['slope_hi']], wider=c_va['slope_wider']),
                                             ece10=c_va['ece'], mean_pred=c_va['mean_pred'], base_rate=c_va['base_rate']),
                 gap_logloss_test_minus_val=dict(point=g['gap_logloss'], ci=[g['gap_logloss_lo'], g['gap_logloss_hi']], wider=g['gap_logloss_wider']),
                 fit=dict(val_logloss_at_choice=f['val_logloss'], fit80_logloss=f['fit80_logloss'], train_logloss=f['train_logloss']))
        if k != 'arith_cal':
            m['test']['brier_skill_vs_arith_cal'] = iv(r_te, 'brier_skill_vs_arith_cal')
            m['validation']['brier_skill_vs_arith_cal'] = iv(r_va, 'brier_skill_vs_arith_cal')
        if k != 'logistic':
            m['gap_logloss_minus_logistic_gap'] = dict(point=g['gap_logloss_minus_logistic'],
                                                       ci=[g['gap_logloss_minus_logistic_lo'], g['gap_logloss_minus_logistic_hi']],
                                                       wider=g['gap_logloss_minus_logistic_wider'])
        if k.startswith('hgb'):
            m['fit'].update(iterations=int(f['iterations']), iteration_cap=int(f['cap']), total_leaves=int(f['total_leaves']),
                            mean_leaves_per_tree=f['mean_leaves_per_tree'], min_samples_leaf=int(f['min_samples_leaf']),
                            leaf_share_of_train_rows=f['leaf_share_of_train_rows'])
        else:
            m['fit'].update(C=f['C'], n_params=int(f['n_params']))
        out['models'][k] = m
    for split, key in (('test', 'test_vs_logistic'), ('validation', 'validation_vs_logistic')):
        for h in HGBS:
            for sub in pr[(pr.split == split)].subset.unique():
                r = pr[(pr.split == split) & (pr.subset == sub) & (pr.a == h) & (pr.b == 'logistic')].iloc[0].to_dict()
                out[key].setdefault(h, {})[sub] = dict(d_auroc=iv(r, 'd_auroc'), d_logloss=iv(r, 'd_logloss'), d_brier=iv(r, 'd_brier'),
                                                       brier_skill_over_logistic=dict(point=r['brier_skill'], ci=[r['brier_skill_lo'], r['brier_skill_hi']],
                                                                                      wider=r['brier_skill_wider']))
    return out


res = dict(
    task='model_capacity: HGB A+S+T for y24 refitted with min_samples_leaf 500 and 5,690 beside the leaf-100 paper model and the logistic A+S+T',
    folder=HERE,
    conventions=dict(weights='w (rows.parquet), as fit_models.py', draws=200,
                     intervals='95% percentile; trader bootstrap (test seed 0 = fit_models draws; validation seed 2) and calendar-day '
                               'bootstrap (test seed 1; validation seed 3); the wider of the two is reported as ci',
                     test_rows=86032, test_traders=9176, test_days=92, val_rows=23615, val_traders=4668,
                     test_period='2024-10-01 .. 2024-12-31', train_and_validation_period='2024-07-01 .. 2024-09-30',
                     validation='20% of training traders held out (seed 5), same calendar quarter as the fit rows; it chose the '
                                'iteration count / C, so validation losses are minima over the curve'),
    main_cap600=block(''),
    sensitivity_cap3000=block('_cap3000'),
    verdict=dict(
        trees_validation_advantage_survives_on_test=False,
        at_any_leaf_size=False,
        summary='On validation (held-out training traders, same quarter) every tree beats the logistic A+S+T on AUROC, log loss '
                'and Brier with intervals excluding zero. On the test quarter no leaf size (100, 500, 5,690; iteration cap 600 or '
                '3,000) beats the logistic on any whole-quarter metric: AUROC differences are within +-0.0015 with intervals '
                'spanning zero, log loss and Brier are equal or worse. The loss of advantage (test difference minus validation '
                'difference in log loss) is +0.016 to +0.022 with intervals excluding zero at every leaf size, and is not '
                'reduced by larger leaves (leaf 5,690 minus leaf 100: -0.0022 [-0.0064, +0.0015]). Larger leaves do not fix the '
                'test overconfidence either (calibration slope 0.76-0.79 vs logistic 0.96). The only tree edge that survives is '
                'ranking inside the 1-30% first-passage band (dAUROC +0.029 to +0.037, intervals excluding zero at all leaf sizes), '
                'where log loss and Brier remain indistinguishable from the logistic.'),
    reproduction=json.load(open(f'{HERE}/work/reproduction_checks.json')),
    meta=json.load(open(f'{HERE}/work/score_meta.json')),
)
json.dump(res, open(f'{HERE}/results.json', 'w'), indent=1, default=lambda o: None if o != o else o)
print('wrote results.json')
