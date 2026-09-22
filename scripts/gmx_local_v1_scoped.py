"""Continue only the unfetched V1 position/observed-margin-fee log suffix."""
from copy import deepcopy
from gmx_local_store import canonical, digest, read_json, utcnow
import gmx_local_v1 as base

MODULE = 'gmx_local_v1_scoped'
# Both retained Vault sources were compared for all six position event names
# and CollectMarginFees. Only UpdatePosition has a second static layout.
# The union is a collection filter, not proof of historical deployment regimes.
UPDATE_POSITION_WITH_MARK_TOPIC = '0x20853733b590dce729d9f4628682ebd9a34d2354e72679e66f43a008fc03b773'
UPDATE_POSITION_WITH_MARK_SIGNATURE = 'UpdatePosition(bytes32,uint256,uint256,uint256,uint256,uint256,int256,uint256)'
SOURCE_LAYOUTS = {
    'Vault-verified.sol': '1941a8affb65bfce6bfeb80e8c761b90f0882a43cb97cdda9b4b39447446a924',
    'Vault-historical.sol': '2cbe52d0e321b92af0e63f5725dd92de2eb63bf0d5e5e62956ce4ba203cf527f',
    'vault-indexed-abi.response.json': '8cfaea56160bef89d9f3b55724ef54b93ba94030372a8f51bd93e4cfd1a64370',
    'full-signatures.json': 'a30d48f380f8584735e8be5d01ef83a0f8f36cbe7be17cd84a732fee15109b43',
}
ALTERNATE_LAYOUTS = {UPDATE_POSITION_WITH_MARK_TOPIC: ('UpdatePosition', (
    ('key', 'bytes32'), ('size', 'uint256'), ('collateral', 'uint256'),
    ('averagePrice', 'uint256'), ('entryFundingRate', 'uint256'),
    ('reserveAmount', 'uint256'), ('realisedPnl', 'int256'), ('markPrice', 'uint256')))}
EVENT_LAYOUTS = {topic: layout for topic, layout in base.EVENT_LAYOUTS.items()
                if layout[0] in base.POSITION_EVENTS or layout[0] == 'CollectMarginFees'}
EVENT_LAYOUTS.update(ALTERNATE_LAYOUTS)
TOPICS = sorted(EVENT_LAYOUTS)
PLAN = '_control/manifests/v1-position-suffixes.json'
normalise_row = base.normalise_row
adaptive_span = base.adaptive_span


def normalize_log(task, log):
    """Keep legacy rows identical; decode the source-backed eight-word variant."""
    result = base.normalize_log(task, log)
    layout = ALTERNATE_LAYOUTS.get(log['topics'][0].lower())
    if layout is None:
        return result
    name, fields = layout
    result['event_name'] = name
    data = log['data'][2:]
    if len(log['topics']) != 1 or len(data) != 64 * len(fields):
        result['abi_status'] = 'known-signature-unexpected-layout'
        return result
    decoded = {}
    try:
        for index, (field, kind) in enumerate(fields):
            word = data[index * 64:(index + 1) * 64]
            value = int(word, 16)
            if kind == 'bytes32':
                decoded[field] = '0x' + word.lower()
            elif kind == 'int256':
                decoded[field] = str(value - 2 ** 256 if value >= 2 ** 255 else value)
            else:
                decoded[field] = str(value)
    except ValueError as exc:
        result.update(abi_status='invalid-known-layout', decode_error=str(exc))
        return result
    result.update(decoded)
    result.update(abi_status='matched-retained-historical-signature', table_role='position_events')
    return result


def validate_logs(task, logs, lo, hi):
    base.validate_logs(task, logs, lo, hi)
    if task.get('topics') != [TOPICS]:
        raise ValueError('Changed V1 position-event topic selection')
    if any(log['topics'][0].lower() not in TOPICS for log in logs):
        raise ValueError('Narrow V1 response contains an unrequested event topic')


