"""Explicit server-side harness selection. Model output cannot select a harness."""
from track_a.run_loop import run_agent

BASELINE = 'sequential-v2'
SMOL = 'smolagents-v2'


def resolve(name):
    if name == BASELINE:
        return run_agent
    if name == SMOL:
        from importlib.metadata import version
        if version('smolagents') != '1.22.0':
            raise RuntimeError('Expected smolagents==1.22.0')
        from track_a.smol_harness import run_smolagents
        return run_smolagents
    raise ValueError(f'Unknown harness: {name}')
