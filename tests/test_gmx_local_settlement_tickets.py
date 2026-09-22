import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import gmx_local_transactions as transactions


class SettlementTicketTests(unittest.TestCase):
    def item(self,**changes):
        return {'reason':'v1_lifecycle_settlement_receipt','transaction_hash':'0x'+'a'*64,
            'expected_block_number':731535,'expected_block_hash':'0x'+'b'*64,
            'source_ref':'raw/v1/vaultLogs/known.jsonl.gz','source_sha256':'c'*64,
            'native_event_log_index':8,**changes}
    def test_settlement_reason_freezes_receipt_and_preserves_source_anchor(self):
        ticket=transactions.ticket(self.item())
        self.assertEqual(ticket['evidence_kind'],'receipt')
        tasks=transactions.tasks({},[ticket])
        self.assertEqual(len(tasks),1)
        self.assertEqual(tasks[0]['rpc_method'],'eth_getTransactionReceipt')
        self.assertEqual(tasks[0]['evidence_tickets'][0]['source_sha256'],'c'*64)
        self.assertEqual(tasks[0]['evidence_tickets'][0]['expected_block_number'],731535)
        self.assertEqual(transactions.tasks({},[ticket],tasks),[])
    def test_method_mismatch_and_conflicting_late_anchor_rejected(self):
        with self.assertRaises(ValueError):transactions.ticket(self.item(evidence_kind='transaction'))
        a=transactions.ticket(self.item());b=transactions.ticket(self.item(expected_block_hash='0x'+'d'*64))
        with self.assertRaises(ValueError):transactions.tasks({},[a,b])


if __name__=='__main__':unittest.main()
