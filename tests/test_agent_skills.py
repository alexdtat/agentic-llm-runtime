import importlib.util
import unittest
from unittest.mock import Mock

from track_a import agent_skills, harnesses
from track_a.run_loop import RunError, SYSTEM, initial_messages


class AgentSkillsTests(unittest.TestCase):
    def test_baseline_and_catalog(self):
        self.assertEqual(initial_messages([], 'task', {})[0]['content'], SYSTEM)
        for names in (['../verify-code'], ['unknown'], ['verify-code'] * 2):
            with self.subTest(names=names), self.assertRaises(ValueError):
                agent_skills.load_skills(names)

    def test_both_harnesses_include_instructions_and_use_executor(self):
        skills = agent_skills.load_skills(['verify-code'])
        config = dict(model='fixture', steps=2, context_bytes=14000, skill_instructions=skills)
        call = dict(id='read', tool='ReadFile', args={'path': 'example.txt'})
        for name in [harnesses.BASELINE, harnesses.SMOL]:
            if name == harnesses.SMOL and not importlib.util.find_spec('smolagents'):
                continue
            with self.subTest(harness=name):
                run = harnesses.resolve(name)
                generate = Mock(side_effect=[dict(action={'calls': [call]}, usage=None),
                                             dict(action={'answer': 'done'}, usage=None)])
                execute = Mock(return_value={'exit_code': 0})
                answer, _ = run([], 'test', config, generate, execute, Mock(), Mock())
                self.assertEqual(answer, 'done')
                execute.assert_called_once_with(call)
                for args in generate.call_args_list:
                    self.assertIn(skills[0].text, args.args[0][0]['content'])
                baseline = initial_messages([], 'test', {})
                import json
                limit = len(json.dumps(baseline).encode())
                with self.assertRaisesRegex(RunError, 'context_limit'):
                    run([], 'test', dict(config, context_bytes=limit), generate, execute, Mock(), Mock())
                self.assertEqual(generate.call_count, 2)
