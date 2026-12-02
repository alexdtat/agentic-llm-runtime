"""Boundary regressions for the optional smolagents adapter."""
import importlib.util
import unittest
from unittest.mock import Mock

from track_a.run_loop import RunError


@unittest.skipUnless(importlib.util.find_spec('smolagents'), 'optional smolagents integration')
class SmolHarnessTests(unittest.TestCase):
    def setUp(self):
        from track_a.harnesses import resolve
        self.run_harness = resolve('smolagents-v2')
        self.call = {'id': 'first', 'tool': 'ReadFile', 'args': {'path': 'a'}}
        self.generate = Mock(return_value={'action': {'calls': [self.call]}, 'usage': None})
        self.execute = Mock(return_value={'exit_code': 0})
        self.active = Mock()

    def invoke(self, steps=2):
        return self.run_harness([], 'read', {'steps': steps, 'model': 'mock', 'context_bytes': 14000},
                                self.generate, self.execute, Mock(), self.active)

    def test_step_limit_without_fallback_model_call(self):
        with self.assertRaisesRegex(RunError, 'step_limit'):
            self.invoke(steps=1)
        self.generate.assert_called_once()
        self.execute.assert_called_once_with(self.call)

    def test_duplicate_id_prevents_second_dispatch(self):
        with self.assertRaisesRegex(RunError, 'duplicate_tool_call_id'):
            self.invoke()
        self.execute.assert_called_once_with(self.call)

    def test_cancel_after_generation_prevents_dispatch(self):
        self.active.side_effect = [None, RunError('run_finished')]
        with self.assertRaisesRegex(RunError, 'run_finished'):
            self.invoke()
        self.execute.assert_not_called()

    def test_unknown_write_stops_queued_sibling(self):
        second = dict(self.call, id='second')
        self.generate.return_value['action']['calls'].append(second)
        self.execute.side_effect = RunError('outcome_unknown')
        with self.assertRaisesRegex(RunError, 'outcome_unknown'):
            self.invoke()
        self.execute.assert_called_once_with(self.call)
        self.generate.assert_called_once()
