#!/usr/bin/env python3
"""Reconcile the bounded, observed Perp v1 account sample; never submit transactions."""
from collections import Counter
import argparse
import csv
from datetime import datetime, timezone
import json
import perp_v1_pilot
from perp_v1_pilot import OUT, CH, START, END, rpc, result, save

USDC = '0xddafbb505ad214d7b80b1f830fccc89b60fb7a83'
INSURANCE_FUND = '0x8c29f6f7fc1999ab84b476952e986f974acb3824'
SELECTED = ['0x9602686bf53a17baed60c48ba34ed4219a532381',
            '0xe8913568dd98e1967c1063d04657a79a13964665']
SCALE = 10**18
TOKEN_SCALE = 10**12


def decimal(n, places=18):
    n = int(n)
    scale = 10**places
    return ('-' if n < 0 else '') + str(abs(n)//scale) + '.' + str(abs(n)%scale).zfill(places)


def signed(n):
    return n - 2**256 if n >= 2**255 else n


def position(raw):
    assert len(raw) == 2 + 6*64, raw
    words = [int(raw[i:i+64],16) for i in range(2,len(raw),64)]
    words[0], words[3] = signed(words[0]), signed(words[3])
    return dict(zip(['size','margin','open_notional','last_cpf','liquidity_index','last_block'], words))


def pos_call(amm, trader, block):
    return ('eth_call', [{'to':CH,'data':'0xb33dc190'+amm[2:].zfill(64)+trader[2:].zfill(64)},hex(block)])


def batch(calls, tag):
    rows = []
    for i in range(0,len(calls),12):
        rows.extend(result(x) for x in rpc(calls[i:i+12], f'{tag} {i}-{i+11}'))
    return rows


def audit():
    events = json.loads((OUT/'clearinghouse-decoded.json').read_text())
    account_events = [e for e in events if 'trader' in e]
    original_logs = {(l['transactionHash'],int(l['logIndex'],16)):l for l in json.loads((OUT/'clearinghouse-logs.json').read_text())}
    assert {e['event'] for e in account_events} == {'PositionChanged','MarginChanged'}
    traders = sorted({e['trader'] for e in account_events})
    amms = sorted({e['amm'] for e in account_events})
    pairs = [(t,a) for t in traders for a in amms]
    boundary_keys = [(t,a,b) for b in (START-1,END) for t,a in pairs]
    boundary_values = batch([pos_call(a,t,b) for t,a,b in boundary_keys], 'all account boundaries')
    boundary = {key:position(value) for key,value in zip(boundary_keys,boundary_values)}
    save(OUT/'account-boundaries.json',[{'trader':t,'amm':a,'block':b,'state':{k:str(v) for k,v in boundary[(t,a,b)].items()}} for t,a,b in boundary_keys])
    state = {(t,a):dict(boundary[(t,a,START-1)]) for t,a in pairs}
    records = []
    failures = []
    for e in account_events:
        key = (e['trader'],e['amm'])
        before = dict(state[key])
        v = {k:int(x) for k,x in e['values'].items()}
        after = dict(before)
        if e['event'] == 'PositionChanged':
            after['size'] = v['positionSizeAfter']
            after['margin'] = v['margin']
            if before['size'] + v['exchangedPositionSize'] != after['size']:
                failures.append({'type':'size_continuity','event':e})
            if before['size'] == 0: action='open'
            elif after['size'] == 0: action='close'
            elif before['size']*after['size'] < 0: action='reverse'
            elif abs(after['size']) > abs(before['size']): action='increase'
            else: action='reduce'
            vault_delta = after['margin']-before['margin']-v['realizedPnl']+v['fundingPayment']-v['badDebt']+v['liquidationPenalty']
        else:
            after['margin'] = before['margin']+v['amount']-v['fundingPayment']
            action = 'add_margin' if v['amount'] >= 0 else 'remove_margin'
            vault_delta = v['amount']
        state[key] = after
        records.append({**e,'action':action,'before_size':str(before['size']), 'before_margin':str(before['margin']), 'after_size':str(after['size']), 'after_margin':str(after['margin']), 'implied_vault_delta':str(vault_delta)})
    for t,a in pairs:
        for field in ('size','margin'):
            if state[(t,a)][field] != boundary[(t,a,END)][field]:
                failures.append({'type':'end_state','trader':t,'amm':a,'field':field,'replayed':str(state[(t,a)][field]),'observed':str(boundary[(t,a,END)][field])})

    selected = [e for e in records if e['trader'] in SELECTED]
    check_keys = sorted({(e['trader'],e['amm'],e['block']) for e in selected})
    checkpoints = dict(zip(check_keys,[position(x) for x in batch([pos_call(a,t,b) for t,a,b in check_keys], 'selected post-block positions')]))
    block_numbers = sorted({e['block'] for e in selected})
    headers = dict(zip(block_numbers,batch([('eth_getBlockByNumber',[hex(b),False]) for b in block_numbers], 'selected timestamps')))
    transactions = sorted({e['transaction_hash'] for e in selected})
    receipts = dict(zip(transactions,batch([('eth_getTransactionReceipt',[tx]) for tx in transactions], 'selected receipts')))
    transfer_topic = result(rpc([('web3_sha3',['0x'+b'Transfer(address,address,uint256)'.hex()])], 'USDC Transfer signature')[0])
    admin_names = ['Upgraded(address)','OwnershipTransferred(address,address)']
    admin_hashes = batch([('web3_sha3',['0x'+s.encode().hex()]) for s in admin_names], 'administrative signatures')
    admin = dict(zip(admin_hashes,admin_names))
    save(OUT/'administrative-events.json',[{**e,'identified_event':admin.get(e['topic0'],'unidentified')} for e in events if e['event']=='unknown'])
    last = {(e['trader'],e['amm'],e['block']):e for e in selected}
    for key,e in last.items():
        observed = checkpoints[key]
        for field in ('size','margin'):
            if observed[field] != int(e['after_'+field]):
                failures.append({'type':'checkpoint','field':field,'event':e,'observed':str(observed[field])})
    save(OUT/'selected-post-block-positions.json',[{'trader':t,'amm':a,'block':b,'state':{k:str(v) for k,v in p.items()}} for (t,a,b),p in checkpoints.items()])
    cashflow = []
    for tx,receipt in receipts.items():
        assert receipt and int(receipt['status'],16) == 1
        assert receipt['transactionHash'] == tx
        evs = [e for e in selected if e['transaction_hash']==tx]
        for e in evs:
            assert receipt['blockHash'] == e['block_hash'] == headers[e['block']]['hash']
            observed_log = next(l for l in receipt['logs'] if int(l['logIndex'],16)==e['log_index'])
            original = original_logs[(tx,e['log_index'])]
            assert all(observed_log[k] == original[k] for k in ('address','topics','data','blockHash','transactionHash','blockNumber','transactionIndex','logIndex'))
        for trader in sorted({e['trader'] for e in evs}):
            own = [e for e in evs if e['trader']==trader]
            assert len(own)==1, 'Multi-action receipts need per-transfer rounding analysis'
            transfers=[]
            for l in receipt['logs']:
                if l['address'].lower()==USDC and l['topics'][0]==transfer_topic:
                    sender,receiver = ['0x'+x[-40:].lower() for x in l['topics'][1:3]]
                    if trader in (sender,receiver):
                        transfers.append({'sender':sender,'receiver':receiver,'amount_raw':str(int(l['data'],16)),'log_index':int(l['logIndex'],16)})
            actual_vault=sum((1 if x['sender']==trader else -1)*int(x['amount_raw']) for x in transfers if CH in (x['sender'],x['receiver']))
            assert all(x['receiver'] in (CH,INSURANCE_FUND) for x in transfers if x['sender']==trader), 'Unclassified outgoing transfer; do not assume it is a fee'
            actual_fee=sum(int(x['amount_raw']) for x in transfers if x['sender']==trader and x['receiver']!=CH)
            implied=sum(int(e['implied_vault_delta']) for e in own)
            expected_vault=(1 if implied>=0 else -1)*(abs(implied)//TOKEN_SCALE)
            fees=sum(int(e['values'].get('fee','0')) for e in own)
            cashflow.append({'transaction_hash':tx,'trader':trader,'event_count':len(own),'implied_vault_delta_18':str(implied),'expected_vault_delta_token_raw':str(expected_vault),'actual_vault_delta_token_raw':str(actual_vault),'vault_residual_token_raw':str(actual_vault-expected_vault),'event_fee_18':str(fees),'actual_other_outgoing_token_raw':str(actual_fee),'fee_residual_token_raw':str(actual_fee-fees//TOKEN_SCALE),'transfers':transfers})
    for row in cashflow:
        if row['vault_residual_token_raw']!='0' or row['fee_residual_token_raw']!='0':
            failures.append({'type':'cashflow','details':row})
    save(OUT/'selected-cashflows.json',cashflow)
    # Every row is an observed event, with anchored before-state and exact raw integers.
    save(OUT/'account-timeline.json',records)
    cash_by_key={(x['transaction_hash'],x['trader']):x for x in cashflow}
    fields=['timestamp_utc','block','transaction_hash','log_index','trader','market','action','size_before','size_after','margin_before_usdc','margin_after_usdc','funding_payment_usdc','realised_pnl_usdc','fee_usdc','implied_collateral_change_usdc','actual_collateral_change_usdc','actual_fee_usdc','post_block_checked']
    with (OUT/'selected-account-timeline.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields); writer.writeheader()
        for e in selected:
            key=(e['trader'],e['amm'],e['block'])
            cash=cash_by_key[(e['transaction_hash'],e['trader'])]
            writer.writerow({'timestamp_utc':datetime.fromtimestamp(int(headers[e['block']]['timestamp'],16),timezone.utc).isoformat(),'block':e['block'],'transaction_hash':e['transaction_hash'],'log_index':e['log_index'],'trader':e['trader'],'market':'ETH' if e['amm'].startswith('0x8d22') else 'BTC','action':e['action'],'size_before':decimal(e['before_size']),'size_after':decimal(e['after_size']),'margin_before_usdc':decimal(e['before_margin']),'margin_after_usdc':decimal(e['after_margin']),'funding_payment_usdc':decimal(e['values']['fundingPayment']),'realised_pnl_usdc':decimal(e['values'].get('realizedPnl',0)),'fee_usdc':decimal(e['values'].get('fee',0)),'implied_collateral_change_usdc':decimal(e['implied_vault_delta']),'actual_collateral_change_usdc':decimal(cash['actual_vault_delta_token_raw'],6),'actual_fee_usdc':decimal(cash['actual_other_outgoing_token_raw'],6),'post_block_checked':last[key]['log_index']==e['log_index']})
    summary={'start_block':START,'end_block':END,'traders':len(traders),'markets':len(amms),'anchored_pairs':len(pairs),'active_pairs':len({(e['trader'],e['amm']) for e in records}),'events':len(records),'actions':dict(Counter(e['action'] for e in records)),'nonzero_funding_actions':sum(int(e['values']['fundingPayment'])!=0 for e in records),'position_size_checks':sum(e['event']=='PositionChanged' for e in records),'boundary_field_checks':len(pairs)*2,'selected_traders':SELECTED,'selected_events':len(selected),'checkpoint_pairs':len(checkpoints),'checkpoint_field_checks':len(checkpoints)*2,'successful_receipts':len(receipts),'cashflow_rows':len(cashflow),'cashflow_vault_residuals':dict(Counter(x['vault_residual_token_raw'] for x in cashflow)),'cashflow_fee_residuals':dict(Counter(x['fee_residual_token_raw'] for x in cashflow)),'opening_nonzero_positions':sum(boundary[(t,a,START-1)]['size']!=0 for t,a in pairs),'failures':failures}
    save(OUT/'account-audit.json',summary)
    print(json.dumps(summary,indent=2))
    assert not failures, 'Historical-state audit has unresolved mismatches; inspect evidence'
    assert all(x['vault_residual_token_raw']=='0' and x['fee_residual_token_raw']=='0' for x in cashflow), 'Cash-flow mismatch; inspect token precision and transaction structure'


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline',action='store_true',help='Use saved responses only; fail if any are missing')
    perp_v1_pilot.OFFLINE=parser.parse_args().offline
    audit()
