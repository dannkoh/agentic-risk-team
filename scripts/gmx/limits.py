"""Bounds on how much GMX history one extraction call may load.

The pilot profile reproduces the September pilot (at most 72 accounts in 30-day
windows). The study profile is for whole account histories: a window may span the
full data range, and the caller processes accounts in shards so memory stays bounded.
"""
DEFAULT_LIMITS = dict(accounts=8, windows_per_account=2, days_per_window=30,
                      primary_actions_per_window=2000, primary_actions_total=20000, memory_gib=4)
CEILINGS = dict(
    pilot=dict(accounts=72, windows_per_account=2, days_per_window=30,
               primary_actions_per_window=5000, primary_actions_total=120000, memory_gib=32),
    study=dict(accounts=5000, windows_per_account=1, days_per_window=2200,
               primary_actions_per_window=2_000_000, primary_actions_total=10_000_000, memory_gib=64))


def adapter_limits(value=None):
    """Defaults overridden by explicit integer bounds; 'profile' picks the pilot or study ceiling."""
    value = dict(value or {})
    profile = value.pop('profile', 'pilot')
    if profile not in CEILINGS:
        raise ValueError('unknown_adapter_profile:' + str(profile))
    result = dict(DEFAULT_LIMITS)
    for k, v in value.items():
        if k not in result:
            raise ValueError('unknown_adapter_limit:' + k)
        if type(v) is not int or v <= 0:
            raise ValueError('invalid_adapter_limit:' + k)
        result[k] = v
    if any(result[k] > CEILINGS[profile][k] for k in result):
        raise ValueError('adapter_limit_exceeds_authorized_expansion')
    result['profile'] = profile
    return result
