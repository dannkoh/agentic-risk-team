"""Verifier: re-run the builder's run_arms.py code (unchanged, imported) on a 12-shard subset and compare row by row
with the stored parts. Writes verify/rerun/shard-*.parquet. At most 2 workers."""
import glob, os, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import run_arms  # noqa: E402

ARMS = ['as_traded', 'stop', 'cppi_g5_T120', 'random_g5x1_s0', 'random_g5x1_s7', 'const_q0.97', 'size_m1', 'cushion_M50',
        'cppi_g5_T1124', 'cppi_g5_T5']
SHARDS = sorted(glob.glob(run_arms.EPISODES + '/episodes-*.pkl'))[::9][:12]

if __name__ == '__main__':
    out = os.path.join(HERE, 'verify', 'rerun'); os.makedirs(out, exist_ok=True)
    t0 = time.time()
    with ProcessPoolExecutor(2, initializer=run_arms._load, initargs=(os.path.join(HERE, 'match.json'),)) as pool:
        fs = [pool.submit(run_arms._shard, (p, ARMS, out)) for p in SHARDS
              if not os.path.exists(f"{out}/shard-{os.path.basename(p).split('-')[1].split('.')[0]}.parquet")]
        for f in as_completed(fs):
            print(f.result(), round(time.time() - t0), flush=True)
