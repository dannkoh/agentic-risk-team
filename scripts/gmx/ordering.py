"""Combine source adapters without fabricating within-block chronology."""
from collections import defaultdict
from decimal import Decimal, getcontext

getcontext().prec = 60


def _compatible(row, state):
    size = state.get(row['slot'])
    return size is None or size == int(row['pre_size_raw'])


def resolve_block(rows, previous):
    """Return unique supported sequence, or a reason for a consequential stop."""
    if any(not r.get('valid', False) for r in rows):
        return None, 'invalid_source_state_or_identity'
    coordinates=[(r['tx_index'],r['log_index']) for r in rows
                 if r.get('tx_index') is not None and r.get('log_index') is not None]
    if len(set(coordinates))!=len(coordinates):
        return None, 'duplicate_native_order_coordinates'
    if len(rows) == 1:
        return (rows, 'block_order') if _compatible(rows[0], previous) else (None, 'source_size_discontinuity')
    native = all(r.get('tx_index') is not None and r.get('log_index') is not None for r in rows)
    if native:
        if len({(r['tx_index'],r['log_index']) for r in rows})!=len(rows):
            return None, 'duplicate_native_order_coordinates'
        ordered = sorted(rows, key=lambda r:(r['tx_index'],r['log_index']))
        state = dict(previous)
        for r in ordered:
            if not _compatible(r,state):
                return None, 'source_size_discontinuity'
            state[r['slot']] = int(r['post_size_raw'])
        return ordered, 'native_transaction_log_order'
    # A small exhaustive causal-order check; halt after finding two solutions.
    # Ties are never resolved by their source IDs.
    if len(rows) > 8:
        return None, 'ordering_search_bound_exceeded'
    solutions = []
    def walk(rest, state, path):
        if len(solutions) > 1:
            return
        if not rest:
            solutions.append(path)
            return
        for i,r in enumerate(rest):
            if not _compatible(r,state):
                continue
            # Honor any native pair order, even in a partly indexed block.
            if r.get('tx_index') is not None and r.get('log_index') is not None:
                if any(x.get('tx_index') is not None and x.get('log_index') is not None and
                       (x['tx_index'],x['log_index']) < (r['tx_index'],r['log_index']) for x in rest):
                    continue
            nxt = dict(state)
            nxt[r['slot']] = int(r['post_size_raw'])
            walk(rest[:i]+rest[i+1:],nxt,path+[r])
    walk(rows,dict(previous),[])
    if len(solutions) == 1:
        return solutions[0], 'derived_unique_size_transition_order'
    if len(solutions) > 1 and all(r['kind']=='context' and r['pre_size_raw']==r['post_size_raw'] for r in rows):
        # No exposure/cash/admission effect; order is storage-only, not history.
        return sorted(rows,key=lambda r:r['source_id']), 'unordered_exposure_neutral_context'
    return None, 'ambiguous_consequential_order' if solutions else 'source_size_discontinuity'


