"""results.json from trials.csv, work/effective_trials.json (builder's 103 arms) and work/effective_trials_all.json (159 arms).
Expected maximum of N independent N(0, se^2) differences under the null, se = 0.64 points (the paper's standard error of the
headline G1 - cap difference): E[max] = se * integral of x d(Phi(x)^N), by numerical integration.
python3 -B summarize.py"""
import json, os
import numpy as np, pandas as pd
from scipy.stats import norm
HERE = os.path.dirname(os.path.abspath(__file__))
T = pd.read_csv(f'{HERE}/trials.csv'); D = T[T.distinct]
e103 = json.load(open(f'{HERE}/work/effective_trials.json')); eall = json.load(open(f'{HERE}/work/effective_trials_all.json'))
x = np.linspace(-8, 8, 160001)
def emax(n):
    return float(np.trapezoid(x * n * norm.pdf(x) * norm.cdf(x) ** (n - 1), x))
SE = 0.64
def pick(e):
    return {k: dict(point=round(e[k], 2), ci95=[round(v, 2) for v in e['intervals'][k]['reported']], wider=e['intervals'][k]['wider'])
            for k in ('nyholt', 'li_ji', 'galwey', 'simpleM_995')} | {
            f'clusters_rho{c}': dict(point=e['clusters'][c], ci95=e['intervals'][f'clusters_{c}']['reported']) for c in ('0.99', '0.95', '0.9', '0.8', '0.5')} | {
            'M': e['M'], 'dropped_zero_variance': e['dropped_zero_variance']}
tq = D[D.period.str.startswith('test quarter')]
hurdle = {f'N={n}': dict(expected_max_z=round(emax(n), 3), expected_max_points=round(SE * emax(n), 2)) for n in (8, 14, 18, 30, 52, 56, 100, 103, 159, 1125)}
res = dict(
    task='trial_register',
    files=dict(trials=f'{HERE}/trials.csv', builder=f'{HERE}/build_register.py', policy_headlines=f'{HERE}/work/policy_arm_headlines.csv',
               effective_all=f'{HERE}/work/effective_trials_all.json', effective_builder=f'{HERE}/work/effective_trials.json',
               summary=f'{HERE}/work/register_summary.json'),
    counts=dict(rows=int(len(T)), distinct=int(len(D)), rescores_or_duplicates=int((~T.distinct).sum()),
                distinct_excluding_feature_screens=int((D.kind != 'screen').sum()),
                by_kind=D.kind.value_counts().to_dict(), by_study=D.study.value_counts().to_dict(),
                by_study_family={f'{s} | {f}': int(n) for (s, f), n in D.groupby(['study', 'family']).size().items()},
                in_paper=D.in_paper.value_counts().to_dict(),
                in_paper_by_study={s: g.in_paper.value_counts().to_dict() for s, g in D.groupby('study')},
                test_quarter_policy_arms=dict(distinct_incl_R0=int(len(tq)), builder=int(tq.study.str.startswith('liquidation_policy').sum()),
                                              midterm_followups=int(tq.study.str.startswith('midterm_followups').sum()))),
    paper_counts_check={'107 policy arms (7_progress.tex)': '104 distinct arms (103 policies + R0) in frontier.csv + frontier_extra.csv; the 107 counts rows, with R0 listed 4 times (cap, g1, g2, g3 families)',
                        '21 model fits': 'reproduced: liquidation_hazard/results/fits.csv has 21 fits (3 targets x 7); the 3 unfitted formula rows and 21 embargo refits are not in that count',
                        '51 rule arms on the development half-year': 'not traced: liquidation_engine holds 33 configurations (31 policies, R0, R0r) + 5 open-price variants = 38; R6_chance has 10 seeds'},
    effective_trials=dict(outcome='per-episode liquidations avoided (R0 minus arm), trader-capped weighted Pearson correlation; intervals = wider of trader and day bootstraps (200 draws each)',
                          all_159_policy_arms=pick(eall['dL_all_test_quarter_policy_arms']),
                          all_excluding_chance_oracle=pick(eall['dL_all_excluding_chance_oracle']),
                          gates_only_72=pick(eall['dL_gates_only_all']),
                          builder_103_arms=pick(e103['dL_avoided_103']),
                          builder_103_levels_L=pick(e103['L_levels_all_104']),
                          builder_103_destroyed_dD=pick(e103['dD_destroyed_avoided_103'])),
    null_hurdle=dict(se_points=SE, note='expected best of N independent null differences with the headline standard error', table=hurdle),
    reproduction=eall['meta']['reproduction'])
json.dump(res, open(f'{HERE}/results.json', 'w'), indent=1, default=str)
print(json.dumps({k: res[k] for k in ('counts', 'paper_counts_check', 'null_hurdle')}, indent=1, default=str)[:6000])
for k, v in res['effective_trials'].items():
    if isinstance(v, dict): print(k, {kk: (vv['point'], vv.get('ci95')) for kk, vv in v.items() if isinstance(vv, dict)})
