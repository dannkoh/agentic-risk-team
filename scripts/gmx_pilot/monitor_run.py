"""Run or resume the local portfolio monitor on frozen development windows."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import resource
import sqlite3
import shutil
import time

import duckdb

from .data import Market, save_json, sha, serial
from .development_market import ParquetTradeTape
from .engine import Engine
from .evidence import EvidenceStore
from .execution_tool import ExecutionTool
from .execution_verification import ordinary_events, rows
from .market_features import MarketFeatures
from .model_runtime import OpenAIModel
from .monitor_runtime import AccountRuntime, run_accounts, digest
from .observations import SharedMarketHistory
from .runtime_state import HistoryWriter

BASE = Path('/Users/daniel/Documents/Codex/2026-09-14/files-pasted-by-the-user-gmx')
DEFAULTS = dict(scenario_id='A_10000', policy_id='portfolio_monitor', experiment_id='development_mechanics',
    condition='learning',notes_mode='learning',daily_reflection=True,indicator_lookback_minutes=60,
    schedule=dict(interval_ms=7200000,entry='0.06',step='0.02',recovery='0.04',skip_flat=True,reflection_anchor_ms=0),
    execution_delay_ms=0,measurement_horizons_ms=[3600000],fixture_tool_elapsed_ms=5,
    feature_availability_delay_ms=0)


def pin(path):
    path = Path(path).resolve()
    return dict(path=str(path),sha256=sha(path),bytes=path.stat().st_size)


def seed_evidence(source, output):
    """Publish an immutable evidence seed and resumably prepare its working copy.

    The pending marker authorises recovery of only this helper's staged files.
    An arbitrary pre-existing working database is never replaced. The snapshot
    is fixed before preparation, so later source writes cannot enter a retry.
    """
    from .development_market import atomic_json
    source, output = source.resolve(),output.resolve()
    snapshot, metadata = output/'seed-evidence.sqlite',output/'seed-evidence.json'
    target, pending = output/'evidence.sqlite',output/'seed-evidence.pending.json'
    snapshot_stage = output/'.seed-snapshot.sqlite.tmp'
    working_stage = output/'.seed-working.sqlite.tmp'
    keep = {'runs','reviews','review_positions','requests','actions','outcomes','notes','tool_traces'}

    def check_schema(connection):
        if connection.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('Seed SQLite integrity check failed.')
        tables = [r[0] for r in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        if not keep.issubset(tables): raise ValueError('Seed is not a complete monitor evidence store.')
        return tables

    def remove_stage(path):
        # Only fixed importer-owned temporary paths and their SQLite sidecars.
        for suffix in ('','-wal','-shm','-journal'):
            Path(str(path)+suffix).unlink(missing_ok=True)

    if metadata.exists():
        saved = json.loads(metadata.read_text())
        if str(source) != saved['source'] or pin(snapshot) != saved['snapshot']:
            raise ValueError('Evidence seed identity changed.')
        if not target.exists(): raise ValueError('Seeded working evidence database disappeared.')
        pending.unlink(missing_ok=True)
        return saved
    if pending.exists():
        state = json.loads(pending.read_text())
        if state.get('kind') != 'evidence_seed_publication' or state.get('source') != str(source):
            raise ValueError('Pending evidence seed belongs to a different source.')
    else:
        if target.exists():
            raise ValueError('Cannot seed an existing evidence database; choose a fresh output directory.')
        if snapshot.exists():
            raise ValueError('Unowned seed snapshot already exists; preserve it and use a fresh output directory.')
        state = dict(kind='evidence_seed_publication',source=str(source),snapshot=None,working=None)
        atomic_json(pending,state)
    if target.exists():
        if state.get('working') is None or pin(target)['sha256'] != state['working']['sha256']:
            raise ValueError('Existing evidence target is not the pending prepared copy; it will not be replaced.')
    if state.get('snapshot') is None:
        if not source.is_file(): raise ValueError('Evidence seed must identify an existing SQLite file.')
        remove_stage(snapshot_stage)
        with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as prior, sqlite3.connect(snapshot_stage) as dest:
            check_schema(prior)
            prior.backup(dest)
            check_schema(dest)
            dest.execute('PRAGMA journal_mode=DELETE')
        snapshot_stage.replace(snapshot)
        state['snapshot'] = pin(snapshot)
        atomic_json(pending,state)
    elif pin(snapshot) != state['snapshot']:
        raise ValueError('Pending immutable evidence snapshot changed.')
    if not target.exists():
        remove_stage(working_stage)
        shutil.copyfile(snapshot,working_stage)
        with sqlite3.connect(working_stage) as working:
            working.execute('PRAGMA journal_mode=DELETE')
            tables = check_schema(working)
            working.execute('BEGIN IMMEDIATE')
            for name in tables:
                if name not in keep:
                    working.execute('DROP TABLE "'+name.replace('"','""')+'"')
        state['working'] = pin(working_stage)
        atomic_json(pending,state)
        working_stage.replace(target)
    saved = dict(source=str(source),snapshot=state['snapshot'],
        scope='Immutable copy of prior evidence; no imported runtime state or spending ledger; explicit run allowlists and time boundaries still apply.')
    atomic_json(metadata,saved)
    pending.unlink(missing_ok=True)
    return saved


def prepare(args, stack):
    """Authenticate and share inputs once; no account owns a copy of the tape."""
    from copy import deepcopy
    from decimal import Decimal
    from .runtime_state import ReviewSchedule
    expanded, root = args.expanded.resolve(),args.data_root.resolve()
    selection = json.loads(args.selection.read_text())
    selection_pins = [pin(args.selection),pin(args.coverage)]
    if selection.get('status') != 'frozen_before_new_policy_outcomes' or not selection.get('windows'):
        raise ValueError('Use the frozen, nonempty development-window selection.')
    coverage = json.loads(args.coverage.read_text())
    reference = coverage.get('selection',{})
    if (coverage.get('status') != 'complete'
            or reference.get('sha256') != selection_pins[0]['sha256']
            or reference.get('bytes') != selection_pins[0]['bytes']):
        raise ValueError('Complete finer coverage must reference this exact frozen selection.')
    if args.driver == 'model' and not args.model_config:
        raise ValueError('An explicitly authorised --model-config is required; no model calls made.')
    for item in selection['inputs']:
        if sha(item['path']) != item['sha256']: raise ValueError('Frozen selection dependency changed: '+item['path'])
        selection_pins.append(item)
    manifest = json.loads((expanded/'run-manifest.json').read_text())
    selection_pins.append(pin(expanded/'run-manifest.json'))
    for name in ('config.json','segments.json','source_instructions.parquet'):
        item = next(i for i in manifest['source_artifacts'] if i['path']==name)
        if sha(expanded/name) != item['sha256']: raise ValueError('Prepared source checksum mismatch: '+name)
        selection_pins.append(pin(expanded/name))
    source_config = json.loads((expanded/'config.json').read_text())
    if (source_config['commission'],source_config['slippage'],source_config['extra_forced_exit_charge']) != ('0.0005','0','0'):
        raise ValueError('Prepared accounting convention changed.')
    config = deepcopy(DEFAULTS)
    if args.config:
        supplied = json.loads(args.config.read_text())
        if not isinstance(supplied,dict): raise ValueError('Run configuration must be a JSON object.')
        if 'schedule' in supplied:
            if not isinstance(supplied['schedule'],dict): raise ValueError('Schedule must be a JSON object.')
            supplied['schedule'] = {**config['schedule'],**supplied['schedule']}
        config.update(supplied)
        selection_pins.append(pin(args.config))
    if args.model_config:
        # Configuration contains model/resource limits, never a credential.
        config['model_configuration_pin'] = pin(args.model_config)
    if config['notes_mode'] not in ('learning','none','frozen'): raise ValueError('Unknown notes_mode.')
    if config['notes_mode']=='frozen' and not isinstance(config.get('note_freeze'),dict):
        raise ValueError('Frozen condition requires an explicit note_id-to-revision mapping.')
    if config['notes_mode']!='frozen' and config.get('note_freeze') is not None:
        raise ValueError('note_freeze belongs to notes_mode=frozen; do not silently freeze another condition.')
    for identity, revision in (config.get('note_freeze') or {}).items():
        if not isinstance(identity,str) or not identity.strip() or type(revision) is not int or revision<1:
            raise ValueError('Frozen note revisions require nonempty identifiers and positive integer revisions.')
    for field in ('experiment_id','policy_id','condition','scenario_id'):
        if not isinstance(config[field],str) or not config[field].strip():
            raise ValueError(field+' must be a nonempty string.')
    if 'run_label' in config and (not isinstance(config['run_label'],str) or not config['run_label'].strip()):
        raise ValueError('run_label must be a nonempty string.')
    shared=config.get('shared_run_ids',[])
    if (not isinstance(shared,list) or any(not isinstance(r,str) or not r.strip() for r in shared)
            or len(shared)!=len(set(shared))):
        raise ValueError('shared_run_ids must be a list of distinct nonempty explicit run IDs.')
    for field in ('execution_delay_ms','fixture_tool_elapsed_ms','feature_availability_delay_ms'):
        if type(config[field]) is not int or config[field]<0:
            raise ValueError(field+' must be nonnegative integer milliseconds.')
    if type(config['indicator_lookback_minutes']) is not int or config['indicator_lookback_minutes']<1:
        raise ValueError('Indicator lookback must be a positive integer number of minutes.')
    if type(config['daily_reflection']) is not bool or type(config['schedule']['skip_flat']) is not bool:
        raise ValueError('daily_reflection and schedule.skip_flat must be booleans.')
    for name in ('entry','step','recovery'):
        try:
            value=config['schedule'][name]
            if isinstance(value,bool) or not Decimal(value).is_finite(): raise ValueError()
        except (ArithmeticError,TypeError,ValueError) as error:
            raise ValueError('Schedule thresholds must be finite numbers.') from error
    horizons=config['measurement_horizons_ms']
    if (not isinstance(horizons,list) or any(type(t) is not int or t<=0 for t in horizons)
            or len(horizons)!=len(set(horizons))):
        raise ValueError('Measurement horizons must be distinct positive integer durations; an empty list disables measurements.')
    if config['scenario_id'].count('_')!=1: raise ValueError('Scenario must identify an existing regime_capital pair.')
    regime, capital = config['scenario_id'].split('_')
    if regime not in source_config['regimes'] or capital not in source_config['capitals']:
        raise ValueError('Use an existing prepared capital/margin scenario.')
    rates = source_config['regimes'][regime]
    selected_ids=[s['id'] for s in selection['windows']]
    if len(selected_ids)!=len(set(selected_ids)):raise ValueError('Frozen selection contains duplicate window IDs.')
    by_window={w['id']:w for w in source_config['windows']}
    if any(identity not in by_window for identity in selected_ids):
        raise ValueError('Selected window is absent from the authenticated prepared source.')
    windows = [by_window[identity] for identity in selected_ids]
    for selected,window in zip(selection['windows'],windows):
        if any(selected[k]!=window[k] for k in ('start_ms','end_ms','account')):
            raise ValueError('Frozen selection no longer matches prepared windows.')
        # Check the entire requested interval now, before paying for a model
        # call that may eventually request an unsupported execution. Unknown
        # partitions cannot be treated as verified quiet trading.
        for asset in ('BTC','ETH'):
            cursor=window['start_ms']
            regions=sorted((p['start_ms'],p['end_ms']) for p in coverage['partitions']
                           if p['asset']==asset and p.get('verified') is True)
            for begin,end in regions:
                if end<=cursor:continue
                if begin>cursor:break
                cursor=max(cursor,end)
                if cursor>=window['end_ms']:break
            if cursor<window['end_ms']:
                raise ValueError(f'Missing finer {asset} partition inside selected window {window["id"]}, at {cursor}.')
        # The scheduler validates numerical thresholds and UTC timing. This is
        # configuration validation only, with no invented action restrictions.
        ReviewSchedule(window['start_ms'],capital,**config['schedule'])
    segments = json.loads((expanded/'segments.json').read_text())
    market = Market.load(root,windows)
    features = None
    shared_features = None
    if config.get('shared_market_features') and (config.get('feature_bundle') or config.get('feature_manifest')):
        raise ValueError('Choose shared_market_features or the legacy external bundle; do not mix feature sources.')
    if bool(config.get('feature_bundle')) != bool(config.get('feature_manifest')):
        raise ValueError('Configure the completed feature bundle and its ordered feature manifest together.')
    if config.get('feature_bundle'):
        features = MarketFeatures(config['feature_bundle'],feature_manifest_path=config['feature_manifest'],
            availability_delay_ms=config['feature_availability_delay_ms'])
        selection_pins.extend(features.provenance['files'])
        config['feature_input_identity']=features.provenance
    if config.get('shared_market_features'):
        from .shared_market_features import SharedMarketFeatures
        shared_features = SharedMarketFeatures(config['shared_market_features'],
            availability_delay_ms=config['feature_availability_delay_ms'])
        stack.callback(shared_features.close)
        selection_pins.extend(shared_features.provenance['files'])
        config['feature_input_identity'] = shared_features.provenance
    history = SharedMarketHistory(market,canonical_root=root,feature_reader=features,
                                 shared_feature_reader=shared_features,
                                 availability_delay_ms=config['feature_availability_delay_ms'])
    stack.callback(history.close)
    tape = ParquetTradeTape(args.coverage,data_root=root)
    stack.callback(tape.close)
    con = duckdb.connect()
    stack.callback(con.close)
    factories = []
    condition = config['condition'] if args.driver=='model' else 'deterministic_fixture'
    config.setdefault('run_label',condition)
    for window in windows:
        segment = next(s for s in segments if s['window_id']==window['id'])
        if segment['censor_reasons'] or segment['effective_end_ms'] != window['end_ms']:
            raise ValueError('Selected complete development window is censored.')
        instructions = rows(con,'SELECT * FROM read_parquet(?) WHERE window_id=? ORDER BY source_sequence',
                            [str(expanded/'source_instructions.parquet'),window['id']])
        events = ordinary_events(window,segment,instructions,market)
        run_id = '/'.join((config['experiment_id'],config['policy_id'],config['run_label'],config['scenario_id'],window['id']))
        def factory(w=window, e=events, identifier=run_id):
            return ExecutionTool(Engine(capital,rates['initial'],rates['maintenance'],source_config['commission']),
                account=w['account'],run_id=identifier,tape=tape,start_ms=w['start_ms'],end_ms=w['end_ms'],events=e,
                execution_label='monitor_reduction' if args.driver=='model' else 'fixture_monitor_reduction')
        factories.append(factory)
    market_pins = [dict(item,path=str(root/item['path']) if not Path(item['path']).is_absolute() else item['path'])
                   for item in market.inputs]
    codes = [pin(p) for p in sorted(Path(__file__).parent.glob('*.py')) if p.name in (
        'monitor_run.py','monitor_runtime.py','monitor_verification.py','runtime_state.py','model_runtime.py',
        'codex_auth.py','codex_transport.py',
        'engine.py','execution_tool.py','observations.py','reflection.py','evidence.py','market_features.py',
        'shared_market_features.py','market_feature_build.py','market_feature_specs.py',
        'market_feature_math.py','market_feature_calculations.py','market_funding_features.py',
        'development_market.py','data.py','monitor_triggers.py','accounting_context.py')]
    config['input_identity'] = dict(files=selection_pins+market_pins,code=codes,history=history.provenance)
    return config,condition,factories,history,windows


def run(args):
    args.out = args.out.resolve()
    args.out.mkdir(parents=True,exist_ok=True)
    began = time.perf_counter()
    with ExitStack() as stack:
        lock = stack.enter_context((args.out/'run.lock').open('a'))
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        config,condition,factories,history,windows = prepare(args,stack)
        if args.seed_evidence:
            config['evidence_seed'] = seed_evidence(args.seed_evidence,args.out)
        manifest_path = args.out/'run-manifest.json'
        manifest = dict(driver=args.driver,config=config,windows=windows,
            real_model_run=args.driver=='model',condition=condition,
            selection_basis='Frozen source/account mechanics, not policy returns; exploratory dates, not an untouched test.',
            measurement_basis='One-hour endpoint measurement is an explicit development diagnostic, not the scientific outcome horizon.',
            feature_status=('shared canonical market features configured' if config.get('shared_market_features') else
                'completed external bundle configured' if config.get('feature_bundle') else
                'small documented completed-minute summaries; external feature export not configured'),
            elapsed_basis='measured API and local tool wall time' if args.driver=='model' else 'declared fixture model/tool delays; not measured model latency')
        manifest['identity_hash'] = digest(manifest)
        if manifest_path.exists():
            if json.loads(manifest_path.read_text()) != manifest:
                raise ValueError('Existing run inputs/configuration/code differ. Preserve this output and choose a separate directory.')
        else:
            save_json(manifest_path,manifest)
        store = stack.enter_context(EvidenceStore(args.out/'evidence.sqlite'))
        writer = HistoryWriter(store,args.out/'histories')
        if args.driver=='model':
            if not args.model_config: raise ValueError('An explicitly authorised --model-config is required; no model calls made.')
            model_settings = json.loads(args.model_config.read_text())
            model = OpenAIModel(store,model_settings)
        else:
            from .monitor_verification import MechanicsFixture
            model = MechanicsFixture()
        ids = [factory().run_id for factory in factories]
        if args.seed_evidence:
            collisions = [identifier for identifier in ids if store.connection.execute(
                'SELECT 1 FROM runs WHERE run_id=?',(identifier,)).fetchone()
                and not store.load_checkpoint(identifier)]
            if collisions:
                raise ValueError('Evidence seed already contains these run identities. Set a distinct run_label for the new condition.')
        shared = list(config.get('shared_run_ids',[]))
        if any(identifier in ids for identifier in shared): raise ValueError('Current run sharing is automatic; only prior run IDs belong in shared_run_ids.')
        if config['notes_mode']=='frozen':
            for note_id, revision in config['note_freeze'].items():
                row = store.connection.execute('SELECT run_id FROM notes WHERE note_id=? AND revision=?',(note_id,revision)).fetchone()
                if row is None or row[0] not in shared:
                    raise ValueError('Frozen notes must exist in the explicit shared_run_ids evidence seed. A revision mapping alone does not import learned notes.')
        # Register every deliberately shared run before constructing snapshots.
        for factory in factories:
            tool = factory()
            store.register_run(tool.run_id,config['experiment_id'],config['policy_id'],config['scenario_id'],tool.account,condition)
        accounts = [AccountRuntime(tool_factory=factory,history=history,store=store,writer=writer,model=model,
            config=config,experiment_id=config['experiment_id'],policy_id=config['policy_id'],scenario_id=config['scenario_id'],
            condition=condition,shared_run_ids=[r for r in ids if r!=factory().run_id]+shared) for factory in factories]
        # Validate every intended scope before the first model request. Frozen
        # knowledge must already be available at the new run's start/current
        # clock; an empty lookup cannot masquerade as a frozen-note condition.
        for account in accounts:
            with account.eligible() as view:
                if config['notes_mode']=='frozen':
                    actual = view.freeze_notes()
                    if any(actual.get(key)!=value for key,value in config['note_freeze'].items()):
                        raise ValueError('A selected frozen note is unavailable at this run clock or outside its permitted evidence scope.')
        result = None
        try:
            result = run_accounts(accounts,stop_after_steps=args.stop_after_steps)
        finally:
            writer.flush(force=True)
            result = result or dict(runs=[a.summary() for a in accounts])
            result.update(status='complete' if all(a.status=='complete' for a in accounts) else 'incomplete',
                updated_at_utc=datetime.now(timezone.utc).isoformat(),elapsed_seconds_this_process=time.perf_counter()-began,
                peak_process_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                memory_basis='macOS process lifetime ru_maxrss bytes; shared tape/history, three ledgers',
                actual_model_run=bool(model.actual_model),model_usage=model.usage(),manifest_sha256=sha(manifest_path))
            result['tables'] = {name:store.connection.execute('SELECT COUNT(*) FROM '+name).fetchone()[0]
                for name in ('reviews','review_positions','requests','actions','outcomes','notes','tool_traces','history_parts','history_outbox')}
            freezes = {}
            for account in accounts:
                with account.eligible() as view: freezes[account.run_id] = view.freeze_notes()
            save_json(args.out/'eligible-note-revisions.json',freezes)
            save_json(args.out/'summary.json',result)
            print(json.dumps(serial(result)),flush=True)
        return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data-root',type=Path,default=Path('/Users/daniel/Datasets/gmx-arbitrum'))
    p.add_argument('--expanded',type=Path,default=BASE/'outputs/gmx-accounting-validation/expanded')
    p.add_argument('--selection',type=Path,default=BASE/'outputs/monitor-system/market/selection.json')
    p.add_argument('--coverage',type=Path,default=BASE/'outputs/monitor-system/market/coverage-manifest.json')
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--driver',choices=('fixture','model'),required=True)
    p.add_argument('--config',type=Path)
    p.add_argument('--model-config',type=Path)
    p.add_argument('--seed-evidence',type=Path,help='Explicit prior evidence.sqlite snapshot for permitted earlier experience/frozen notes.')
    p.add_argument('--stop-after-steps',type=int,help='Controlled durable interruption for restart verification.')
    return p


if __name__=='__main__':
    run(parser().parse_args())
