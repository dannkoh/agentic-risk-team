"""Offline exact-block fallback binding, exclusion and replay tests."""
import base64
from copy import deepcopy
import gzip
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import gmx_local_log_fallback as fallback
import gmx_local_rules as rules
from gmx_local_store import Store, Deferred, canonical, digest

# First log from the retained 94-log blockHash probe, response body SHA256:
# f256de6a2aa4e26339ad4c567792474e66cacfffb13335f68ef2eea50e227080.
LOG = json.loads(gzip.decompress(base64.b64decode('H4sIAAAAAAACE+1Yy25UMQz9l7vuIk7iR/oFsGHFDrFwYgcqOp1qZkCVEP+OmYoiFl0FVVStdR+6sezE8Ykf9/umZgc/HrfLLd0NcW+gWLOwdSzSOCE5ZGsCDZCsSM6zbxdbv96PL2/0+PksaFKSujEglJIQePQpU0uRaZaAWubSWqqZEdyoTs9FKGUAndjYfyt893XX/XCv0hG7PXDeX+38eNLd7ZlJ1Fgbt+CanvQ8lh4hS2GKq7SiVuPlaL1bq7NbxpliZfHJdaQlojXxpIvyibEQckWkRs41PTH5mjgs7l+WNfmyaH5ZnL8u+p/yogGrgKH0vGnRflhewKKGJ/N/Tp1LzWgZJmQStX/jAGQioMFI+ALx89LPz2v8ePbxw0U6MhcvwkUpE04lby42Ir1nkCi43CpECcjBrBmQZ02datKcZDUDc8wIHDVQ7VEHtZeGH3r2+FkjWXYA1cBP3P+b/3OvzE2aQm0dOHGxNtqQ7PHsqWADz2k8CoBI1SI8nLX8OnmD8vQ+jVhBkGZOU7331/yxStGLXu8/vb0xv7vvR2Pg4Lv9N7ftcur10S+20/72akSv/SH4UFhrTcRDGsEwdjBhmpWxKmpRxvB6j44uT5Ba5qA2Si+czWec91AfSqgiGCMbCpWIfx5ATqjROpN5HWrMkEK5BFjiMtHSPbsGirxKOytZjdzbx7DsoDdHHaer/c3DXwF0z9lBITVJ4FotOn5SxzbCVkRxyk16NPLV1KNrjakbj0pdsJaUt7/U/tnZvP34CR8xF2S4EAAA')))
NUMBER = int(LOG['blockNumber'],16)
STAMP = int(LOG['blockTimestamp'],16)
TRIGGER = canonical({'code':-32000,'message':'log query timed out'})
URL = 'https://arbitrum.drpc.org'


