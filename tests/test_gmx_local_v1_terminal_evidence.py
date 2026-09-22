"""Offline diagnostic tests with a real acquired V1 terminal outer-call fixture."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import gmx_local_v1_terminal_evidence as terminal
import gmx_local_transactions as transactions
from gmx_local_store import canonical, parquet_bytes
from test_gmx_local_transfer_prepare import ScratchStore

FIXTURE = json.loads(r''' {"source_ref":"raw/shared/transactions/time=unknown/1045859e429b36e54371bb3567c16b1b8756693d79cd92c536b4df00da1b936d.jsonl.gz","source_sha256":"1c2353d4afcec79466335777faf40984a1a773036f242e01d964b625b4d5de7f","result":{"blockHash":"0x74f77edcf692fa43c773b48943fd32bd61f3895e519a42b3362795bb4ebf8292","blockNumber":"0x16e3618","from":"0xa73731077b511b39853fb149afec948d3db9ba71","gas":"0xf42400","gasPrice":"0x3a35294400","hash":"0x52799e39043d19cc1a2bc946fed50e95e66f2548ff943b071e6744e0f0b8c468","input":"0x574ec1be00000000000000000000000000000000000019a000001ec0001aa57c0148db8000000000000000000000000000000000000000000000000000000000631d088d000000000000000000000000000000000000000000000000000000000003657b00000000000000000000000000000000000000000000000000000000000239ae00000000000000000000000000000000000000000000000000000000000000010000000000000000000000000000000000000000000000000000000000000000","nonce":"0x7112","to":"0x8960d1b45a2d15d063b84b34dfb2fb2ca7535527","transactionIndex":"0x1","value":"0x0","type":"0x0","chainId":"0xa4b1","v":"0x14985","r":"0xfefe0ec9a8898c61b50c3468f39f7862b4607476d58cccb0282dde6a619461f3","s":"0x5246f5050c3e0e0495a0e996c5fc44baef3e7cc5c2fe79e574a3d89339fe9b7"}} ''')


class TerminalEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.native = deepcopy(FIXTURE['result'])
        self.ticket = next(item for item in transactions.retained_tickets({}) if item['transaction_hash']==self.native['hash'])
        self.task = transactions.tasks({},[self.ticket])[0]

    def acquired(self, store):
        body = canonical([{'jsonrpc':'2.0','id':1,'result':self.native}]).encode()
        payload = transactions.payload(self.task)
        envelope = {'url':self.task['url'],'method':'POST','request':payload,'status':200,'success':True,'truncated':False,
            'body':body.decode(),'body_sha256':terminal.sha(body),'response_bytes':len(body),
            'request_fingerprint':terminal.sha(canonical({'url':self.task['url'],'method':'POST','payload':payload}).encode())}
        raw = gzip.compress(canonical(envelope).encode(),mtime=0); raw_ref='raw/terminal.jsonl.gz'
        store.write_bytes(raw_ref,raw)
        row={**transactions.normalise_row(self.task,self.native),'source_ref':raw_ref,'source_task_id':self.task['id']}
        parquet=parquet_bytes([row]); part='tables/acquisition/transaction_evidence/terminal.parquet'
        store.write_bytes(part,parquet)
        cp={'task_fingerprint':terminal.sha(canonical(self.task).encode()),'pages':[{'raw_ref':raw_ref,'raw_sha256':terminal.sha(raw),'rows':1,
            'parquet_parts':[{'path':part,'sha256':terminal.sha(parquet),'rows':1}]}]}
        store.save(store.checkpoint_path(self.task),cp)
        store.write_bytes(terminal.TICKET_JOURNAL,(canonical(self.ticket)+'\n').encode())
        return cp,part

    def test_real_outer_call_has_exact_event_refs_but_no_request_key(self):
        row=terminal.classify(self.task,self.native,[self.ticket])
        self.assertEqual(row['outer_destination'],'0x8960d1b45a2d15d063b84b34dfb2fb2ca7535527')
        self.assertEqual(row['selector'],'0x574ec1be')
        self.assertEqual(row['identity_gap'],'outer_nonrouter_call_layout_unverified')
        self.assertIsNone(row['linked_request_key']);self.assertIsNone(row['candidate_request_key'])
        self.assertFalse(row['native_terminal_event_corroborated'])
        self.assertTrue(json.loads(row['retained_terminal_fixture_refs_json']))
        self.assertEqual(json.loads(row['source_raw_json']),self.native)
        self.assertEqual(json.loads(row['terminal_event_source_ids_json']),[self.ticket['source_id']])
        self.assertFalse(terminal.source_semantics()['observed_outer_callee_layouts_verified'])

    def test_direct_candidate_batch_index_and_wrapper_embedded_key_never_become_links(self):
        for selector,expected in [('0x27b42c0f','direct_key_candidate_needs_native_terminal_and_receipt_corroboration'),
                                  ('0x9a208100','batch_queue_membership_unresolved')]:
            native=deepcopy(self.native);native['to']=sorted(transactions.ROUTERS)[0]
            native['input']=selector+'ff'*32+'00'*12+'aa'*20
            row=terminal.classify(self.task,native,[self.ticket])
            self.assertEqual(row['identity_gap'],expected);self.assertFalse(row['request_identity_link_verified'])
            self.assertIsNone(row['linked_request_key'])
            if selector=='0x9a208100':
                self.assertEqual(row['candidate_batch_end_index_raw'],str(2**256-1));self.assertIsNone(row['candidate_request_key'])
            native['to']=self.native['to']
            wrapped=terminal.classify(self.task,native,[self.ticket])
            self.assertIsNone(wrapped['candidate_request_key']);self.assertIsNone(wrapped['linked_request_key'])

    def test_ticket_anchor_mismatch_and_unrelated_rule_rows_are_not_links(self):
        with self.assertRaises(ValueError):
            terminal.classify(self.task,self.native,[dict(self.ticket,expected_block_hash='0x'+'ff'*32)])
        self.assertIsNone(terminal.classify(self.task,self.native,[{'transaction_hash':self.native['hash'],'reason':'setting_writer_calldata'}]))

    def test_generation_replay_native_provenance_and_corrupt_parquet(self):
        with tempfile.TemporaryDirectory() as directory:
            store=ScratchStore(directory);cp,part=self.acquired(store)
            result=terminal.prepare(store,[self.task])
            self.assertEqual(result['summary']['observed_transaction_hashes'],1)
            self.assertEqual(result['summary']['linked_request_keys'],0)
            self.assertEqual(result['status'],'partial_v1_terminal_calldata_gap_inventory')
            import pyarrow.parquet as pq
            native_part=next(item for item in result['files'] if item['table']=='v1_terminal_calldata')
            published=pq.ParquetFile(store.root/native_part['path']).read(use_threads=False).to_pylist()[0]
            self.assertNotIn('input_raw',published);self.assertNotIn('source_raw_json',published)
            occurrence_part=next(item for item in result['files'] if item['table']=='v1_terminal_calldata_occurrences')
            occurrence=pq.ParquetFile(store.root/occurrence_part['path']).read(use_threads=False).to_pylist()[0]
            self.assertEqual(occurrence['source_rpc_id'],1)
            self.assertEqual(occurrence['source_ref'],'raw/terminal.jsonl.gz')
            self.assertEqual(terminal.prepare(store,[self.task]),result)
            before=(store.root/terminal.POINTER).read_bytes()
            (store.root/part).write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError,'checksum'):terminal.prepare(store,[self.task])
            self.assertEqual((store.root/terminal.POINTER).read_bytes(),before)

    def test_read_only_snapshot_writes_only_to_separate_output_and_reports_tail(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as output:
            store=ScratchStore(directory);self.acquired(store)
            store.save('config.json',store.config)
            store.save('checkpoints/inventory.json',[self.task])
            journal=store.root/terminal.TICKET_JOURNAL
            journal.write_bytes(journal.read_bytes()+b'{"incomplete":')
            before={str(path.relative_to(store.root)):terminal.file_hash(path) for path in store.root.rglob('*') if path.is_file()}
            result=terminal.snapshot_to(directory,output,maximum_pages=1)
            self.assertEqual(result['summary']['observed_transaction_hashes'],1)
            self.assertGreater(result['summary']['omitted_incomplete_ticket_journal_tail_bytes'],0)
            self.assertTrue((Path(output)/terminal.POINTER).exists())
            after={str(path.relative_to(store.root)):terminal.file_hash(path) for path in store.root.rglob('*') if path.is_file()}
            self.assertEqual(before,after)
            with self.assertRaises(ValueError):terminal.snapshot_to(directory,str(store.root/'forbidden'))

    def test_incomplete_journal_and_bounded_snapshot_do_not_claim_full_history(self):
        with tempfile.TemporaryDirectory() as directory:
            store=ScratchStore(directory);self.acquired(store)
            store.write_bytes(terminal.TICKET_JOURNAL,b'{"incomplete":')
            with self.assertRaisesRegex(ValueError,'journal'):terminal.inventory(store,[self.task])
            store.write_bytes(terminal.TICKET_JOURNAL,(canonical(self.ticket)+'\n').encode())
            store.config['v1_terminal_evidence_maximum_pages']=0
            with self.assertRaises(ValueError):terminal.inventory(store,[self.task])
            store.config['v1_terminal_evidence_maximum_pages']=1
            other=deepcopy(self.task);other['id']+=':other'
            cp=json.loads((store.root/store.checkpoint_path(self.task)).read_text())
            cp['task_fingerprint']=terminal.sha(canonical(other).encode())
            store.save(store.checkpoint_path(other),cp)
            result=terminal.inventory(store,[self.task,other])
            self.assertEqual(result['summary']['examined_committed_pages'],1)
            self.assertEqual(result['summary']['omitted_committed_pages_due_to_cap'],1)


if __name__=='__main__':unittest.main()
