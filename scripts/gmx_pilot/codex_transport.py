"""One terminal Responses exchange through Codex subscription authentication.

No CLI invocation, injected agent prompt, tool loop, retry, paid API fallback or
credential logging. The Codex backend is a different transport from the public
API; compatibility is verified offline here and must also be checked live.
"""
from copy import deepcopy
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from .codex_auth import (CODEX_ORIGINATOR, CODEX_RESPONSES_URL, CodexAuthStore,
                         NoRedirects)


class CodexTransportError(RuntimeError):
    """Sanitised transport failure; never includes headers or response bodies."""


def response_from_json(stream):
    """Accept a terminal Responses object, never an HTTP-success error envelope.

    Failed/incomplete terminal objects retain their known usage for the durable
    model ledger. That caller still rejects them as decisions. Neither a partial
    response nor a JSON error is promoted to a completed model response.
    """
    try:
        response = json.load(stream)
    except (ValueError, UnicodeError):
        raise CodexTransportError('Codex JSON response is not valid JSON.') from None
    return terminal_response(response)


def terminal_response(response):
    """Validate nonstandard transport framing before returning a response."""
    if (not isinstance(response, dict)
            or not isinstance(response.get('id'), str) or not response['id'].strip()
            or response.get('object', 'response') != 'response'
            or response.get('status') not in ('completed', 'failed', 'incomplete')):
        raise CodexTransportError('Codex response is not a terminal Responses object.')
    usage, output = response.get('usage'), response.get('output')
    if (not isinstance(usage, dict)
            or any(type(usage.get(key)) is not int or usage[key] < 0
                   for key in ('input_tokens', 'output_tokens'))):
        raise CodexTransportError('Codex terminal response has no valid usage record.')
    if (not isinstance(output, list)
            or any(not isinstance(item, dict) or not isinstance(item.get('type'), str)
                   or not item['type'] for item in output)):
        raise CodexTransportError('Codex terminal response has an invalid output list.')
    if response['status'] == 'completed' and not output:
        raise CodexTransportError('Codex completed response has no output.')
    return response


def response_metadata(response):
    """Safe response diagnostics: never copy arbitrary header text or a body."""
    status = getattr(response, 'status', getattr(response, 'code', None))
    status = status if type(status) is int and 100 <= status <= 599 else 'unknown'
    headers = getattr(response, 'headers', None)
    content_type = headers.get_content_type() if hasattr(headers, 'get_content_type') else None
    # A whitelist avoids accidentally echoing arbitrary text in malformed MIME
    # headers. Parameters, URLs, request identifiers and auth headers are omitted.
    labels = {'text/event-stream', 'application/json', 'text/html', 'text/plain',
              'application/octet-stream'}
    label = content_type if content_type in labels else 'unrecognised'
    return content_type, f'HTTP {status}, content-type {label}'


def prepare_codex_payload(payload):
    result = deepcopy(payload)
    if 'max_output_tokens' in result:
        raise ValueError('The Codex subscription transport has no verified server output-token cap; omit max_output_tokens.')
    result.update(stream=True, store=False, tool_choice='auto')
    for item in result.get('input', []):
        if item.get('role') and isinstance(item.get('content'), str):
            content_type = 'output_text' if item['role'] == 'assistant' else 'input_text'
            item['content'] = [{'type': content_type, 'text': item['content']}]
    return result


