"""Evidence boundary and persistence tests; fixtures are not learned lessons."""
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from gmx_pilot.evidence import EvidenceStore, EvidenceError


def state(equity='1000', quantity='2'):
    return dict(account=dict(equity=equity, cash='900'),
                risk=dict(drawdown='0.02', room='80'),
                positions=[dict(leg_id='eth-long', asset='ETH', side=1,
                                qty=quantity, notional='4000', entry='1950',
                                unrealised='100', source_links=['source:original'])])


class EvidenceFixture(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / 'evidence.sqlite'
        self.store = EvidenceStore(self.path)
        self.store.register_run('a', 'experiment', 'monitor', 'capital1000', 'account-a')
        self.store.register_run('b', 'experiment', 'monitor', 'capital1000', 'account-b', condition='no_notes')
        self.store.register_run('other-policy', 'experiment', 'baseline', 'capital1000', 'account-a')
        self.store.register_run('other-capital', 'experiment', 'monitor', 'capital10000', 'account-b')
        self.store.register_run('other-experiment', 'elsewhere', 'monitor', 'capital1000', 'account-b')
        self.store.register_run('same-account', 'experiment', 'monitor', 'capital1000', 'account-a')
        self.store.record_review('r', 'a', 100, ['scheduled'], state())
        self.store.record_request('q', 'a', 'r', 110, 120, {'quantity': '0.37'})
        self.store.record_action('pending', 'q', 110, 'pending', {'status': 'pending'})
        self.store.record_action('filled', 'q', 130, 'filled', {'quantity': '0.37', 'price': '2010', 'fee': '0.37185'})
        self.store.record_outcome('hour', 'a', review_id='r', request_id='q',
            measurement='equity_change', value='12.30', units='USDT', period_start_ms=130,
            period_end_ms=3600130, availability_time_ms=3600130,
            evidence={'accounting': 'recorded simulation'}, evidence_refs=['action:filled'])

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def snapshot(self, at=200, **kwargs):
        return self.store.eligible('a', at, **kwargs)


class EligibilityTests(EvidenceFixture):
    def test_review_request_receipt_and_outcome_mature_independently(self):
        with self.snapshot(100) as view:
            self.assertEqual(len(view.query('SELECT * FROM reviews')), 1)
            self.assertEqual(view.query('SELECT * FROM requests'), [])
        with self.snapshot(115) as view:
            case = view.full_case('r')
            self.assertEqual(case['requests'][0]['status'], 'pending')
            self.assertNotIn('2010', json.dumps(case))
            self.assertEqual(case['outcomes'], [])
        with self.snapshot(131) as view:
            case = view.full_case('r')
            self.assertEqual(case['requests'][0]['status'], 'filled')
            self.assertEqual(len(case['actions']), 2)
            self.assertEqual(case['outcomes'], [])
        with self.snapshot(3600130) as view:
            self.assertEqual(view.query('SELECT value_json FROM outcomes'), [{'value_json': '"12.30"'}])

    def test_future_account_processing_does_not_leak_into_earlier_account(self):
        self.store.record_review('b-earlier', 'b', 90, 'scheduled', state('980'))
        self.store.record_review('b-future', 'b', 900, 'scheduled', state('1'))
        with self.snapshot(200, shared_run_ids=['b']) as view:
            self.assertEqual({r['review_id'] for r in view.query('SELECT review_id FROM reviews')}, {'r','b-earlier'})
            self.assertEqual(view.query('SELECT MIN(CAST(equity AS REAL)) AS e FROM reviews'), [{'e':980.0}])
        with self.snapshot(200) as view:
            self.assertEqual(len(view.query('SELECT * FROM reviews')), 1)

    def test_equal_time_cross_account_processing_order_cannot_share_evidence(self):
        self.store.record_review('b-same-time', 'b', 100, 'warning', state())
        self.store.record_request('b-q', 'b', 'b-same-time', 110, 110, {})
        self.store.record_action('b-filled', 'b-q', 130, 'filled', {'price':'2010'})
        with self.snapshot(100, shared_run_ids=['b']) as view:
            self.assertEqual([r['review_id'] for r in view.query('SELECT * FROM reviews')], ['r'])
        with self.snapshot(130, shared_run_ids=['b']) as view:
            statuses = {r['request_id']:r['status'] for r in view.query('SELECT * FROM requests')}
            self.assertEqual(statuses, {'q':'filled', 'b-q':'submitted'})
        with self.snapshot(131, shared_run_ids=['b']) as view:
            self.assertEqual(len(view.query("SELECT * FROM actions WHERE action_id='b-filled'")), 1)

    def test_run_policy_capital_and_experiment_are_not_accidentally_shared(self):
        for identity in ('other-policy','other-capital','other-experiment','same-account'):
            with self.subTest(identity=identity), self.assertRaises(EvidenceError):
                self.snapshot(shared_run_ids=[identity])
        # Conditions may differ while a deliberate raw-evidence allowlist is the same.
        with self.snapshot(shared_run_ids=['b'], learning=False) as view:
            self.assertEqual({r['run_id'] for r in view.query('SELECT * FROM runs')}, {'a','b'})

    def test_alternative_outcomes_need_explicit_permission_and_keep_provenance(self):
        self.store.record_outcome('alternative', 'a', review_id='r',
            measurement='equity_difference', value='4', units='USDT', period_start_ms=100,
            period_end_ms=150, availability_time_ms=160, evidence={'requested_quantity':'0.713'},
            provenance='alternative_replay', alternative_run_id='other-policy')
        self.store.add_note('interpretation', 1, 'a', 'Fixture interpretation', 170,
                            evidence_refs=['outcome:alternative'])
        with self.snapshot() as view:
            self.assertEqual(view.query('SELECT * FROM outcomes'), [])
            self.assertEqual(view.query('SELECT * FROM notes'), [])
        with self.snapshot(alternative_run_ids=['other-policy']) as view:
            self.assertEqual(view.query('SELECT provenance,alternative_run_id FROM outcomes'),
                             [{'provenance':'alternative_replay','alternative_run_id':'other-policy'}])
            self.assertEqual(len(view.query('SELECT * FROM notes')), 1)
            # Permission exposes the measured comparison, not another policy's ledger.
            self.assertEqual(view.query("SELECT * FROM runs WHERE run_id='other-policy'"), [])
        with self.assertRaises(EvidenceError):
            self.snapshot(alternative_run_ids=['other-experiment'])

    def test_materialized_surface_stays_unchanged_after_writer_advances(self):
        with self.snapshot(115) as view:
            self.store.record_review('later-review', 'a', 140, 'warning', state('960'))
            self.assertEqual(len(view.query('SELECT * FROM reviews')), 1)
            self.assertEqual(view.query('SELECT status FROM requests'), [{'status':'pending'}])

    def test_sql_cannot_escape_to_base_tables_files_or_mutations(self):
        with self.snapshot() as view:
            for sql in ["ATTACH DATABASE '/tmp/forbidden.sqlite' AS outside",
                        'PRAGMA database_list', 'PRAGMA query_only=OFF',
                        "SELECT load_extension('anything')", "SELECT readfile('/etc/passwd')",
                        "SELECT writefile('/tmp/nope','x')", 'SELECT * FROM checkpoints',
                        'SELECT * FROM sqlite_master', 'DELETE FROM reviews',
                        "SELECT 1; SELECT 2", 'CREATE TABLE secrets(x)',
                        'SELECT * FROM pragma_database_list',
                        "SELECT * FROM pragma_table_info('reviews')"]:
                with self.subTest(sql=sql), self.assertRaises(EvidenceError):
                    view.query(sql)
            self.assertFalse(Path('/tmp/forbidden.sqlite').exists())

    def test_sql_calculations_joins_ctes_and_schema_work_without_predetermined_query(self):
        with self.snapshot() as view:
            rows = view.query('WITH p AS (SELECT CAST(quantity AS REAL) q, CAST(entry_price AS REAL) entry FROM review_positions) SELECT SUM(q*entry) AS basis FROM p')
            self.assertEqual(rows, [{'basis':3900.0}])
            self.assertEqual(view.query('SELECT r.review_id,p.asset FROM reviews r JOIN review_positions p USING(review_id)'), [{'review_id':'r','asset':'ETH'}])
            docs = view.field_descriptions()
            self.assertIn('UTC epoch ms', docs['reviews']['description'])
            self.assertIn('quantity', {field['name'] for field in docs['review_positions']['fields']})
            docs['reviews']['fields'].clear()
            self.assertTrue(view.field_descriptions()['reviews']['fields'])

    def test_query_deadline_interrupts_runaway_recursive_calculation(self):
        with self.snapshot(query_timeout_seconds=0.001) as view:
            with self.assertRaisesRegex(EvidenceError, 'interrupted'):
                view.query('WITH RECURSIVE x(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM x) SELECT SUM(i) FROM x')
            self.assertEqual(view.query('SELECT 2+2 AS value'), [{'value':4}])


class NotesAndPersistenceTests(EvidenceFixture):
    def test_note_support_and_later_revision_availability(self):
        with self.assertRaisesRegex(EvidenceError, 'not available'):
            self.store.add_note('n', 1, 'a', 'Too soon', 200, evidence_refs=['outcome:hour'])
        self.store.add_note('n', 1, 'a', 'Partial evidence, unanswered question.', 140,
                            evidence_refs=['action:filled'])
        self.store.add_note('n', 2, 'a', 'Fixture revision after follow-up.', 3600200,
                            evidence_refs=['outcome:hour'], supersedes_revision=1)
        with self.snapshot(200) as view:
            self.assertEqual(view.query('SELECT revision,is_current_revision FROM notes'), [{'revision':1,'is_current_revision':1}])
            self.assertEqual(view.search_notes('UNANSWERED')[0]['revision'], 1)
            self.assertEqual(view.freeze_notes(), {'n':1})
        with self.snapshot(3600200) as view:
            self.assertEqual(view.query('SELECT revision,is_current_revision FROM notes ORDER BY revision'),
                             [{'revision':1,'is_current_revision':0},{'revision':2,'is_current_revision':1}])

    def test_frozen_notes_do_not_freeze_current_state_or_ordinary_outcomes(self):
        self.store.add_note('n', 1, 'a', 'First', 140, evidence_refs=['action:filled'])
        self.store.add_note('n', 2, 'a', 'Second', 3600200, evidence_refs=['outcome:hour'], supersedes_revision=1)
        self.store.record_review('later', 'a', 3600300, 'scheduled', state('1100'))
        with self.snapshot(3600400, note_freeze={'n':1}) as view:
            self.assertEqual(view.query('SELECT text FROM notes'), [{'text':'First'}])
            self.assertEqual(len(view.query('SELECT * FROM outcomes')), 1)
            self.assertEqual(len(view.query('SELECT * FROM reviews')), 2)
        with self.snapshot(3600400, learning=False) as view:
            self.assertEqual(view.query('SELECT * FROM notes'), [])
            self.assertEqual(len(view.query('SELECT * FROM outcomes')), 1)
        with self.snapshot(3600400, note_freeze={}) as view:
            self.assertEqual(view.query('SELECT * FROM notes'), [])

    def test_selected_frozen_content_does_not_expose_its_excluded_supporting_revision(self):
        self.store.add_note('n', 1, 'a', 'First', 140)
        self.store.add_note('n', 2, 'a', 'Second', 160, supersedes_revision=1)
        self.store.add_note('dependent', 1, 'a', 'Depends on second', 170, evidence_refs=['note:n:2'])
        with self.snapshot(note_freeze={'n':1,'dependent':1}) as view:
            self.assertEqual({r['note_id'] for r in view.query('SELECT note_id FROM notes')}, {'n','dependent'})
            self.assertEqual(view.query("SELECT text FROM notes WHERE note_id='n'"),[{'text':'First'}])
            self.assertEqual(view.query("SELECT * FROM evidence_refs WHERE evidence_ref='note:n:2'"),[])

    def test_no_note_is_required_and_free_text_is_not_constrained(self):
        with self.snapshot() as view:
            self.assertEqual(view.search_notes('anything'), [])
        self.store.add_note('arbitrary', 1, 'a', '', 140, tags=None, status=None)
        with self.snapshot() as view:
            self.assertEqual(view.query('SELECT text,tags_json,status FROM notes'), [{'text':'','tags_json':'null','status':None}])

    def test_revision_is_immutable_and_must_follow_previous(self):
        self.store.add_note('n', 1, 'a', 'First', 140)
        self.store.add_note('n', 1, 'a', 'First', 140)
        with self.assertRaisesRegex(EvidenceError, 'Conflicting'):
            self.store.add_note('n', 1, 'a', 'Changed in place', 140)
        for revision, prior, at in ((3,1,150),(2,None,150),(2,1,130)):
            with self.subTest(revision=revision, prior=prior, at=at), self.assertRaises(EvidenceError):
                self.store.add_note('n', revision, 'a', 'Wrong successor', at, supersedes_revision=prior)

    def test_tool_results_mature_at_completion_and_failed_calls_are_preserved(self):
        self.store.record_tool_trace('tool', 'a', 'sql', 105, 150,
            {'sql':'SELECT 1'}, {'error':'query failed'}, review_id='r', error='query failed')
        with self.snapshot(149) as view:
            self.assertEqual(view.query('SELECT * FROM tool_traces'), [])
        with self.snapshot(150) as view:
            self.assertEqual(view.full_case('r')['tool_traces'][0]['error'], 'query failed')

    def test_copied_note_trace_does_not_escape_nonlearning_or_frozen_surface(self):
        self.store.add_note('n',1,'a','Earlier interpretation',140)
        self.store.add_note('n',2,'a','Later interpretation',160,supersedes_revision=1)
        with self.snapshot(170) as view:
            result = view.query('SELECT text FROM notes WHERE is_current_revision=1')
            refs = view.last_query_evidence_refs
            self.assertIn('note:n:2', refs)
        self.store.record_tool_trace('retrieval','a','sql',170,171,{'sql':'SELECT text'},result,
                                    review_id='r',evidence_refs=refs)
        self.store.record_tool_trace('ordinary','a','sql',172,173,{},[{'equity':'1000'}],review_id='r')
        for settings in ({'learning':False}, {'note_freeze':{'n':1}}):
            with self.subTest(settings=settings), self.snapshot(**settings) as view:
                rows = view.query('SELECT trace_id FROM tool_traces')
                self.assertEqual(rows,[{'trace_id':'ordinary'}])
                self.assertNotIn('Later interpretation',json.dumps(view.full_case('r')))

    def test_aggregate_queries_and_cached_repeats_preserve_note_dependencies(self):
        self.store.add_note('n',1,'a','A fixture interpretation',140)
        with self.snapshot() as view:
            for _ in range(2):
                self.assertEqual(view.query('SELECT COUNT(*) AS n FROM notes'),[{'n':1}])
                self.assertEqual(view.last_query_evidence_refs,['note:n:1'])
                self.assertEqual(view.query('SELECT COUNT(*) AS n FROM reviews'),[{'n':1}])
                self.assertEqual(view.last_query_evidence_refs,[])

    def test_cross_type_support_matures_and_transitive_note_trace_dependencies_survive(self):
        self.store.add_note('n',1,'a','Hypothesis selected for a calculation',140)
        self.store.record_outcome('calculation','a',measurement='arbitrary comparison',value='3',units='USDT',
            period_start_ms=140,period_end_ms=150,availability_time_ms=160,evidence={},evidence_refs=['note:n:1'])
        self.store.record_tool_trace('derived','a','sql',170,171,{},[{'value':'3'}],
                                    evidence_refs=['outcome:calculation'])
        with self.snapshot() as view:
            self.assertEqual(view.query('SELECT COUNT(*) AS n FROM outcomes'),[{'n':1}])
            self.assertEqual(view.last_query_evidence_refs,['note:n:1'])
            self.assertEqual(view.query('SELECT COUNT(*) AS n FROM tool_traces'),[{'n':1}])
            self.assertEqual(view.last_query_evidence_refs,['note:n:1'])
        with self.snapshot(learning=False) as view:
            self.assertEqual(view.query('SELECT * FROM outcomes'),[])
            self.assertEqual(view.query('SELECT * FROM tool_traces'),[])

    def test_unsaved_interpretation_is_hidden_from_frozen_and_nonlearning_readers(self):
        self.store.add_note('n',1,'a','Published interpretation',140)
        self.store.record_tool_trace('proposal','a','write_note',150,151,
            {'text':'An unpublished proposed lesson'}, {'error':'invalid revision'},
            review_id='r',error='invalid revision',evidence_refs=['note:n:1'],interpretation=True)
        self.store.record_tool_trace('ordinary','a','market_history',155,156,{},[{'price':'2010'}],review_id='r')
        for settings in ({'learning':False},{'note_freeze':{'n':1}}):
            with self.subTest(settings=settings),self.snapshot(**settings) as view:
                self.assertEqual(view.query('SELECT trace_id FROM tool_traces'),[{'trace_id':'ordinary'}])
                self.assertNotIn('unpublished',json.dumps(view.full_case('r')))
        with self.snapshot(note_freeze={'n':1}) as view:
            self.assertEqual(view.query('SELECT text FROM notes'),[{'text':'Published interpretation'}])

    def test_sql_and_full_case_cannot_copy_unsaved_interpretation_past_boundary(self):
        self.store.record_tool_trace('proposal','a','model_response',140,141,{},
                                    {'text':'Uncommitted interpretation'},review_id='r',interpretation=True)
        with self.snapshot(160) as view:
            self.assertEqual(view.query('SELECT COUNT(*) AS n FROM tool_traces'),[{'n':1}])
            self.assertEqual(view.last_query_evidence_refs,['tool:proposal'])
            copied=view.full_case('r')
            self.assertEqual(view.last_query_evidence_refs,['tool:proposal'])
            refs=view.last_query_evidence_refs
        self.store.record_tool_trace('copy','a','case',160,161,{},copied,evidence_refs=refs)
        for settings in ({'learning':False},{'note_freeze':{}}):
            with self.subTest(settings=settings),self.snapshot(**settings) as view:
                self.assertEqual(view.query('SELECT * FROM tool_traces'),[])

    def test_frozen_selected_note_survives_hidden_support_without_exposing_raw_copies(self):
        self.store.record_tool_trace('interpretation','a','model_response',140,141,{},
            {'text':'Private proposal with extra discarded text'},review_id='r',interpretation=True)
        self.store.record_tool_trace('copy','a','case',145,146,{},
            {'text':'Private proposal with extra discarded text'},evidence_refs=['tool:interpretation'])
        self.store.record_outcome('derived','a',measurement='investigation',value={'text':'Private proposal'},
            units='description',period_start_ms=141,period_end_ms=150,availability_time_ms=150,
            evidence={},evidence_refs=['tool:copy'])
        self.store.add_note('approved',1,'a','The selected, published interpretation',160,
                            evidence_refs=['outcome:derived'])
        with self.snapshot(note_freeze={'approved':1}) as view:
            self.assertEqual(view.query('SELECT text FROM notes'),[{'text':'The selected, published interpretation'}])
            self.assertEqual(view.query('SELECT * FROM tool_traces'),[])
            self.assertEqual(view.query('SELECT * FROM outcomes'),[])
            self.assertNotIn('discarded',json.dumps(view.full_case('r')))
            self.assertEqual(view.query("SELECT * FROM evidence_refs WHERE evidence_ref='outcome:derived'"),[])

    def test_frozen_selection_cannot_override_time_or_scope_of_private_support(self):
        self.store.record_review('foreign','other-policy',140,'scheduled',state())
        self.store.record_tool_trace('foreign-support','a','model_response',150,151,{},
            {'text':'unsupported policy comparison'},evidence_refs=['review:foreign'],interpretation=True)
        self.store.add_note('unsupported',1,'a','Explicit selection still needs permitted support',160,
                            evidence_refs=['tool:foreign-support'])
        self.store.record_tool_trace('late-support','a','model_response',300,301,{}, {},interpretation=True)
        self.store.add_note('later',1,'a','Not available earlier',302,evidence_refs=['tool:late-support'])
        with self.snapshot(200,note_freeze={'unsupported':1,'later':1}) as view:
            self.assertEqual(view.query('SELECT * FROM notes'),[])
        with self.snapshot(303,note_freeze={'unsupported':1,'later':1}) as view:
            self.assertEqual(view.query('SELECT note_id FROM notes'),[{'note_id':'later'}])

    def test_transaction_rollback_keeps_receipt_and_account_checkpoint_consistent(self):
        self.store.save_checkpoint('a', {'cash':'1000','peak':'1010','pending':['second']})
        with self.assertRaises(RuntimeError):
            with self.store.transaction():
                self.store.record_request('second', 'a', 'r', 160, 170, {'quantity':'0.19'})
                self.store.record_action('second-filled', 'second', 180, 'filled', {'fee':'0.19'})
                self.store.save_checkpoint('a', {'cash':'999.81','peak':'1010','pending':[]}, expected_revision=1)
                raise RuntimeError('simulated interruption before commit')
        self.assertEqual(self.store.load_checkpoint('a')['state']['cash'], '1000')
        with self.snapshot() as view:
            self.assertEqual(view.query("SELECT * FROM requests WHERE request_id='second'"), [])

    def test_restart_keeps_pending_status_peak_revision_and_duplicate_submission(self):
        with self.store.transaction():
            self.store.save_checkpoint('a', {'peak':'1100','equity':'900','clock_ms':115,'pending':['q']}, expected_revision=0)
        self.store.close()
        self.store = EvidenceStore(self.path)
        checkpoint = self.store.load_checkpoint('a')
        self.assertEqual(checkpoint, {'revision':1,'state':{'peak':'1100','equity':'900','clock_ms':115,'pending':['q']}})
        self.store.record_request('q', 'a', 'r', 110, 120, {'quantity':'0.37'})
        with self.assertRaisesRegex(EvidenceError, 'Conflicting'):
            self.store.record_request('q', 'a', 'r', 110, 120, {'quantity':'0.38'})
        self.store.record_action('filled', 'q', 130, 'filled', {'quantity':'0.37','price':'2010','fee':'0.37185'})
        with self.snapshot(131) as view:
            self.assertEqual(len(view.query('SELECT * FROM requests')), 1)
            self.assertEqual(len(view.query("SELECT * FROM actions WHERE status='filled'")), 1)
        with self.assertRaisesRegex(EvidenceError, 'stale writer'):
            self.store.save_checkpoint('a', {'peak':'900'}, expected_revision=0)

    def test_trusted_outbox_participates_in_the_same_transaction_but_is_not_queryable(self):
        self.store.connection.execute('CREATE TABLE numerical_outbox(batch_id TEXT PRIMARY KEY, payload TEXT)')
        with self.store.transaction():
            self.store.connection.execute('INSERT INTO numerical_outbox VALUES (?,?)', ('one','row'))
            self.store.save_checkpoint('a', {'outbox':'one'})
        with self.snapshot() as view, self.assertRaises(EvidenceError):
            view.query('SELECT * FROM numerical_outbox')
        self.assertEqual(self.store.connection.execute('SELECT COUNT(*) FROM numerical_outbox').fetchone()[0], 1)

    def test_temporal_and_link_errors_do_not_write_misleading_evidence(self):
        with self.assertRaises(EvidenceError):
            self.store.record_review('bad-review','a',200,'scheduled',state(),availability_time_ms=199)
        with self.assertRaises(EvidenceError):
            self.store.record_request('bad-request','b','r',110,120,{})
        with self.assertRaises(EvidenceError):
            self.store.record_action('bad-action','q',109,'filled',{})
        with self.assertRaises(EvidenceError):
            self.store.record_outcome('bad-outcome','a',measurement='pnl',value=1,units='USDT',
                period_start_ms=100,period_end_ms=201,availability_time_ms=200,evidence={})
        with self.assertRaises(EvidenceError):
            self.store.add_note('bad-note',1,'a','unsupported',200,evidence_refs=['outcome:missing'])


if __name__ == '__main__':
    unittest.main()
