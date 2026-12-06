import glob, pickle, sys
from collections import Counter
c = Counter(); eps_partial = 0; eps = 0
for p in sorted(glob.glob(sys.argv[1] + '/episodes-*.pkl')):
    for e in pickle.load(open(p, 'rb')):
        eps += 1
        has = False
        for r in e['items']:
            c['kind=' + r['kind']] += 1
            if r['kind'] == 'decrease':
                pre, post, delta = int(r['pre_size_raw']), int(r['post_size_raw']), int(r['delta_size_raw'])
                partial = post > 0
                c['partial_by_post'] += partial
                c['partial_by_flag'] += not r.get('full_close')
                c['flag_vs_post_disagree'] += partial != (not r.get('full_close'))
                c['delta_zero'] += delta == 0
                c['notional_ne_delta'] += abs(float(r['notional']) * 1e30 - delta) > 1e-6 * max(delta, 1)
                if partial:
                    has = True
                    # fraction recorded equals delta/pre (cross-multiplied, exact ints)
                    c['frac_ne'] += int(r['fraction_numerator_raw']) * pre != delta * int(r['fraction_denominator_raw'])
        eps_partial += has
print(eps, eps_partial, dict(c))
