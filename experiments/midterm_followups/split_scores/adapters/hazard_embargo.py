"""liquidation_hazard/fit_models.py embargo: the same fits with training episodes that end after 2024-09-30 dropped."""
from adapters import hazard as _h

_h.EMBARGO = True
TARGETS = ('y24', 'y_ep', 'y_half')


def configs():
    return [c for c in _h.configs() if c['meta']['target'] in TARGETS]


load, fit = _h.load, _h.fit
