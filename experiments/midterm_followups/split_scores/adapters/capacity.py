"""model_capacity: y24 trees on A+S+T with larger leaves and a 3,000-iteration cap. Leaf 100 at cap 600 is hazard's."""
import core
from adapters import hazard as _h

GRID = [(500, 600), (5690, 600), (100, 3000), (500, 3000), (5690, 3000)]


def configs():
    return [dict(tag=f'y24__A+S+T__hgb_leaf{l}_cap{c}', meta=dict(target='y24', features='A+S+T', model=f'hgb_leaf{l}_cap{c}', embargo=False),
                 cols=_h.SETS['A+S+T'], leaf=l, cap=c) for l, c in GRID]


load = _h.load


def fit(env, c, smoke):
    y = env['rows'].y24.to_numpy(float)
    preds, info = core.fit_hgb(env['st'], env['F'], c['cols'], y, _h.CATEGORICAL, cap=150 if smoke else c['cap'], leaf=c['leaf'])
    return preds, info, {'y24': y, 'y_frozen24': env['rows'].y_frozen24.to_numpy(float)}
