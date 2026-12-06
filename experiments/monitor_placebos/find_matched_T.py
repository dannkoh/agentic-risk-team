"""Fixed-cadence interval per gamma whose reviews of a held book per episode equal the event-triggered monitor's
acted reviews per episode (trader-capped means). Interpolates log(reviews) against log(T) over the cadence grid of
phases 'base' and 'main' (T >= 15 minutes), then rounds T to the minute. Writes matched_T.json."""
import json, os, re
import numpy as np
from summarize import HERE, Book, load, T_of

meta, rows = load()
book = Book(meta, rows)
out = {}
for g in (1, 5, 20):
    ev = f'cppi_g{g}_T5'
    grid = sorted([x for x in book.groups if re.fullmatch(fr'cppi_g{g}_T\d+', x) and T_of(x) >= 15], key=T_of)
    target = float(book.metrics(ev)['acted'][0])
    T = np.array([T_of(x) for x in grid], float)
    R = np.array([book.metrics(x)['reviews'][0] for x in grid])
    # reviews fall with T; interpolate log T as a function of log reviews
    o = np.argsort(R)
    t_star = float(np.exp(np.interp(np.log(target), np.log(R[o]), np.log(T[o]))))
    out[str(g)] = int(round(t_star))
    print(f'gamma {g}%: event acted/ep {target:.3f}; grid', dict(zip(T.astype(int), R.round(3))), '-> T*', round(t_star, 1))
json.dump(out, open(f'{HERE}/matched_T.json', 'w'))
