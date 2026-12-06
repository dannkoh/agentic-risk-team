"""Counts on the full development episodes: who places the increases, and how declared capital moves between a trader's episodes."""
import glob, pickle, sys
from collections import Counter
import numpy as np

increases, decisions, episodes = Counter(), Counter(), Counter()
caps = {}
for path in sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl')):
    for e in pickle.load(open(path, 'rb')):
        a = e['account']
        episodes[a] += 1
        caps.setdefault(a, []).append((e['start_ms'], e['capital']))
        minutes = set()
        for it in e['items']:
            if it.get('kind') == 'increase' and it.get('fill_eligible'):
                increases[a] += 1
                minutes.add(it['decision_time_ms'])
        decisions[a] += len(minutes)

def top_share(c, q=0.01):
    v = np.sort(np.array(list(c.values())))[::-1]
    k = max(1, round(len(v) * q))
    return k, int(v[:k].sum()), float(v[:k].sum() / v.sum())

print('traders', len(episodes), 'episodes', sum(episodes.values()))
print('increase orders', sum(increases.values()), 'top1% (k, n, share)', top_share(increases))
print('increase decisions', sum(decisions.values()), 'top1% (k, n, share)', top_share(decisions))
print('episodes top1% (k, n, share)', top_share(episodes))
eps = np.array(list(episodes.values()))
print('traders with 1 episode', (eps == 1).mean(), '>=3', (eps >= 3).mean(), 'episodes from traders with >=3 eps', eps[eps >= 3].sum() / eps.sum())
