from copy import deepcopy
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from gmx_local_store import canonical, digest, parquet_bytes
import gmx_local_v1 as base
import gmx_local_v1_scoped as scoped


class SuffixTests(unittest.TestCase):
    def setUp(self):
        cfg={'study_start_utc':'2021-09-13T00:00:00Z','study_end_exclusive_utc':'2026-09-13T00:00:00Z','followup_end_exclusive_utc':'2026-09-14T00:00:00Z'}
        self.parent=base.chain_tasks(cfg)[0]
        self.cp={'status':'active','from_block':0,'next_block':100,'to_block_exclusive':200,'span':25,
            'pages':[{'from_block':0,'to_block_exclusive':50},{'from_block':50,'to_block_exclusive':100}]}
    def test_exact_unfetched_suffix_preserves_original(self):
        a,b=deepcopy(self.parent),deepcopy(self.cp);child=scoped.suffix_task(a,b)
        self.assertEqual((child['from_block'],child['to_block_exclusive']),(100,200))
        self.assertEqual(child['initial_block_span'],25)
        self.assertEqual(a,self.parent);self.assertEqual(b,self.cp)
        self.assertEqual(child['topics'],[scoped.TOPICS])
        self.assertNotEqual(child['id'],a['id'])
        self.assertEqual(child,scoped.suffix_task(a,b))
    def test_required_event_names_include_zero_size_and_liquidation_types(self):
        self.assertEqual({scoped.EVENT_LAYOUTS[t][0] for t in scoped.TOPICS},base.POSITION_EVENTS|{'CollectMarginFees'})
        self.assertEqual(len(scoped.TOPICS),8)
    def test_gap_or_invalid_prefix_refused(self):
        cp=deepcopy(self.cp);cp['pages'][1]['from_block']=51
        with self.assertRaises(ValueError):scoped.suffix_task(self.parent,cp)
        with self.assertRaises(ValueError):scoped.suffix_task(self.parent,dict(self.cp,status='validation_failed'))
    def test_complete_original_is_not_requeried(self):
        self.assertIsNone(scoped.suffix_task(self.parent,dict(self.cp,status='complete')))
    def test_wrong_returned_topic_is_rejected(self):
        child=scoped.suffix_task(self.parent,self.cp)
        with patch.object(base,'validate_logs'):
            scoped.validate_logs(child,[{'topics':[scoped.TOPICS[0]]}],100,101)
            with self.assertRaises(ValueError):scoped.validate_logs(child,[{'topics':['0x'+'0'*64]}],100,101)

    def test_checkpoint_identity_checked_before_terminal_shortcut(self):
        for status in ('active','complete'):
            for wrong in ({'task_id':'foreign'}, {'task_fingerprint':'0'*64}):
                with self.subTest(status=status,wrong=wrong),self.assertRaises(ValueError):
                    scoped.suffix_task(self.parent,dict(self.cp,status=status,**wrong))
        cp=dict(self.cp,task_id=self.parent['id'],task_fingerprint=digest(canonical(self.parent).encode()))
        self.assertIsNotNone(scoped.suffix_task(self.parent,cp))

    def test_exact_native_bounds_and_span_reject_corrupt_values(self):
        for wrong in ({'from_block':True},{'from_block':-1},{'from_block':101},
                      {'next_block':201},{'to_block_exclusive':'200'}, {'span':0}, {'span':True}):
            with self.subTest(wrong=wrong),self.assertRaises(ValueError):
                scoped.suffix_task(self.parent,dict(self.cp,**wrong))
        for field in ('from_block','to_block_exclusive'):
            parent=dict(self.parent,**{field:1})
            with self.subTest(field=field),self.assertRaises(ValueError):scoped.suffix_task(parent,self.cp)
        cp=deepcopy(self.cp);cp['pages'][0]['from_block']=False
        with self.assertRaises(ValueError):scoped.suffix_task(self.parent,cp)

    def test_restart_and_journal_before_plan_crash_preserve_original(self):
        class Store:
            def __init__(self,root):self.root=root;self.journal=[];self.fail=False
            def checkpoint_path(self,task):return 'cp/'+digest(task['id'].encode())+'.json'
            def save(self,path,value):
                if self.fail and path==scoped.PLAN:raise RuntimeError('interruption after child journal')
                target=self.root/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(canonical(value))
            def append(self,path,value):self.journal.append(deepcopy(value))
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory));store.save(store.checkpoint_path(self.parent),self.cp)
            original=(store.root/store.checkpoint_path(self.parent)).read_bytes()
            store.fail=True
            with self.assertRaises(RuntimeError):scoped.transition(store,[self.parent])
            self.assertEqual(len(store.journal),1)
            store.fail=False
            first=scoped.transition(store,[self.parent,*store.journal])
            second=scoped.transition(store,[self.parent,*store.journal])
            self.assertEqual(first,second);self.assertEqual(len(store.journal),1)
            self.assertEqual((store.root/store.checkpoint_path(self.parent)).read_bytes(),original)
            self.assertEqual(first[0]['from_block'],self.cp['next_block'])


