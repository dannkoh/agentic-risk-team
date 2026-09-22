"""Deterministic shared-margin perpetual accounting, using Decimal throughout.

Source reconstruction is deliberately upstream. No source collateral/PnL/fee can
enter this ledger. Quantities retain 60-digit arithmetic; output is decimal text.
"""
from decimal import Decimal
from .accounting_context import accounting_context

D = Decimal
ZERO = D(0)
TOL = D('1e-18')


class Engine:
    @accounting_context
    def __init__(self, capital, initial, maintenance, commission='0.0005'):
        self.capital = D(capital)
        self.cash = self.capital
        self.initial = D(initial)
        self.maintenance = D(maintenance)
        self.rate = D(commission)
        if not (self.capital > 0 and 0 < self.maintenance <= self.initial <= 1):
            raise ValueError('Invalid capital/margin regime')
        self.legs = {}
        self.prices = {}
        self.price_time_ms = None
        self.journal, self.fills = [], []
        self._journal_sequence = 0
        self.funding_seen = set()
        self.forced_exits = 0
        self.exhausted = False
        self.peak_equity = self.capital
        self.max_drawdown = ZERO
        self.min_equity = self.capital
        self.peak_gross = self.peak_leverage = self.peak_initial = ZERO
        self.max_reconciliation_error = ZERO
        self._active_cache = None
        self._money_cache = None

    def _active_legs(self):
        # Preserve original insertion order and Decimal summation order. Closed
        # legs remain in the history but need no price-dependent recomputation.
        if self._active_cache is None:
            self._active_cache = tuple(l for l in self.legs.values() if l['qty'])
        return self._active_cache

    def _money_totals(self):
        if self._money_cache is None:
            self._money_cache = tuple(sum((l[k] for l in self.legs.values()), ZERO)
                                      for k in ('realised','commission','funding'))
        return self._money_cache

    def _unrealised(self, leg):
        return leg['qty'] * (self.prices[leg['asset']] - leg['entry']) if leg['qty'] else ZERO

    @accounting_context
    def snapshot(self):
        active = self._active_legs()
        u = sum((self._unrealised(l) for l in active), ZERO)
        gross = sum((abs(l['qty']) * self.prices[l['asset']] for l in active), ZERO)
        realised, commission, funding = self._money_totals()
        equity = self.cash + u
        im, mm = self.initial * gross, self.maintenance * gross
        result = dict(cash=self.cash, equity=equity, unrealised=u, realised=realised,
                      commission=commission, funding=funding, gross=gross,
                      initial_margin=im, maintenance_margin=mm,
                      available_margin=equity-im, maintenance_headroom=equity-mm,
                      leverage=gross/equity if equity > 0 else None,
                      forced_exits=self.forced_exits, exhausted=self.exhausted)
        for asset in ('BTC', 'ETH'):
            for side, name in ((1, 'long'), (-1, 'short')):
                result[f'{asset.lower()}_{name}_notional'] = sum(
                    (abs(l['qty'])*self.prices[asset] for l in active
                     if l['asset'] == asset and l['side'] == side), ZERO)
        result['long_notional'] = result['btc_long_notional']+result['eth_long_notional']
        result['short_notional'] = result['btc_short_notional']+result['eth_short_notional']
        result['net_notional'] = result['long_notional']-result['short_notional']
        return result

    def _observe(self, time_ms):
        s = self.snapshot()
        error = abs(self.cash-(self.capital+s['realised']+s['funding']-s['commission']))
        self.max_reconciliation_error = max(self.max_reconciliation_error, error)
        if error > TOL:
            raise ArithmeticError(f'Cash identity error: {error}')
        self.peak_equity = max(self.peak_equity, s['equity'])
        self.min_equity = min(self.min_equity, s['equity'])
        self.max_drawdown = max(self.max_drawdown, self.peak_equity-s['equity'])
        self.peak_gross = max(self.peak_gross, s['gross'])
        self.peak_initial = max(self.peak_initial, s['initial_margin'])
        if s['leverage'] is not None:
            self.peak_leverage = max(self.peak_leverage, s['leverage'])
        if not s['gross'] and s['equity'] <= 0:
            self.exhausted = True
        for l in self._active_legs():
            u = self._unrealised(l)
            l['min_unrealised'] = min(l['min_unrealised'], u)
            l['max_unrealised'] = max(l['max_unrealised'], u)
            l['peak_marked_notional'] = max(l['peak_marked_notional'], abs(l['qty'])*self.prices[l['asset']])
        return self.snapshot()

    def _record(self, event_type, time_ms, _observe_metrics=True, **fields):
        row = dict(event_sequence=self._journal_sequence, event_type=event_type, time_ms=time_ms,
                   valuation_time_ms=self.price_time_ms, **fields)
        self._journal_sequence += 1
        row.update(self._observe(time_ms) if _observe_metrics else self.snapshot())
        self.journal.append(row)
        return row

    @accounting_context
    def mark(self, time_ms, prices, check_maintenance=True):
        new = {a: D(p) for a,p in prices.items()}
        if any(p <= 0 for p in new.values()):
            raise ValueError('Nonpositive price')
        if any(l['qty'] and l['asset'] not in new for l in self.legs.values()):
            raise ValueError('Mark must update all held assets atomically')
        self.prices.update(new)
        self.price_time_ms = time_ms
        self._observe(time_ms)
        if check_maintenance:
            self._maintenance(time_ms)
        return self.snapshot()

    def _leg(self, row, time_ms):
        key = row['leg_id']
        if key not in self.legs:
            self.legs[key] = dict(leg_id=key, asset=row['asset'], side=int(row['side']),
                qty=ZERO, entry=ZERO, realised=ZERO, commission=ZERO, funding=ZERO,
                opened_at_ms=None, first_opened_at_ms=None, last_increase_ms=None,
                last_closed_at_ms=None, simulated_episodes=0, fills=0,
                min_unrealised=ZERO, max_unrealised=ZERO, peak_marked_notional=ZERO,
                total_increase_notional=ZERO)
        l = self.legs[key]
        if l['asset'] != row['asset'] or l['side'] != int(row['side']):
            raise ValueError('Constituent identity changed')
        return l

    @accounting_context
    def instruction(self, row, time_ms):
        start = len(self.journal)
        l = self._leg(row, time_ms)
        price = self.prices[l['asset']]
        kind = row['kind']
        before = dict(qty=l['qty'], entry=l['entry'])
        common = dict(source_id=row.get('source_id'), source_time_ms=row.get('source_time_ms'),
                      leg_id=l['leg_id'], asset=l['asset'], side=l['side'], kind=kind,
                      quantity_before=before['qty'], entry_before=before['entry'])
        if kind == 'increase':
            notional = D(row['notional'])
            if notional <= 0:
                raise ValueError('Increase must have positive notional')
            commission = notional*self.rate
            current = self.snapshot()
            candidate_equity = current['equity']-commission
            candidate_im = self.initial*(current['gross']+notional)
            reason = ('exhausted' if self.exhausted else
                      'insufficient_initial_margin_after_commission' if candidate_equity < candidate_im else None)
            if reason:
                self._record('instruction', time_ms, **common, status='rejected', reason=reason,
                             requested_notional=notional, quantity_after=l['qty'], entry_after=l['entry'],
                             commission_delta=ZERO, realised_delta=ZERO, funding_delta=ZERO,
                             candidate_equity=candidate_equity, candidate_initial_margin=candidate_im)
                return self.journal[start:]
            q = D(l['side'])*notional/price
            newq = l['qty']+q
            l['entry'] = (abs(l['qty'])*l['entry']+notional)/abs(newq)
            if not l['qty']:
                l['opened_at_ms'] = time_ms
                if l['first_opened_at_ms'] is None:
                    l['first_opened_at_ms'] = time_ms
                l['simulated_episodes'] += 1
            l['last_increase_ms'] = time_ms
            l['qty'] = newq
            l['total_increase_notional'] += notional
            self.cash -= commission
            l['commission'] += commission
            self._active_cache = self._money_cache = None
            l['fills'] += 1
            record = self._record('instruction', time_ms, **common, status='accepted', reason='hard_constraint_pass',
                requested_notional=notional, fill_price=price, executed_notional=notional,
                quantity_delta=q, quantity_after=newq, entry_after=l['entry'],
                commission_delta=commission, realised_delta=ZERO, funding_delta=ZERO,
                candidate_equity=candidate_equity, candidate_initial_margin=candidate_im)
            self.fills.append(record)
            if record['equity']+TOL < record['initial_margin']:
                raise ArithmeticError('Accepted increase fails post-cost initial margin')
        elif kind in ('decrease', 'source_liquidation'):
            if kind == 'source_liquidation' or row.get('full_close'):
                fraction = D(1)
            elif 'fraction_numerator_raw' in row:
                fraction = D(row['fraction_numerator_raw'])/D(row['fraction_denominator_raw'])
            else:
                fraction = D(row['fraction'])
            if not 0 <= fraction <= 1:
                raise ValueError('Invalid reduction fraction')
            if not l['qty'] or not fraction:
                self._record('instruction', time_ms, **common, status='noop', reason='matching_position_flat',
                    source_fraction=fraction, quantity_after=l['qty'], entry_after=l['entry'],
                    commission_delta=ZERO, realised_delta=ZERO, funding_delta=ZERO)
            else:
                self._reduce(l, fraction, time_ms, 'instruction',
                    'source_liquidation' if kind == 'source_liquidation' else 'source_reduction', common)
        else:
            raise ValueError(f'Unknown instruction kind {kind}')
        self._maintenance(time_ms)
        return self.journal[start:]

    @accounting_context
    def _reduce(self, l, fraction, time_ms, event_type, reason, common=None):
        q = l['qty'] if fraction == 1 else l['qty']*fraction
        beforeq, beforea = l['qty'], l['entry']
        price = self.prices[l['asset']]
        notional = abs(q)*price
        commission = notional*self.rate
        realised = q*(price-l['entry'])
        l['qty'] = ZERO if fraction == 1 else l['qty']-q
        if not l['qty']:
            l['entry'] = ZERO
            l['last_closed_at_ms'] = time_ms
        l['realised'] += realised
        l['commission'] += commission
        self._active_cache = self._money_cache = None
        l['fills'] += 1
        self.cash += realised-commission
        fields = dict(common or {})
        fields.update(leg_id=l['leg_id'], asset=l['asset'], side=l['side'], reason=reason,
                      quantity_before=beforeq, entry_before=beforea, source_fraction=fraction,
                      quantity_delta=-q, quantity_after=l['qty'], entry_after=l['entry'],
                      fill_price=price, executed_notional=notional, realised_delta=realised,
                      commission_delta=commission, funding_delta=ZERO, status='filled')
        record = self._record(event_type, time_ms, **fields)
        self.fills.append(record)
        return record

    @accounting_context
    def close_leg(self, leg_id, time_ms, reason='test_intervention'):
        l = self.legs.get(leg_id)
        if l is None or not l['qty']:
            return None
        result = self._reduce(l, D(1), time_ms, 'intervention', reason)
        self._maintenance(time_ms)
        return result

    @accounting_context
    def funding(self, asset, rate, valuation_price, time_ms, source_id, _defer=False):
        identity = (asset, source_id)
        if identity in self.funding_seen:
            raise ValueError('Duplicate funding settlement')
        self.funding_seen.add(identity)
        rate, price = D(rate), D(valuation_price)
        if price <= 0:
            raise ValueError('Invalid funding valuation')
        start = len(self.journal)
        for l in list(self.legs.values()):
            if l['asset'] != asset or not l['qty']:
                continue
            payment = -l['qty']*price*rate
            l['funding'] += payment
            self._money_cache = None
            self.cash += payment
            self._record('funding', time_ms, _observe_metrics=False, source_id=source_id, leg_id=l['leg_id'], asset=asset,
                         side=l['side'], funding_rate=rate, funding_valuation_price=price,
                         funding_batch_time_ms=time_ms,
                         quantity_before=l['qty'], quantity_after=l['qty'],
                         funding_delta=payment, commission_delta=ZERO, realised_delta=ZERO,
                         status='posted')
        # One asset settlement credits/debits all constituent legs before checking.
        if not _defer:
            self._maintenance(time_ms)
        return self.journal[start:]

    @accounting_context
    def funding_batch(self, events, time_ms):
        """Atomic same-timestamp settlements use the same preceding holdings."""
        start = len(self.journal)
        keys = [(e['asset'], e['source_id']) for e in events]
        if len(set(keys)) != len(keys) or any(k in self.funding_seen for k in keys):
            raise ValueError('Duplicate funding settlement')
        for e in events:
            self.funding(e['asset'], e['rate'], e['valuation_price'], time_ms, e['source_id'], _defer=True)
        self._maintenance(time_ms)
        return self.journal[start:]

    @accounting_context
    def _maintenance(self, time_ms):
        state = self.snapshot()
        if state['gross'] > 0 and state['equity'] <= state['maintenance_margin']:
            self.forced_exits += 1
            self._record('margin_breach', time_ms, reason='equity_at_or_below_maintenance', status='forced_exit')
            # Same reference-price snapshot; per-leg order is reporting only.
            for key in sorted(self.legs):
                l = self.legs[key]
                if l['qty']:
                    self._reduce(l, D(1), time_ms, 'forced_exit', 'simulated_maintenance_breach')
        self._observe(time_ms)

    @accounting_context
    def position_rows(self, time_ms=None):
        result = []
        for l in self.legs.values():
            r = dict(l)
            r['price'] = self.prices[l['asset']]
            r['unrealised'] = self._unrealised(l)
            r['entry_notional'] = abs(l['qty'])*l['entry']
            r['marked_notional'] = abs(l['qty'])*r['price']
            r['price_return_fraction'] = r['unrealised']/r['entry_notional'] if r['entry_notional'] else None
            r['initial_margin'] = self.initial*r['marked_notional']
            r['maintenance_margin'] = self.maintenance*r['marked_notional']
            r['net_pnl'] = l['realised']+r['unrealised']+l['funding']-l['commission']
            r['age_ms'] = (time_ms-l['opened_at_ms']) if time_ms is not None and l['qty'] and l['opened_at_ms'] is not None else None
            result.append(r)
        return result

    @accounting_context
    def combined_rows(self, time_ms=None):
        groups = {}
        for l in self.position_rows(time_ms):
            key = (l['asset'], l['side'])
            r = groups.setdefault(key, dict(asset=key[0], side=key[1], qty=ZERO, entry_notional=ZERO,
                marked_notional=ZERO, unrealised=ZERO, realised=ZERO, commission=ZERO, funding=ZERO,
                initial_margin=ZERO, maintenance_margin=ZERO, net_pnl=ZERO, constituent_leg_ids=[]))
            r['constituent_leg_ids'].append(l['leg_id'])
            for name in ('qty','entry_notional','marked_notional','unrealised','realised','commission','funding','initial_margin','maintenance_margin','net_pnl'):
                r[name] += l[name]
        for r in groups.values():
            r['entry'] = r['entry_notional']/abs(r['qty']) if r['qty'] else ZERO
            r['price_return_fraction'] = r['unrealised']/r['entry_notional'] if r['entry_notional'] else None
        return list(groups.values())
