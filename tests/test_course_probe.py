import contextlib
import base64
import io
import json
import unittest
from unittest.mock import Mock

from track_a.course_probe import BASE, ProbeError, ProbeModel, catalog, check_loop


class CourseProbeTests(unittest.TestCase):
    def test_catalog_uses_course_key_and_fixed_https_host(self):
        opener = Mock()
        opener.open.return_value = io.BytesIO(b'{"data":[{"id":"course-demo"}]}')
        self.assertEqual(catalog(opener, 'test-key'), ['course-demo'])
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, BASE + '/models')
        self.assertEqual(request.get_header('Authorization'), 'Bearer test-key')

    def test_loop_requires_observation(self):
        def reply(messages):
            if len(messages) == 2:
                action = {'calls': [{'id': 'one', 'tool': 'ReadFile', 'args': {'path': 'probe.txt'}}]}
            else:
                rows = json.loads(messages[-1]['content'].removeprefix('Tool observations: '))
                action = {'answer': base64.b64decode(rows[0]['result']['data']).decode()}
            return {'action': action, 'usage': None}
        self.assertEqual(check_loop(reply)['model_calls'], 2)
        with self.assertRaises(ValueError):
            check_loop(lambda _: {'action': {'answer': 'guess'}, 'usage': None})

    def test_completion_with_null_usage_or_null_content(self):
        for content in ('{"answer":"ok"}', None):
            opener = Mock()
            opener.open.return_value = io.BytesIO(json.dumps({
                'choices': [{'finish_reason': 'length', 'message': {'content': content}}],
                'usage': None}).encode())
            model = ProbeModel(opener=opener)
            model.base = BASE
            log = io.StringIO()
            with contextlib.redirect_stderr(log):
                if content is None:
                    with self.assertRaisesRegex(ProbeError, 'No text action'):
                        model.generate([], 1)
                else:
                    self.assertEqual(model.generate([], 1), (content, {}))
            self.assertEqual(json.loads(log.getvalue())['finish_reason'], 'length')

    def test_json_mode_changes_only_response_format(self):
        requests = []
        for enabled in (False, True):
            opener = Mock()
            opener.open.return_value = io.BytesIO(b'{"choices":[{"message":{"content":"{}"}}]}')
            model = ProbeModel(opener=opener)
            model.base = BASE
            model.json_object = enabled
            with contextlib.redirect_stderr(io.StringIO()):
                model.generate([{'role': 'user', 'content': 'Return JSON'}], 1)
            requests.append(json.loads(opener.open.call_args.args[0].data))
        self.assertNotIn('response_format', requests[0])
        self.assertEqual(requests[1], {**requests[0], 'response_format': {'type': 'json_object'}})