def response_from_sse(stream):
    """Use terminal full response, retaining messages, tools and opaque reasoning.

    Deltas are not decisions. EOF, [DONE] or an error without a terminal response
    leaves usage uncertain; the durable caller blocks resubmission of that call.
    """
    data = []
    completed_items = {}

    def consume():
        if not data:
            return None
        value = '\n'.join(data)
        data.clear()
        if value == '[DONE]':
            raise CodexTransportError('Codex stream ended without a terminal response object.')
        try:
            event = json.loads(value)
        except ValueError:
            raise CodexTransportError('Codex stream contains an invalid JSON event.') from None
        if not isinstance(event, dict):
            raise CodexTransportError('Codex stream event is not an object.')
        if event.get('type') == 'response.output_item.done':
            index, item = event.get('output_index'), event.get('item')
            if type(index) is not int or index < 0 or not isinstance(item, dict):
                raise CodexTransportError('Codex completed output item is invalid.')
            if index in completed_items and completed_items[index] != item:
                raise CodexTransportError('Codex stream conflicts with an earlier completed output item.')
            completed_items[index] = item
        if event.get('type') in ('response.completed', 'response.failed', 'response.incomplete'):
            response = event.get('response')
            if not isinstance(response, dict):
                raise CodexTransportError('Codex terminal event has no response object.')
            response = deepcopy(response)
            # Codex's terminal event may carry only identity and usage. Its
            # authoritative output_item.done events contain the final items.
            if completed_items:
                if sorted(completed_items) != list(range(len(completed_items))):
                    raise CodexTransportError('Codex stream is missing a completed output item.')
                items = [completed_items[index] for index in sorted(completed_items)]
                if response.get('output') and response['output'] != items:
                    raise CodexTransportError('Codex terminal response disagrees with completed output items.')
                response['output'] = items
            status = event['type'].removeprefix('response.')
            if response.get('status') is not None and response['status'] != status:
                raise CodexTransportError('Codex terminal event conflicts with its response status.')
            response['status'] = status
            return response
        if event.get('type') == 'error':
            raise CodexTransportError('Codex stream reported an error without a complete usage record.')
        return None

    try:
        for raw in stream:
            line = raw.decode('utf-8').rstrip('\r\n') if isinstance(raw, bytes) else raw.rstrip('\r\n')
            if not line:
                response = consume()
                if response is not None:
                    return response
            elif line.startswith('data:'):
                value = line[5:]
                data.append(value[1:] if value.startswith(' ') else value)
        response = consume()
        if response is not None:
            return response
    except UnicodeError:
        raise CodexTransportError('Codex stream is not valid UTF-8.') from None
    raise CodexTransportError('Codex stream closed before a terminal response; no automatic retry.')


class CodexSubscriptionTransport:
    def __init__(self, *, codex_home=None, request_timeout_seconds=120, auth_store=None, opener=None):
        self.auth_store = auth_store or CodexAuthStore(codex_home)
        self.timeout = request_timeout_seconds
        self.opener = opener or build_opener(NoRedirects())

    def __call__(self, payload):
        credentials = self.auth_store.credentials()
        headers = {'Authorization': 'Bearer '+credentials.access_token,
                   'ChatGPT-Account-ID': credentials.account_id,
                   'originator': CODEX_ORIGINATOR,
                   'Content-Type': 'application/json', 'Accept': 'text/event-stream'}
        if credentials.fedramp:
            headers['X-OpenAI-Fedramp'] = 'true'
        request = Request(CODEX_RESPONSES_URL, method='POST', headers=headers,
                          data=json.dumps(prepare_codex_payload(payload), allow_nan=False).encode())
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                content_type, metadata = response_metadata(response)
                try:
                    if content_type == 'text/event-stream':
                        return response_from_sse(response)
                    if content_type == 'text/plain':
                        # Observed Codex responses use SSE framing with this
                        # MIME label. Require a full, valid terminal response;
                        # never reinterpret plain prose, HTML or JSON as SSE.
                        return terminal_response(response_from_sse(response))
                    if content_type == 'application/json':
                        return response_from_json(response)
                    raise CodexTransportError('Codex backend returned neither SSE nor terminal JSON.')
                except CodexTransportError as error:
                    raise CodexTransportError(f'{error} ({metadata})') from None
        except HTTPError as error:
            _, metadata = response_metadata(error)
            error.close()
            raise CodexTransportError(f'Codex Responses {metadata}; no automatic generation retry or API fallback.') from None
        except (URLError, OSError):
            raise CodexTransportError('Codex Responses connection failed or timed out; usage may be uncertain and the request will not be retried.') from None