def normalize(records, anchors, windows):
    source_rows, instructions, segments, complications = [], [], [], []
    for window in windows:
        subset = [dict(r) for r in records if r['window_id']==window['id']]
        before = [a for a in anchors if a['window_id']==window['id']]
        previous = {}
        for a in before:
            if a.get('size_raw') is not None and a.get('valid',True) and not a.get('ambiguous',False):
                previous[a['slot']] = int(a['size_raw'])
        carry_in_slots=sum(v>0 for v in previous.values())
        start_status = ('source_carry_in_simulated_flat_reset' if any(v>0 for v in previous.values()) else
                        'simulated_flat_reset_no_positive_retained_anchor')
        groups = defaultdict(list)
        for row in subset:
            if row.get('block') is None:
                row['valid'],row['issue'] = False,'missing_block'
            if row.get('source_time_ms') is None:
                row['valid'],row['issue'] = False,'missing_timestamp'
            groups[row.get('block')].append(row)
        lifecycle = {}
        censor = None
        reasons = []
        eligible = 0
        seen = set()
        grouped=[]
        for block,group in groups.items():
            times={r.get('source_time_ms') for r in group}
            if None in times:
                time_ms=window['start_ms']
            else:
                time_ms=min(times)
            if len(times)>1:
                for r in group:r['valid'],r['issue']=False,'inconsistent_timestamp_within_block'
            grouped.append(((time_ms,block),group))
        ordered_groups = sorted(grouped,key=lambda x:(x[0][0],x[0][1] or -1))
        last_block = None
        for (time_ms,block), group in ordered_groups:
            if censor is not None:
                for r in group:
                    r.update(eligible=False, exclusion_reason='after_segment_censor')
                    source_rows.append(r)
                continue
            if last_block is not None and block is not None and block < last_block:
                ordered,quality = None,'block_timestamp_conflict'
            else:
                ordered,quality = resolve_block(group,previous)
            if len(group)>1 or ordered is None:
                complications.append(dict(window_id=window['id'],source_time_ms=time_ms,block=block,
                    records=len(group), source_ids=[r['source_id'] for r in group], result=quality,
                    resolved=ordered is not None))
            if ordered is None:
                censor = time_ms
                reasons.append(quality)
                for r in group:
                    r.update(eligible=False,exclusion_reason=quality)
                    source_rows.append(r)
                continue
            last_block = block
            for r in ordered:
                identity = (r['source_id'],r.get('payload_sha256'))
                if identity in seen:
                    raise ValueError('Duplicate primary observation in one window')
                seen.add(identity)
                pre,post,delta = map(int,(r['pre_size_raw'],r['post_size_raw'],r['delta_size_raw']))
                if min(pre,post,delta)<0:
                    raise ValueError('Negative source USD size')
                if pre==0 and post>0:
                    lifecycle[r['slot']] = r['slot']+'|open:'+r['source_id']
                elif r['slot'] not in lifecycle:
                    lifecycle[r['slot']] = r['slot']+'|carry:'+window['id']
                r['leg_id'] = lifecycle[r['slot']]
                r['order_quality'] = quality
                r['source_sequence'] = eligible
                r['eligible'] = True
                r['exclusion_reason'] = None
                r['notional'] = str(Decimal(delta)/Decimal(10)**30)
                r['decision_time_ms'] = (time_ms//60000+1)*60000
                r['fraction_numerator_raw'] = str(pre if r['full_close'] else delta)
                r['fraction_denominator_raw'] = str(pre)
                if r['kind'] in ('decrease','source_liquidation') and (pre<=0 or delta>pre):
                    raise ValueError('Source reduction has invalid denominator')
                r['fraction'] = str(Decimal(pre if r['full_close'] else delta)/Decimal(pre)) if pre else None
                previous[r['slot']] = post
                source_rows.append(r)
                eligible += 1
                if r['kind'] != 'context':
                    instructions.append(r)
                if post==0:
                    lifecycle.pop(r['slot'],None)
        stop = censor if censor is not None else window['end_ms']
        # Known arrivals still awaiting their next-minute fill at the stop are censored.
        for r in instructions:
            if r['window_id']==window['id']:
                r['fill_eligible'] = r['decision_time_ms'] < stop
        segments.append(dict(window_id=window['id'], account=window['account'],
            start_ms=window['start_ms'], requested_end_ms=window['end_ms'], effective_end_ms=stop,
            primary_actions=len(subset), admitted_source_records=eligible,
            instructions=sum(r['window_id']==window['id'] for r in instructions),
            replayable_instructions=sum(r['window_id']==window['id'] and r['fill_eligible'] for r in instructions),
            excluded_source_records=len(subset)-eligible, censor_reasons=reasons,
            starting_convention=start_status, source_anchor_count=len(before),
            source_carry_in_slots=carry_in_slots))
    return source_rows,instructions,segments,complications
