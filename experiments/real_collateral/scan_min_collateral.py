"""Scan every development record's raw evidence for GMX V2 minCollateralFactor fields (the venue convention)."""
import glob, json, pickle, collections
from concurrent.futures import ProcessPoolExecutor
from common import CF

def scan(path):
    c = collections.Counter()
    for e in pickle.load(open(path, 'rb')):
        for r in e['items']:
            if r['protocol'] != 'v2':
                continue
            ev = json.loads(r['raw_evidence_json'])
            for part in ('created', 'executed'):
                for x in ev.get(part) or []:
                    v = json.loads(x.get('source_values_json') or '{}')
                    for k, val in v.items():
                        if 'minCollateral' in k:
                            c[(part, k, val if val in (None, '0') else 'nonzero')] += 1
            pv = json.loads((ev.get('primary') or {}).get('source_values_json') or '{}')
            for k, val in pv.items():
                if 'minCollateral' in k:
                    c[('primary', k, val if val in (None, '0') else 'nonzero')] += 1
    return c

if __name__ == '__main__':
    total = collections.Counter()
    with ProcessPoolExecutor(2) as pool:
        for c in pool.map(scan, sorted(glob.glob(f'{CF}/episodes/episodes-*.pkl'))):
            total.update(c)
    print(dict(total))
