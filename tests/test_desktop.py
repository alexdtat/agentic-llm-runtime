"""User-visible mounted client transitions, without a display or model."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from track_a.application import Application
from track_a.desktop import Conversation
from track_a.mounted_executor import MountedExecutor


class DesktopTests(TestCase):
    def setUp(self):
        self.client = Mock()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.export = Path(folder.name)
        executor = MountedExecutor(str(self.export), 'export', 'test', 'image', None)
        executor.check_mount = Mock()
        private = Mock()
        private.request.side_effect = lambda method, path, body, timeout: executor.route(method, path, body)
        app = Application(private, Mock(), {'owner': 'token'}, mount_owner='owner')
        self.client.request.side_effect = lambda method, path, body: app.route('owner', method, path, body, {})
        self.chat = Conversation(self.client, 'export', self.export)
        self.client.v2.return_value = dict(id='session', status='open', active_run=None)
        self.chat.connect()

    def test_wrong_directory_blocks_new_and_existing_sessions(self):
        with TemporaryDirectory() as other:
            for sid in (None, 'existing'):
                chat = Conversation(self.client, 'export', Path(other), sid)
                self.client.v2.reset_mock()
                with self.assertRaisesRegex(RuntimeError, 'папку'):
                    chat.connect()
                with self.assertRaises(ValueError):
                    chat.send('hello')
                with self.assertRaises(ValueError):
                    chat.close()
                self.client.v2.assert_not_called()
                self.assertEqual(list(Path(other).iterdir()), [])

    def test_marker_cleanup_on_success_and_transport_error(self):
        self.assertEqual(list(self.export.iterdir()), [])
        self.client.request.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.chat.connect()
        self.assertEqual(list(self.export.iterdir()), [])
        with self.assertRaises(ValueError):
            self.chat.send('hello')

    def test_retry_reuses_the_original_request_after_lost_reply(self):
        self.client.v2.side_effect = [TimeoutError(), {'id': 'session', 'status': 'open', 'active_run': 'run'},
                                      {'id': 'run', 'result': None}]
        with self.assertRaises(TimeoutError):
            self.chat.send('hello')
        first = self.client.v2.call_args.args
        self.chat.connect()
        self.chat.send('hello')
        self.assertEqual(self.client.v2.call_args.args, first)
        self.assertEqual(self.chat.rid, 'run')

    def test_cancel_and_display_terminal_result(self):
        self.client.v2.return_value = {'id': 'run'}
        self.chat.send('hello')
        self.chat.cancel()
        self.client.v2.assert_called_with('POST', '/session/runs/run/cancel', {})
        self.client.events.return_value = (200, [{'sequence': 4, 'run_id': 'run',
            'type': 'run.result', 'payload': {'status': 'cancelled'}}])
        self.assertEqual(self.chat.poll(), 'cancelled')
        self.assertIsNone(self.chat.rid)
        self.assertEqual(self.chat.cursor, 4)

    def test_expired_cursor_recovers_final_answer(self):
        self.chat.rid = 'run'
        self.client.events.return_value = (410, {'error': 'cursor_expired',
            'snapshot': {'cursor': 80, 'active_run': None}})
        self.client.v2.return_value = {'result': {'answer': 'done'}}
        self.assertIn('done', self.chat.poll())
        self.assertEqual(self.chat.cursor, 80)
        self.assertIsNone(self.chat.rid)
