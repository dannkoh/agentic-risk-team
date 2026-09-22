"""Pure, bounded reuse of hash-checked native RPC evidence in the fixed handoff.

No scanning, networking, cache writes or synthetic network completion. The caller
imports selected native result rows with their original request/response refs and
may satisfy method/hash tickets from this separate reference evidence catalogue.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import gmx_local_transactions as transactions

# Request metadata hashes pinned to the verified original handoff. Each pins the
# response hash and actual JSON-RPC payload, not just a convenient filename.
SOURCES = (
    ('.local/gmx-recovery/rules-charges/evidence/036-corroborate-setting-transactions-0.request.json',
     '397dabe61da3358ebf45f2957799fd9e75d2fc10eeda42fdf43473ee36524163'),
    ('.local/gmx-recovery/rules-charges/evidence/037-corroborate-setting-transactions-5.request.json',
     '4b7ce38815843c47169db14436ec8d9cb637e7f08c0c3325ffe6c0a8dbe75ffc'),
    ('.local/gmx-audit/v1/evidence/request-ledger.json',
     '7fc33c0b3741a05c38ed2132b968553d30c4a43bc11b61f9c1098e53a1423d31'),
)


def _sha(body):
    return hashlib.sha256(body).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def _rpc_ids(items):
    if not isinstance(items, list) or not items:
        raise ValueError('Retained RPC source must be a nonempty batch')
    ids = []
    for item in items:
        if not isinstance(item, dict) or item.get('jsonrpc') != '2.0':
            raise ValueError('Malformed retained JSON-RPC envelope')
        ident = item.get('id')
        if isinstance(ident, bool) or not isinstance(ident, int) or ident in ids:
            raise ValueError('Invalid or duplicate retained RPC id')
        ids.append(ident)
    return ids


def matches(config, tickets):
    """List requested, validated native results with original immutable provenance.

    Missing known files yield no matches; a present file failing its pinned hash
    raises. Unmatched tickets remain work, never absence proof. Different native
    result versions for one method/hash raise instead of choosing one silently.
    """
    wanted = {}
    for item in tickets:
        item = transactions.ticket(item)
        wanted.setdefault((item['evidence_kind'], item['transaction_hash']), {})[item['id']] = item
    if not wanted:
        return []
    root = Path(config['reference_root']).resolve()
    output = {}
    for relative, expected_request_sha in SOURCES:
        path = root / relative
        if not path.exists():
            continue
        raw_request = path.read_bytes()
        if _sha(raw_request) != expected_request_sha:
            raise ValueError('Retained transaction request checksum mismatch: ' + relative)
        source = json.loads(raw_request)
        entries = source if isinstance(source, list) else [source]
        for entry_index, entry in enumerate(entries):
            calls = entry.get('payload') if isinstance(entry, dict) else None
            if not isinstance(calls, list):
                continue
            selected = []
            for call_index, call in enumerate(calls):
                if not isinstance(call, dict) or call.get('method') not in transactions.METHODS.values():
                    continue
                params = call.get('params')
                if not isinstance(params, list) or len(params) != 1:
                    raise ValueError('Invalid retained transaction RPC parameters')
                kind = next(key for key, value in transactions.METHODS.items() if value == call['method'])
                pair = (kind, transactions._hash(params[0]))
                if pair in wanted:
                    selected.append((call_index, call, pair))
            if not selected:
                continue
            requested_ids = _rpc_ids(calls)
            if entry.get('url') != transactions.RPC_URL:
                raise ValueError('Retained transaction RPC URL differs from evidenced source')
            status = entry.get('status', entry.get('http_status'))
            complete = entry.get('complete') is True or entry.get('outcome') == 'complete'
            if status != 200 or not complete or entry.get('truncated'):
                raise ValueError('Retained transaction response was not a complete successful HTTP response')
            if entry.get('binding'):
                binding = _sha(_canonical({'url': entry['url'], 'payload': calls}).encode())
                if binding != entry['binding']:
                    raise ValueError('Retained request payload binding mismatch')
            filename = entry.get('response_file')
            if not isinstance(filename, str) or Path(filename).name != filename:
                raise ValueError('Invalid retained response filename')
            response_path = path.parent / filename
            raw_response = response_path.read_bytes()
            expected_response_sha = entry.get('sha256') or entry.get('response_sha256')
            if not expected_response_sha or _sha(raw_response) != expected_response_sha:
                raise ValueError('Retained transaction response checksum mismatch')
            expected_size = entry.get('bytes', entry.get('bytes_read'))
            if expected_size is not None and expected_size != len(raw_response):
                raise ValueError('Retained response byte count mismatch')
            replies = json.loads(raw_response)
            if set(_rpc_ids(replies)) != set(requested_ids):
                raise ValueError('Retained response IDs differ from original RPC request')
            by_id = {reply['id']: (index, reply) for index, reply in enumerate(replies)}
            for call_index, call, pair in selected:
                result_index, reply = by_id[call['id']]
                evidence = list(wanted[pair].values())
                task = transactions.tasks(config, evidence)[0]
                # Validation uses a derived one-item batch; the returned provenance
                # retains original IDs, source bytes and native result unchanged.
                error = transactions.response_validation_error(task, transactions.payload(task), [{**reply, 'id': 1}])
                if error:
                    raise ValueError(error)
                native = reply['result']
                result_sha = _sha(_canonical(native).encode())
                record = {'evidence_kind': pair[0], 'transaction_hash': pair[1], 'result': native,
                    'source_request_ref': relative, 'source_request_sha256': expected_request_sha,
                    'source_request_entry_index': entry_index if isinstance(source, list) else None,
                    'source_request_call_index': call_index,
                    'source_response_ref': str(response_path.relative_to(root)),
                    'source_response_sha256': expected_response_sha, 'source_response_entry_index': result_index,
                    'source_rpc_id': call['id'], 'source_rpc_method': call['method'], 'source_rpc_url': entry['url'],
                    'source_result_sha256': result_sha, 'ticket_ids': sorted(wanted[pair]),
                    'origin': 'selected_retained_native_rpc_result', 'network_request_performed': False}
                if pair in output and output[pair]['source_result_sha256'] != result_sha:
                    raise ValueError('Conflicting retained result versions for requested transaction')
                output.setdefault(pair, record)
    return [output[pair] for pair in sorted(output)]
