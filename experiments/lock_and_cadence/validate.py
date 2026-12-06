"""Field-by-field check of the tracked engine against the unmodified pretrade.fast_replay.Replay.

Usage: python -B validate.py PARTS_DIR
For every twin (tracked arm, base arm) pair present, compares every summary() field per episode and prints the
number of episodes compared, the number of mismatching values and the largest absolute difference.
"""
import glob
import sys

import numpy as np
import pandas as pd

PAIRS = [('as_traded', 'base_as_traded'), ('lock', 'base_lock'), ('cppi_gm_d120', 'base_cppi_gm_d120'),
         ('cppi_gm_d5', 'base_cppi_gm_d5'), ('cppi_mon_d15_h15', 'base_cppi_mon_d15_h15'), ('cppi_gate', 'base_cppi_gate')]


def main(parts):
    frames = [pd.read_parquet(p) for p in sorted(glob.glob(f'{parts}/arms-*.parquet'))]
    d = pd.concat(frames, ignore_index=True)
    fields = [c for c in d.columns if c.startswith('v_')]
    ok = True
    for tracked, base in PAIRS:
        a = d[d.arm == tracked].set_index(['account', 'episode'])
        b = d[d.arm == base].set_index(['account', 'episode'])
        if b.empty:
            continue
        a = a.loc[b.index]
        bad, worst = 0, 0.0
        for f in fields:
            x, y = a[f].to_numpy(float), b[f].to_numpy(float)
            same = (x == y) | (np.isnan(x) & np.isnan(y))
            bad += int((~same).sum())
            diff = np.abs(np.nan_to_num(x) - np.nan_to_num(y))
            worst = max(worst, float(diff.max()) if len(diff) else 0.0)
        ok &= bad == 0
        print(f'{tracked:>18} vs {base:<22} episodes {len(b):>6}  fields {len(fields)}  mismatching values {bad}  '
              f'largest abs diff {worst:.3g}')
    print('ALL IDENTICAL' if ok else 'MISMATCH')


if __name__ == '__main__':
    main(sys.argv[1])
