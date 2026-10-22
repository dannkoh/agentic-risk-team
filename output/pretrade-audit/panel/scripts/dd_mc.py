# Static-notional BTC-like book, driftless GBM price, 5-minute steps.
# Breach of 10% running-peak drawdown at gross leverage L (on starting equity) iff max_t (0.9*R_t - r_t) >= 0.1/L,
# with r_t = S_t/S_0 - 1 and R_t = max(0, running max r). One path set serves every L.
import math, random, sys
random.seed(7)
LEVS = [0.25, 0.5, 1, 2, 3, 5, 10, 20]
STEP_MIN = 5
DAYS = 30
N = int(sys.argv[1]) if len(sys.argv) > 1 else 1500
checkpoints = {'1h': 12, '4h': 48, '1d': 288, '7d': 7*288, '30d': 30*288}
for sigma in (0.45, 0.60, 0.80):
    s = sigma * math.sqrt(STEP_MIN / (365*24*60))
    drift = -0.5 * s * s
    first_hit = {L: [] for L in LEVS}
    for _ in range(N):
        logp = 0.0; R = 0.0; Dmax = 0.0
        thresholds = sorted(((0.1/L, L) for L in LEVS))
        hit = {}
        k = 0
        steps = DAYS*288
        gauss = random.gauss
        exp = math.exp
        for k in range(1, steps+1):
            logp += drift + s*gauss(0.0, 1.0)
            r = exp(logp) - 1.0
            if r > R: R = r
            D = 0.9*R - r
            if D > Dmax:
                Dmax = D
                while thresholds and Dmax >= thresholds[0][0]:
                    hit[thresholds[0][1]] = k
                    thresholds.pop(0)
                if not thresholds:
                    break
        for L in LEVS:
            first_hit[L].append(hit.get(L, None))
    print(f'sigma={sigma:.2f}  P(breach by T) for a continuously held static book; median time to breach')
    print('   L   ' + '  '.join(f'{c:>5}' for c in checkpoints) + '   median')
    for L in LEVS:
        hits = first_hit[L]
        probs = [sum(1 for h in hits if h is not None and h <= kk)/N for kk in checkpoints.values()]
        done = sorted(h for h in hits if h is not None)
        med = done[N//2] if len(done) > N//2 else None
        medtxt = ('>30d' if med is None else (f'{med*STEP_MIN/60:.1f}h' if med*STEP_MIN < 2880 else f'{med*STEP_MIN/1440:.1f}d'))
        print(f'{L:>5} ' + '  '.join(f'{p:5.2f}' for p in probs) + f'   {medtxt}')