def native_log(topic,words):
    return {'address':base.VAULT,'transactionHash':'0x'+'1'*64,'blockHash':'0x'+'2'*64,
        'blockNumber':'0x64','transactionIndex':'0x2','logIndex':'0x3','removed':False,
        'topics':[topic],'data':'0x'+''.join(format(word%(2**256),'064x') for word in words)}


class VariantTests(unittest.TestCase):
    def test_alternate_exact_integers_and_original_raw_provenance(self):
        values=[9,2**256-1,3,4,5,6,-7,2**255+1]
        log=native_log(scoped.UPDATE_POSITION_WITH_MARK_TOPIC,values);original=deepcopy(log)
        row=scoped.normalize_log({'scope':'test'},log)
        self.assertEqual(row['event_name'],'UpdatePosition')
        self.assertEqual(row['abi_status'],'matched-retained-historical-signature')
        self.assertEqual(row['size'],str(2**256-1));self.assertEqual(row['realisedPnl'],'-7')
        self.assertEqual(row['markPrice'],str(2**255+1));self.assertIsNone(row['decision_asset'])
        self.assertEqual(row['data_raw'],log['data']);self.assertEqual(row['topics_raw'],log['topics'])
        self.assertIsNone(row['timestamp']);self.assertEqual(row['table_role'],'position_events')
        self.assertEqual(log,original)
        self.assertEqual(base.normalize_log({'scope':'test'},log)['abi_status'],'unknown-event-signature')
        import pyarrow as pa
        import pyarrow.parquet as pq
        rebuilt=pq.read_table(pa.BufferReader(parquet_bytes([row]))).to_pylist()[0]
        self.assertEqual(rebuilt['size'],row['size']);self.assertEqual(rebuilt['markPrice'],row['markPrice'])

    def test_alternate_unexpected_layout_not_silently_accepted(self):
        log=native_log(scoped.UPDATE_POSITION_WITH_MARK_TOPIC,[0]*7)
        self.assertEqual(scoped.normalize_log({},log)['abi_status'],'known-signature-unexpected-layout')
        log=native_log(scoped.UPDATE_POSITION_WITH_MARK_TOPIC,[0]*8)
        log['topics'].append('0x'+'0'*64)
        self.assertEqual(scoped.normalize_log({},log)['abi_status'],'known-signature-unexpected-layout')
        log=native_log(scoped.UPDATE_POSITION_WITH_MARK_TOPIC,[0]*8);log['data']='0xg'+log['data'][3:]
        self.assertEqual(scoped.normalize_log({},log)['abi_status'],'invalid-known-layout')

    def test_existing_layout_normalization_and_parquet_bytes_unchanged(self):
        for topic,(name,fields) in base.EVENT_LAYOUTS.items():
            log=native_log(topic,[0]*len(fields));task={'scope':'stable'}
            with self.subTest(event=name):
                before=base.normalize_log(task,log);after=scoped.normalize_log(task,log)
                self.assertEqual(before,after)
                self.assertEqual(parquet_bytes([before]),parquet_bytes([after]))

    def test_all_pinned_source_and_abi_position_variants_covered(self):
        directory=Path('/Users/daniel/Datasets/gmx-arbitrum/work/reference-handoff-2026-09-14/agentic-risk-team-handoff/.local/gmx-audit/v1/evidence')
        if not directory.exists():self.skipTest('Retained source evidence not installed')
        from gmx_local_rules import keccak_digest
        required=base.POSITION_EVENTS|{'CollectMarginFees'}
        observed=set()
        for filename,pin in scoped.SOURCE_LAYOUTS.items():
            body=(directory/filename).read_bytes();self.assertEqual(digest(body),pin)
            if filename.endswith('.sol'):
                declarations=re.findall(r'event\s+(\w+)\s*\((.*?)\)\s*;',body.decode(),re.S)
                signatures=[]
                for name,args in declarations:
                    if name not in required:continue
                    fields=[tuple(reversed(arg.strip().split())) for arg in args.split(',')]
                    self.assertTrue(all(len(field)==2 for field in fields),'Indexed/dynamic event declaration changed')
                    signatures.append((name,fields))
            elif filename=='vault-indexed-abi.response.json':
                signatures=[]
                for declaration in json.loads(body):
                    if declaration.get('type')!='event' or declaration['name'] not in required:continue
                    self.assertFalse(any(x['indexed'] for x in declaration['inputs']))
                    signatures.append((declaration['name'],[(x['name'],x['type']) for x in declaration['inputs']]))
            else:
                for signature in json.loads(body):
                    if signature.split('(')[0] in required:
                        self.assertIn('0x'+keccak_digest(signature.encode()).hex(),scoped.TOPICS)
                continue
            self.assertEqual({name for name,_ in signatures},required)
            for name,fields in signatures:
                signature=name+'('+','.join(kind for _,kind in fields)+')'
                topic='0x'+keccak_digest(signature.encode()).hex();observed.add(topic)
                self.assertEqual(scoped.EVENT_LAYOUTS[topic],(name,tuple(fields)))
        self.assertEqual(observed,set(scoped.TOPICS))


if __name__=='__main__': unittest.main()
