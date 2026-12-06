"""Fit and score one configuration: python -B run.py <study> <index> [smoke], or list them: python -B run.py <study> list.
A study adapter lives in adapters/<study>.py and defines configs() and load(smoke). Finished configurations are skipped."""
import importlib
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402

study_name, what = sys.argv[1], sys.argv[2]
smoke = 'smoke' in sys.argv[3:]
ad = importlib.import_module(f'adapters.{study_name}')
cfgs = ad.configs()
if what == 'list':
    for i, c in enumerate(cfgs):
        print(i, c['tag'])
    sys.exit(0)
c = cfgs[int(what)]
tag = f"{study_name}__{c['tag']}" + ('__smoke' if smoke else '')
if os.path.exists(f'{core.OUT}/{tag}.json'):
    print('done already', tag)
    sys.exit(0)
t0 = time.time()
env = ad.load(smoke, c)
preds, info, targets = ad.fit(env, c, smoke)
core.score_config(env['st'], tag, dict(study=study_name, **c['meta']), preds, targets, info, score_test=c.get('score_test', True))
print(f'{tag} done in {time.time() - t0:.0f}s {info}', flush=True)
