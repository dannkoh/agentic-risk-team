"""Linear ticket grouping preserves validation across shadowed assignments."""
from collections import Counter
from contextlib import nullcontext
import gzip
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import gmx_local_recovery as recovery
import gmx_local_transactions as transactions
from gmx_local_store import canonical,digest


def tx(number):
    return '0x'+format(number,'064x')


def task(name,hashes):
    return {'id':name,'source_module':'gmx_local_transactions','evidence_kind':'transaction',
            'transaction_hashes':hashes,'dialect':'rpc_transactions'}


def ticket(name,transaction):
    return {'id':name,'evidence_kind':'transaction','transaction_hash':transaction,
            'reason':'setting_writer_calldata'}


class CountedTicket(dict):
    reads=Counter()
    def __getitem__(self,key):
        type(self).reads[key]+=1
        return super().__getitem__(key)


class RecoveryScaling(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        body=canonical([])
        self.raw=gzip.compress(canonical({'body':body,'body_sha256':digest(body.encode())}).encode(),mtime=0)
        (self.root/'response.gz').write_bytes(self.raw)
        self.checkpoint={'pages':[{'raw_ref':'response.gz','raw_sha256':digest(self.raw)}]}

    def store(self,tasks,tickets,references=None):
        return SimpleNamespace(root=self.root,state_lock=nullcontext(),config={},
            transaction_assignments=tasks,
            transaction_assignment_by_pair={(t['evidence_kind'],h):t for t in tasks for h in t['transaction_hashes']},
            transaction_tickets={item['id']:item for item in tickets},
            transaction_reference_matches=references or {},
            checkpoint_path=lambda t:'checkpoints/'+t['id']+'.json',
            append=lambda *_:self.fail('Previously journalled fixture was rewritten'))

    def test_shadowed_reference_hash_still_validates_old_multi_hash_batch_in_original_order(self):
        original=task('old-batch',[tx(1),tx(2)])
        another=task('other-batch',[tx(3)])
        reference=task('retained-single',[tx(1)])
        proposals=[ticket('x-first',tx(1)),ticket('z-first',tx(3)),ticket('y',tx(2)),
                   ticket('x-first',tx(1)),ticket('x-later',tx(1))]
        store=self.store([original,another,reference],proposals,
                         {('transaction',tx(1)):{'result':{'hash':tx(1)}}})
        # Exact prior semantics, including an overlapping old assigned batch and duplicates.
        assigned={store.transaction_assignment_by_pair[(p['evidence_kind'],p['transaction_hash'])]['id']:
                  store.transaction_assignment_by_pair[(p['evidence_kind'],p['transaction_hash'])] for p in proposals}
        expected=[]
        for assigned_task in assigned.values():
            selected=[p for p in proposals if p['evidence_kind']==assigned_task['evidence_kind']
                      and p['transaction_hash'] in assigned_task['transaction_hashes']]
            refs=[p for p in selected if p['transaction_hash']==tx(1)]
            if refs:expected.append((assigned_task['id'],'reference',[p['id'] for p in refs]))
            expected.append((assigned_task['id'],'acquired',[p['id'] for p in selected]))
        observed=[]
        def validate(selected,assigned_task,rows):
            observed.append((assigned_task['id'],'reference' if rows and 'hash' in rows[0] else 'acquired',
                             [p['id'] for p in selected]))
        with patch.object(transactions,'ticket',side_effect=lambda p:p), \
             patch.object(transactions,'tasks',return_value=[]), \
             patch.object(transactions,'parse',return_value=[{'acquired':True}]), \
             patch.object(transactions,'validate_ticket_rows',side_effect=validate), \
             patch.object(recovery,'read_json',return_value=self.checkpoint):
            recovery.journal_tickets(store,proposals,lambda _:self.fail('Unexpected assignment'))
        self.assertEqual(observed,expected)
        self.assertIn(('old-batch','acquired',['x-first','y','x-first','x-later']),observed)

    def test_ticket_field_reads_grow_linearly_when_batch_count_doubles(self):
        # Count semantic field accesses rather than assert a machine-dependent runtime.
        measured=[]
        for size in (2000,4000):
            proposals=[CountedTicket(ticket('reason-'+str(n),tx(n))) for n in range(size)]
            tasks=[task('batch-'+str(offset),[tx(n) for n in range(offset,min(size,offset+20))])
                   for offset in range(0,size,20)]
            store=self.store(tasks,proposals)
            CountedTicket.reads.clear()
            with patch.object(transactions,'ticket',side_effect=lambda p:p), \
                 patch.object(transactions,'tasks',return_value=[]), \
                 patch.object(recovery,'read_json',return_value={}):
                recovery.journal_tickets(store,proposals,lambda _:self.fail('Unexpected assignment'))
            reads=CountedTicket.reads['evidence_kind']+CountedTicket.reads['transaction_hash']
            self.assertLessEqual(reads,10*size,'Each assigned batch rescanned the whole ticket list')
            measured.append(reads)
        self.assertLessEqual(measured[1],2.1*measured[0])


if __name__=='__main__':unittest.main()