class LogFallback(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = {'data_root':str(self.root),'minimum_free_bytes':0,'reserve_disk_fraction':0,
                       'maximum_dataset_bytes':1024**3,'initial_requests_per_second_per_service':1,
                       'exact_block_log_fallback_url':URL}
        (self.root/'config.json').write_text(json.dumps(self.config))
        self.store = Store(self.root,offline=True)
        self.task = {'id':'fixture-config-task','source_module':'gmx_local_rules','protocol':'v2',
                     'entity':'configWrites','dialect':'rpc_logs','service':'arbitrum-public-rpc',
                     'url':rules.RPC_URL,'address':rules.EMITTER,'topics':[None,list(rules.EVENT_TOPICS.values())],
                     'start':STAMP-1,'end':STAMP+1,'from_block':NUMBER,'to_block_exclusive':NUMBER+1}
        self.header = {'number':hex(NUMBER),'hash':LOG['blockHash'],'timestamp':hex(STAMP),'parentHash':'0x'+'11'*32}
        self.header_payload = fallback._request('eth_getBlockByNumber',[hex(NUMBER),False])
        self.log_payload = fallback._payload(self.task,block_hash=LOG['blockHash'])
        self.header_ref = self.cache(self.task,self.header_payload,self.header)
        self.log_ref = self.cache({**self.task,'url':URL},self.log_payload,[LOG])
        network = patch.object(socket.socket,'connect',side_effect=AssertionError('Network forbidden'))
        network.start();self.addCleanup(network.stop)

    def cache(self,task,payload,result):
        response = {'jsonrpc':'2.0','id':1,'result':result};body=canonical(response)
        fingerprint = digest(canonical({'url':task['url'],'method':'POST','payload':payload}).encode())
        envelope = {'url':task['url'],'method':'POST','service':task['service'],'request':payload,
                    'request_fingerprint':fingerprint,'success':True,'status':200,'truncated':False,
                    'body':body,'body_sha256':digest(body.encode()),'response_bytes':len(body.encode())}
        ref = self.store.raw_folder(task)+'/'+fingerprint+'.jsonl.gz'
        self.store.write_bytes(ref,gzip.compress(canonical(envelope).encode(),mtime=0),immutable=True)
        return ref

    def envelope(self,ref):
        return json.loads(gzip.decompress((self.root/ref).read_bytes()))

    def replace(self,ref,envelope):
        (self.root/ref).write_bytes(gzip.compress(canonical(envelope).encode(),mtime=0))

    def page(self,ref,extra=None):
        return {'from_block':NUMBER,'to_block_exclusive':NUMBER+1,'raw_ref':ref,
                'raw_sha256':digest((self.root/ref).read_bytes()),**(extra or {})}

    def test_cached_recovery_preserves_task_service_filter_and_replays_after_restart(self):
        original = deepcopy(self.task);raw={r:(self.root/r).read_bytes() for r in (self.header_ref,self.log_ref)}
        with patch.object(self.store,'request',wraps=self.store.request) as request:
            logs,ref,extra = fallback.recover(self.store,self.task,NUMBER,Deferred(TRIGGER,splittable=True))
        self.assertEqual(logs,[LOG]);self.assertEqual(ref,self.log_ref)
        self.assertEqual(self.task,original)
        self.assertEqual([call.args[0]['service'] for call in request.call_args_list],[self.task['service']]*2)
        self.assertEqual([call.args[0]['id'] for call in request.call_args_list],[self.task['id']]*2)
        self.assertEqual(request.call_args_list[0].args[0]['url'],self.task['url'])
        self.assertEqual(request.call_args_list[1].args[0]['url'],URL)
        self.assertEqual(request.call_args_list[1].args[1]['params'][0],{
            'address':self.task['address'],'topics':self.task['topics'],'blockHash':LOG['blockHash']})
        self.assertEqual(self.store.stats['cache_hits'],2)
        self.assertEqual(extra['fallback_header_sha256'],digest(raw[self.header_ref]))
        page = self.page(ref,extra)
        restart = Store(self.root,offline=True);restart.config.pop('exact_block_log_fallback_url')
        with patch.object(restart,'request',side_effect=AssertionError('Verifier used transport')):
            self.assertEqual(fallback.verify_page(restart,self.task,page,self.envelope(ref)),[LOG])
        self.assertEqual(raw,{r:(self.root/r).read_bytes() for r in raw})
        self.assertFalse((self.root/'manifests/requests.jsonl').exists())

    def test_http_rate_limits_transport_timeouts_and_other_sources_never_trigger_requests(self):
        excluded = ['HTTP 429','HTTP 500','The read operation timed out',
                    canonical({'code':27,'message':'Unknown state'}),
                    canonical({'code':-32000,'message':'rate limit exceeded'})]
        with patch.object(self.store,'request',side_effect=AssertionError('Ineligible fallback request')):
            for trigger in excluded:
                self.assertIsNone(fallback.recover(self.store,self.task,NUMBER,Deferred(trigger)))
            self.assertIsNone(fallback.recover(self.store,{**self.task,'entity':'vaultLogs'},NUMBER,TRIGGER))
            self.assertIsNone(fallback.recover(self.store,self.task,NUMBER,TimeoutError(TRIGGER)))
            self.assertIsNone(fallback.recover(self.store,self.task,NUMBER,{'code':-32000,'message':'log query timed out','status':429}))
            self.store.config.pop('exact_block_log_fallback_url')
            self.assertIsNone(fallback.recover(self.store,self.task,NUMBER,TRIGGER))

    def test_only_explicit_evidenced_url_is_accepted(self):
        for url in ('http://arbitrum.drpc.org','https://arbitrum.drpc.org/','https://example.invalid',True,[]):
            self.store.config['exact_block_log_fallback_url']=url
            with self.subTest(url=url),patch.object(self.store,'request',side_effect=AssertionError('Unapproved URL request')):
                with self.assertRaisesRegex(ValueError,'evidenced HTTPS'):
                    fallback.recover(self.store,self.task,NUMBER,TRIGGER)

    def test_pinned_header_tamper_and_page_hash_tamper_fail_offline_replay(self):
        _,ref,extra=fallback.recover(self.store,self.task,NUMBER,TRIGGER);page=self.page(ref,extra)
        envelope=self.envelope(ref)
        altered={**page,'fallback_block_hash':'0x'+'ff'*32}
        with self.assertRaisesRegex(ValueError,'block hash differs'):
            fallback.verify_page(self.store,self.task,altered,envelope)
        header_env=self.envelope(self.header_ref);header_env['body']+=' '
        self.replace(self.header_ref,header_env)
        with self.assertRaisesRegex(ValueError,'raw checksum differs'):
            fallback.verify_page(self.store,self.task,page,envelope)

    def test_wrong_header_height_time_or_request_binding_is_rejected_before_log_request(self):
        original=(self.root/self.header_ref).read_bytes()
        for defect in ('height','time','request','checksum'):
            with self.subTest(defect=defect):
                env=json.loads(gzip.decompress(original));body=json.loads(env['body'])
                if defect=='height':body['result']['number']=hex(NUMBER+1)
                if defect=='time':body['result']['timestamp']=hex(STAMP+1)
                if defect=='request':env['request']['params'][0]=hex(NUMBER+1)
                env['body']=canonical(body);env['body_sha256']=digest(env['body'].encode());env['response_bytes']=len(env['body'].encode())
                if defect=='checksum':env['body_sha256']='00'*32
                self.replace(self.header_ref,env)
                with patch.object(self.store,'request',wraps=self.store.request) as request:
                    with self.assertRaises(ValueError):fallback.recover(self.store,self.task,NUMBER,TRIGGER)
                self.assertEqual(request.call_count,1)
        (self.root/self.header_ref).write_bytes(original)

    def test_wrong_log_hash_and_removed_flag_are_rejected(self):
        original=(self.root/self.log_ref).read_bytes()
        for field,value in (('blockHash','0x'+'ff'*32),('removed',True),('blockNumber',hex(NUMBER+1))):
            with self.subTest(field=field):
                env=json.loads(gzip.decompress(original));body=json.loads(env['body']);body['result'][0][field]=value
                env['body']=canonical(body);env['body_sha256']=digest(env['body'].encode());env['response_bytes']=len(env['body'].encode())
                self.replace(self.log_ref,env)
                with self.assertRaises(ValueError):fallback.recover(self.store,self.task,NUMBER,TRIGGER)
        (self.root/self.log_ref).write_bytes(original)

    def test_normal_numeric_page_verifies_original_address_topics_and_range(self):
        payload=fallback._payload(self.task,lo=NUMBER,hi=NUMBER+1)
        ref=self.cache(self.task,payload,[LOG]);page=self.page(ref);env=self.envelope(ref)
        self.assertEqual(fallback.verify_page(self.store,self.task,page,env),[LOG])
        env['request']['params'][0]['toBlock']=hex(NUMBER+1)
        env['request_fingerprint']=digest(canonical({'url':self.task['url'],'method':'POST','payload':env['request']}).encode())
        self.replace(ref,env);page=self.page(ref)
        with self.assertRaisesRegex(ValueError,'request binding differs'):
            fallback.verify_page(self.store,self.task,page,env)

    def test_empty_fallback_still_requires_exact_header_proof_and_never_completes_a_task(self):
        env=self.envelope(self.log_ref)
        env['body']=canonical({'jsonrpc':'2.0','id':1,'result':[]})
        env['body_sha256']=digest(env['body'].encode());env['response_bytes']=len(env['body'].encode())
        self.replace(self.log_ref,env)
        logs,ref,extra=fallback.recover(self.store,self.task,NUMBER,TRIGGER)
        self.assertEqual(logs,[])
        self.assertEqual(fallback.verify_page(self.store,self.task,self.page(ref,extra),env),[])
        self.assertNotIn('complete_historical_rule_inventory',extra)
        self.assertFalse((self.root/self.store.checkpoint_path(self.task)).exists())
        with self.assertRaisesRegex(ValueError,'strategy/scope/trigger'):
            fallback.verify_page(self.store,{**self.task,'from_block':NUMBER-1},
                                 {**self.page(ref,extra),'from_block':NUMBER-1},env)


if __name__=='__main__':unittest.main()
