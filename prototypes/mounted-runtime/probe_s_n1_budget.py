"""Mounted S-N1 budget and thinking diagnostics."""
import argparse
import os
import signal
import sys
import tempfile
from pathlib import Path

from live_baf_batch import (DEFAULT_BASE, BudgetModel, Case, ObservedProxy, batch_lock,
                            build_plan, discover_model, preflight, require, run, runtime_identity)
from live_failure import REPOSITORY
from track_a.baf_attempt import persist


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout-v2', action='store_true',
                        help='Use a 30-second provider timeout and 35 seconds for its proxy response')
    parser.add_argument('--thinking-off', action='store_true',
                        help='Run only the 2048-token case with thinking disabled and v2 timeouts')
    args = parser.parse_args()
    budgets = [2048] if args.thinking_off else [512, 2048]
    provider_timeout, proxy_timeout = (30, 35) if args.timeout_v2 or args.thinking_off else (10, 10)
    os.umask(0o077)
    os.chdir(REPOSITORY)
    with batch_lock():
        preflight()
        os.environ['DOCKER_HOST'] = 'unix:///var/run/docker.sock'
        run([sys.executable, '-I', '-B', '-c', 'import yaml; assert yaml.__version__ == "6.0.3"'])
        model, key, opener = discover_model(DEFAULT_BASE, 'qwen3.8-27b')
        access = (DEFAULT_BASE, model, key, opener)
        plan = build_plan()
        attempt = next(a for a in plan['attempts'] if a['task_id'] == 'S-N1' and a['repeat'] == 1)
        root = Path(tempfile.mkdtemp(prefix='s-n1-budget-', dir=REPOSITORY / 'results'))
        revision, fingerprint = runtime_identity()
        identity = dict(model=model, model_endpoint=DEFAULT_BASE, suite_sha256=plan['suite_sha256'],
                        git_revision=revision, runtime_sha256=fingerprint, harness='sequential-v2',
                        profile='mounted_v2_live', temperature=0, thinking='off' if args.thinking_off else 'server default',
                        provider_timeout_s=provider_timeout, proxy_timeout_s=proxy_timeout, protocol='text JSON', task_id='S-N1', repeat=1)
        persist(root / 'plan.json', plan)
        persist(root / 'experiment.json', dict(identity=identity, budgets=budgets))
        print('Evidence:', root, flush=True)
        comparisons = []
        for budget in budgets:
            require(runtime_identity() == (revision, fingerprint), 'Source changed during comparison')
            folder = root / str(budget)
            folder.mkdir()
            with (folder / 'commands.jsonl').open('x') as log:
                case = Case(folder, log, dict(identity, max_tokens=budget), root / 'plan.json', attempt, access)
                diagnostic = BudgetModel(access, budget, folder, False if args.thinking_off else None)
                diagnostic.request_timeout_cap = provider_timeout
                case.proxy = ObservedProxy(diagnostic)
                case.proxy.provider_timeout = provider_timeout
                outcome = case.execute_case()
            comparisons.append(dict(max_tokens=budget, outcome=outcome, reason=case.summary.get('reason'),
                                    responses=diagnostic.responses, evidence=str(folder)))
            persist(root / 'comparison.json', comparisons)
            print(f'{budget} tokens: {outcome}', flush=True)
            if outcome == 'infra_error':
                return 2
        return 0


if __name__ == '__main__':
    def stop(*_):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    sys.exit(main())
