"""feature_families/path/evaluate.py, the A+path base fit the confirm fits are measured against: validation log loss 0.15784
at 592 iterations in work/evaluate.log, the only path fit whose iterations were logged. Never scored on the test quarter.
Apart from adapters/path.py, which holds the 19 confirm fits."""
from adapters import path as _p


def configs():
    return [dict(tag='y24__A+path_base__hgb', meta=dict(target='y24', features='A+path base', model='hgb', embargo=False), score_test=False)]


load, fit = _p.load, _p.fit
