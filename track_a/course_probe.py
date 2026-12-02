"""Check the course model API with synthetic data before reserving a mounted BAF run."""
import argparse
import base64
import json
import os
import secrets
import sys
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from track_a.model import Model, NoRedirect
from track_a.model_proxy import ModelProxy
from track_a.run_loop import run_agent

BASE = 'https://litellm-backend.deeppavlov.ai/v1'


class ProbeModel(Model):
    calls = 0
    json_object = False

    def request_completion(self, messages, timeout):
        self.calls += 1
        body = super().request_completion(messages, timeout, json_object=self.json_object)
        choice = body['choices'][0]
        message = choice['message']
        content = message.get('content')
        finish = choice.get('finish_reason')
        usage = body.get('usage') or {}
        details = usage.get('completion_tokens_details') if isinstance(usage, dict) else None
        count = details.get('reasoning_tokens') if isinstance(details, dict) else None
        print(json.dumps({
            'call': self.calls,
            'finish_reason': finish if finish in ('stop', 'length', 'tool_calls', 'content_filter') else 'other',
            'content_field_present': 'content' in message,
            'completion_tokens': usage.get('completion_tokens') if isinstance(usage, dict)
                                 and type(usage.get('completion_tokens')) is int else None,
            'other_output_present': [field for field in ('reasoning_content', 'reasoning', 'refusal',
                                     'function_call', 'audio') if message.get(field)],
            'content_type': type(content).__name__,
            'content_chars': len(content) if isinstance(content, str) else None,
            'reasoning_tokens': count if type(count) is int else None,
            'native_tool_calls': bool(message.get('tool_calls')),
        }), file=sys.stderr)
        if not isinstance(content, str) or not content.strip():
            raise ProbeError('No text action in message.content')
        return body


class ProbeError(ValueError):
    """Diagnostic with a fixed message safe to display."""


def catalog(opener, key):
    request = Request(BASE + '/models', headers={'Authorization': 'Bearer ' + key})
    with opener.open(request, timeout=15) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError('Oversized model catalog')
    ids = [item['id'] for item in json.loads(raw)['data']]
    if not all(isinstance(mid, str) and mid.isprintable() and key not in mid for mid in ids):
        raise ValueError('Unexpected model ID in catalog')
    return sorted(ids)


def check_loop(generate):
    marker = secrets.token_hex(4)
    reads = []

    def read(call):
        if call['tool'] != 'ReadFile' or call['args'] != {'path': 'probe.txt'} or reads:
            raise ValueError('Expected a single ReadFile of probe.txt')
        reads.append(call['id'])
        return dict(exit_code=0, stdout='', stderr='', error_kind=None, truncated=False,
                    encoding='base64', data=base64.b64encode(marker.encode()).decode())

    answer, usage = run_agent([], 'Read probe.txt using ReadFile. Return just its decoded text as the answer.',
                              {'steps': 2, 'context_bytes': 65536}, generate, read,
                              lambda *a, **kw: None, lambda: None)
    if not reads or answer.strip() != marker:
        raise ValueError('Model did not return the observed file contents')
    return {'status': 'passed', 'model_calls': len(usage), 'tool': 'ReadFile'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', help='Run the two-step diagnostic on this exact catalog ID')
    parser.add_argument('--plain', action='store_true', help='Check one plain-text completion without the harness')
    parser.add_argument('--json-object', action='store_true', help='Request JSON object output for the tool loop')
    args = parser.parse_args()
    if args.json_object and (not args.model or args.plain):
        parser.error('--json-object requires --model and the tool loop')
    if args.plain and not args.model:
        parser.error('--plain requires --model')
    key = os.environ.get('COURSE_LITELLM_KEY')
    if not key:
        parser.error('Set COURSE_LITELLM_KEY to the LiteLLM API key')
    opener = build_opener(ProxyHandler({}), NoRedirect)
    stage = 'model catalog'
    try:
        ids = catalog(opener, key)
        if args.model is None:
            print(json.dumps(ids, ensure_ascii=False))
            return 0
        if args.model not in ids:
            raise ProbeError('Model is absent from the course catalog')
        stage = 'tool loop'
        with_model = ProbeModel(opener=opener)
        with_model.backend, with_model.base = 'openai-compatible', BASE
        with_model.name, with_model.key = args.model, key
        with_model.json_object = args.json_object
        if args.plain:
            stage = 'plain completion'
            with_model.request_timeout_cap = 60
            content, _ = with_model.generate([{'role': 'user', 'content': 'Reply with exactly OK.'}], 60)
            if content.strip() != 'OK':
                raise ProbeError('Text received but it differs from OK')
            print(json.dumps({'status': 'passed', 'probe': 'plain'}))
            return 0
        proxy = ModelProxy(with_model)
        proxy.provider_timeout = with_model.request_timeout_cap = 60
        result = check_loop(lambda messages: proxy.route('POST', '/generate', {'messages': messages})[1])
        print(json.dumps(result))
        return 0
    except ProbeError as exc:
        print(f'{stage}: {exc}', file=sys.stderr)
    except HTTPError as exc:
        print(f'Course API returned HTTP {exc.code}', file=sys.stderr)
        exc.close()
    except (URLError, OSError, ValueError, RuntimeError, TypeError, AttributeError, KeyError, IndexError) as exc:
        print(f'Course API diagnostic failed at {stage} ({type(exc).__name__})', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
