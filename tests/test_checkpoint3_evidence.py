"""Cross-check published matrix inputs against the paired protocol and verdicts."""
import json
from pathlib import Path
import unittest


EVIDENCE = Path(__file__).resolve().parents[1] / 'docs' / 'checkpoint3-evidence'


def load(name):
    return json.loads((EVIDENCE / name).read_text())


class PublishedMatrixTests(unittest.TestCase):
    def test_paired_results_cover_protocol(self):
        protocol = load('deepseek-protocol.json')
        verdicts = load('deepseek-verdicts.json')
        compact = load('deepseek-attempts.json')
        self.assertEqual(set(compact), {'sequential-v2', 'smolagents-v2'})
        expected = {(harness, task, repeat) for harness in compact
                    for task in protocol['tasks'] for repeat in range(1, protocol['repeats'] + 1)}
        official = {}
        for row in verdicts:
            key = row['harness'], row['task'], row['repeat']
            self.assertNotIn(key, official)
            self.assertIn(row['official'], ('pass', 'fail'))
            official[key] = int(row['official'] == 'pass')
        self.assertEqual(set(official), expected)
        observed = {}
        for harness, rows in compact.items():
            for task, repeat, score, tokens, seconds, unreported in rows:
                key = harness, task, repeat
                self.assertNotIn(key, observed)
                observed[key] = score
                self.assertGreaterEqual(tokens, 0)
                self.assertGreater(seconds, 0)
                self.assertGreaterEqual(unreported, 0)
        self.assertEqual(observed, official)
