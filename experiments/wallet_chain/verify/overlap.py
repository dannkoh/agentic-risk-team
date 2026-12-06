"""How much of the within-trader chance control is forced to coincide with the rule.

For a trader with m non-first development episodes of which the rule blocks k, the within-trader control blocks a
random k of the same m. When k = m the control is the rule (no freedom); in general the expected overlap is k^2/m.
This script reports, per blocking rule: the share of blocked episodes at forced traders, the expected overlap, the
share of the rule's USD loss avoided that comes from forced traders, and the exact expected 'selected' share of the
rule's effect on total USD loss and on total loss in median-capital units (linear metrics, so the expectation over
random draws is closed-form), overall and among the traders where the control has freedom (k < m).
"""
import os
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
import numpy as np
import pandas as pd

import sys
sys.path.insert(0, REPO_ROOT + '/experiments/wallet_chain')
import chain as C  # noqa: E402  (reads episode_arms.parquet; builds the arms)

b, code, new, T = C.b, C.code, C.new, C.T
loss = b['loss'].to_numpy()
units = loss / C.med_cap[code]
m = np.bincount(code[~new], minlength=T).astype(float)
elig_loss = np.bincount(code[~new], loss[~new], T)
elig_units = np.bincount(code[~new], units[~new], T)

rows = []
for name in ('d: stop + cool-off 72h after a blow-up', 'd: stop + cool-off 7d after a blow-up',
             'e: stop + 30-day loss budget β=0.1', 'bound: stop + no episode after the first blow-up'):
    blk = C.ARMS[name]['blocked'].to_numpy(bool)
    k = np.bincount(code[blk], minlength=T).astype(float)
    touched = k > 0
    forced = touched & (k == m)
    rule_usd = np.bincount(code[blk], loss[blk], T)            # loss removed by the rule, per trader
    rule_u = np.bincount(code[blk], units[blk], T)
    frac = np.divide(k, m, out=np.zeros(T), where=m > 0)
    chance_usd = frac * elig_loss                               # expected loss removed by the within-trader control
    chance_u = frac * elig_units
    free = touched & ~forced
    rows.append(dict(
        rule=name.split(':')[0] + name.split('cool-off')[-1][:4] if 'cool-off' in name else name.split(':')[0],
        traders_touched=int(touched.sum()), forced_traders=int(forced.sum()),
        blocked=int(k.sum()), blocked_at_forced=f'{k[forced].sum() / k.sum():.1%}',
        expected_overlap=f'{(k[touched] ** 2 / m[touched]).sum() / k.sum():.1%}',
        usd_avoided_at_forced=f'{rule_usd[forced].sum() / rule_usd.sum():.1%}',
        selected_usd_all=f'{(rule_usd.sum() - chance_usd.sum()) / rule_usd.sum():.1%}',
        selected_usd_free=f'{(rule_usd[free].sum() - chance_usd[free].sum()) / rule_usd[free].sum():.1%}',
        selected_units_all=f'{(rule_u.sum() - chance_u.sum()) / rule_u.sum():.1%}',
        selected_units_free=f'{(rule_u[free].sum() - chance_u[free].sum()) / rule_u[free].sum():.1%}'))
pd.set_option("display.width", 250); print(pd.DataFrame(rows).T.to_string())

# the same for the capital cap (c): episodes the cap lowered, by trader
c = C.E['cap_loss']
capped = (c['capital'] < c['recorded_capital'] - 1e-9).to_numpy()
k = np.bincount(code[capped], minlength=T).astype(float)
touched = k > 0
forced = touched & (k == m)
print(f"\ncap (c): traders capped {int(touched.sum())}, forced (every non-first episode capped) {int(forced.sum())}; "
      f"capped episodes at forced traders {k[forced].sum() / k.sum():.1%}; expected overlap of the within-trader "
      f"random capping with the rule's episodes {(k[touched] ** 2 / m[touched]).sum() / k.sum():.1%}; "
      f"USD loss removed (b - c) at forced traders {np.bincount(code, loss - c['loss'].to_numpy(), T)[forced].sum() / (loss - c['loss'].to_numpy()).sum():.1%}")