def suffix_task(parent, cp):
    if cp.get('task_id') not in (None, parent['id']):
        raise ValueError('Original V1 checkpoint task identity differs')
    if cp.get('task_fingerprint') not in (None, digest(canonical(parent).encode())):
        raise ValueError('Original V1 checkpoint task fingerprint differs')
    for field in ('from_block', 'to_block_exclusive'):
        if field in parent and (type(parent[field]) is not int or type(cp.get(field)) is not int
                                or cp[field] != parent[field]):
            raise ValueError('Original V1 checkpoint differs from explicit task bounds')
    if cp.get('status') == 'complete':
        return None
    if cp.get('status') in ('validation_failed','source_limited'):
        raise ValueError('Resolve invalid original V1 evidence before continuing a suffix')
    if not all(field in cp for field in ('from_block', 'next_block', 'to_block_exclusive')):
        raise ValueError('V1 suffix requires retained exact native cursor/bounds')
    beginning, start, end = cp['from_block'], cp['next_block'], cp['to_block_exclusive']
    if any(type(value) is not int for value in (beginning, start, end)) or not 0 <= beginning <= start <= end:
        raise ValueError('Invalid native suffix bounds')
    cursor = beginning
    for page in cp.get('pages',[]):
        if (type(page.get('from_block')) is not int or type(page.get('to_block_exclusive')) is not int
                or page['from_block'] != cursor or not cursor < page['to_block_exclusive'] <= start):
            raise ValueError('Original accepted V1 prefix is not contiguous')
        cursor = page['to_block_exclusive']
    if cursor != start:
        raise ValueError('Original V1 page prefix does not reach the saved cursor')
    if start == end:
        return None
    span = cp.get('span', parent.get('initial_block_span', 1000))
    if type(span) is not int or not 1 <= span <= parent.get('maximum_block_span', 1000000):
        raise ValueError('Invalid retained V1 request span')
    task = deepcopy(parent)
    task.update(source_module=MODULE, from_block=start, to_block_exclusive=end, topics=[TOPICS],
        scope='revised_v1_position_and_observed_margin_fee_suffix',
        original_task_id=parent['id'], original_task_fingerprint=digest(canonical(parent).encode()),
        initial_block_span=span,
        account_scope='all-index-tokens-position-events-local-btc-eth-selection',
        quality_limitations=['known_historical_position_signatures_only','native_timestamps_require_headers',
            'original_all_event_prefix_retained','complete_original_account_portfolio_not_claimed'])
    task['id']='v1:vaultPositions:'+digest(canonical(task).encode())[:32]
    return task


def transition(store, tasks):
    """Original checkpoints stay frozen; the mapping records prefix plus suffix."""
    saved=read_json(store.root/PLAN, {'version':1,'parents':{}})
    existing={task['id']:task for task in tasks}
    output=[]
    for parent in tasks:
        if parent.get('source_module') == MODULE:
            continue
        if parent.get('protocol')!='v1' or parent.get('entity')!='vaultLogs':
            output.append(parent);continue
        cp=read_json(store.root/store.checkpoint_path(parent),{})
        child=suffix_task(parent,cp)
        if child is None:
            output.append(parent);continue
        record={'original_task_id':parent['id'],'original_task_fingerprint':digest(canonical(parent).encode()),
            'original_checkpoint':store.checkpoint_path(parent),'original_checkpoint_sha256':digest(canonical(cp).encode()),
            'original_source_status':cp.get('status'),'retained_prefix_from_block':cp['from_block'],
            'retained_prefix_to_block_exclusive':cp['next_block'],'retained_prefix_pages':len(cp.get('pages',[])),
            'retained_prefix_rows':cp.get('rows',0),'remaining_task_id':child['id'],
            'remaining_from_block':child['from_block'],'remaining_to_block_exclusive':child['to_block_exclusive'],
            'scope_disposition':'original_all_event_suffix_deferred_by_revised_scope',
            'required_coverage':'retained_all_event_prefix_plus_known_position_and_margin_fee_suffix',
            'original_checkpoint_unchanged':True,'full_original_all_event_query_complete':False}
        if parent['id'] in saved['parents'] and saved['parents'][parent['id']] != record:
            raise ValueError('Frozen V1 prefix/suffix plan changed')
        if child['id'] not in existing:
            store.append('manifests/related-tasks.jsonl',child)
        elif canonical(existing[child['id']])!=canonical(child):
            raise ValueError('Existing V1 suffix task changed')
        saved['parents'][parent['id']]=record
        output.append(child)
    saved.update(updated_at_utc=utcnow(),event_names=sorted(base.POSITION_EVENTS|{'CollectMarginFees'}),topics=TOPICS,
        original_checkpoints_modified=False)
    store.save(PLAN,saved)
    store.save('_control/manifests/gmx-dispatch-tasks.json',output)
    return output
