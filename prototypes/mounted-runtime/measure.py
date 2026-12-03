"""Measure course A-3.6 and A-5.6 on a fresh synthetic mounted Linux Docker stack."""

import argparse
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import random
import secrets
import shlex
import signal
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns
from types import SimpleNamespace

DEFAULT_REPO = Path(__file__).resolve().parents[2]

FS_COMMAND = """\
from pathlib import Path
import json, os, time

root = Path('/work/measure')
result = {}
start = time.perf_counter_ns
t = start()
size = (root / 'stat.bin').stat().st_size
result['stat_ns'] = start() - t
assert size == 4096

t = start()
count = sum(len(names) for _, _, names in os.walk(root / 'tree'))
result['tree_walk_ns'] = start() - t
assert count == 64

paths = [root / 'tree' / str(i // 8) / str(i) for i in range(64)]
t = start()
size = sum(len(path.read_bytes()) for path in paths)
result['small_reads_64x4k_ns'] = start() - t
assert size == 64 * 4096

t = start()
size = len((root / 'large.bin').read_bytes())
result['large_read_8mib_ns'] = start() - t
assert size == 8 * 1024 * 1024

payload = bytes(range(256)) * 4096
path = root / 'write.bin'
t = start()
with path.open('xb') as f:
    assert f.write(payload) == len(payload)
    f.flush()
    os.fsync(f.fileno())
result['write_1mib_fsync_ns'] = start() - t
assert path.stat().st_size == len(payload)
path.unlink()
print(json.dumps(result))
"""

FS_METRICS = ('stat_ns', 'tree_walk_ns', 'small_reads_64x4k_ns',
              'large_read_8mib_ns', 'write_1mib_fsync_ns')
A5_METRICS = ('cold_start_ns', 'exec_noop_ns', 'idle_sandbox_cgroup_bytes')


def condition(valid, message):
    if not valid:
        raise RuntimeError(message)


def fixture(client):
    folder = client / 'measure'
    folder.mkdir()
    rng = random.Random(36)
    (folder / 'stat.bin').write_bytes(rng.randbytes(4096))
    (folder / 'large.bin').write_bytes(rng.randbytes(8 * 1024 * 1024))
    for i in range(64):
        file = folder / 'tree' / str(i // 8) / str(i)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(rng.randbytes(4096))


def idle_memory_bytes(docker, container):
    row = subprocess.run([*docker, 'container', 'inspect', '--format',
                          '{{.Id}} {{.State.Pid}}', container],
                         text=True, capture_output=True, timeout=2, check=True)
    container_id, pid = row.stdout.split()
    condition(len(container_id) == 64 and int(pid) > 0, 'Unexpected sandbox identity')
    cgroup = next((line.partition('0::')[2]
                   for line in Path(f'/proc/{int(pid)}/cgroup').read_text().splitlines()
                   if line.startswith('0::/')), '')
    candidate = Path(cgroup)
    condition(candidate.is_absolute() and '..' not in candidate.parts
              and candidate.name in (container_id, f'docker-{container_id}.scope'),
              'Cannot identify the isolated sandbox cgroup v2 directory')
    value = int((Path('/sys/fs/cgroup') / candidate.relative_to('/') / 'memory.current').read_text())
    condition(value > 0, 'Unexpected zero sandbox memory')
    return value


def summarize(samples, names):
    result = {}
    for name in names:
        values = sorted(row[name] for row in samples)
        result[name] = {'n': len(values), 'median': median(values),
                        'p95': values[math.ceil(.95 * len(values)) - 1]}
    return result


def benchmark(rehearsal, repeat_count, checks):
    from live_b6_mock import LOCAL, service
    from track_a import baf_attempt
    from track_a.application import Application
    from track_a.model_proxy import ModelProxy
    from track_a.mounted_executor import MountedExecutor

    class Executor(MountedExecutor):
        def start(self, session, rid):
            tick = perf_counter_ns()
            super().start(session, rid)
            checks[rid] = {'cold_start_ns': perf_counter_ns() - tick}
            checks[rid]['idle_sandbox_cgroup_bytes'] = idle_memory_bytes(LOCAL, self.name(session, rid))

        def execute(self, sid, body):
            tick = perf_counter_ns()
            status, result = super().execute(sid, body)
            if body['call']['id'] == 'noop':
                checks[body['run_id']]['exec_noop_ns'] = perf_counter_ns() - tick
            return status, result

    class Proxy(ModelProxy):
        def mock(self, messages):
            if messages[-1]['content'].startswith('Tool observations: '):
                return {'answer': 'Measurement complete.'}
            return {'calls': [
                {'id': 'noop', 'tool': 'RunCommand', 'args': {'command': ':'}},
                {'id': 'filesystem', 'tool': 'RunCommand',
                 'args': {'command': 'exec python3 -c ' + shlex.quote(FS_COMMAND)}},
            ]}

    fixture(rehearsal.root / 'client')
    grant, owner = secrets.token_hex(24), secrets.token_hex(24)
    executor = Executor(str(rehearsal.root / 'mount/work'), grant, rehearsal.scope,
                        'agentic-sandbox:cpu-v1', rehearsal.root / 'measure-executor')
    executor.recover()
    proxy = Proxy(SimpleNamespace(backend='mock'))

    def client(services, app, token):
        local = services.enter_context(service(app, token))
        return baf_attempt.MountedClient(local.base, token, grant)

    with ExitStack() as services:
        backend = client(services, executor, secrets.token_hex(24))
        model = client(services, proxy, secrets.token_hex(24))
        app = Application(backend, model, {'operator': owner}, rehearsal.root / 'measure-app',
                          mount_owner='operator')
        api = client(services, app, owner)
        code, health = api.request('GET', '/v0/health', timeout=5)
        condition(code == 200 and health.get('execution') == 'mounted'
                  and health.get('client_mount') is True, 'Mounted health check failed')
        for index in range(1, repeat_count + 1):
            sid = api.v2('POST', '', {'request_id': f'measure-{index}', 'grant': grant})['id']
            route = f'/{sid}'
            try:
                run = api.v2('POST', route + '/runs', {'request_id': f'run-{index}',
                                                      'message': 'Measure synthetic mounted workspace.'})
                rid = run['id']
                run = api.wait_run(sid, rid, timeout=65)
                condition(run['status'] == 'completed' and run['cleanup_state'] == 'confirmed',
                          f'Measurement {index}: run failed or stop unconfirmed')
                code, events = api.events(sid, 0)
                condition(code == 200 and events[-1]['type'] == 'run.result'
                          and events[-1]['payload'] == run['result'], 'Incomplete measurement trace')
                operations = [event['payload'] for event in events if event['type'] == 'tool.started']
                condition([row['call']['id'] for row in operations] == ['noop', 'filesystem'],
                          'Unexpected measurement tool sequence')
                results = {event['payload']['op_id']: event['payload']['result'] for event in events
                           if event['type'] == 'tool.result'}
                condition(len(results) == 2, 'Missing measurement tool result')
                for operation in operations:
                    tool = results[operation['op_id']]
                    condition(tool['exit_code'] == 0 and not tool['truncated'] and
                              tool['error_kind'] is None, 'Measurement tool failed')
                fs = json.loads(results[operations[-1]['op_id']]['stdout'])
                condition(set(fs) == set(FS_METRICS), 'Unexpected filesystem metrics')
                row = {'repeat': index, **checks.pop(rid), **fs}
                condition(all(type(row[name]) is int and row[name] > 0
                              for name in (*FS_METRICS, *A5_METRICS)), 'Invalid measurement')
            finally:
                closed = api.v2('POST', route + '/close', {})
                condition(closed['status'] == 'closed' and closed['active_run'] is None,
                          'Mounted session close unconfirmed')
            resources = rehearsal.scoped_resources(rehearsal.root)['agentic.scope=mounted-' + rehearsal.scope]
            condition(not any(resources.values()), 'Per-run sandbox resources remain')
            rehearsal.summary['samples'].append(row)
            rehearsal.save()
    return 'passed', 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=DEFAULT_REPO)
    parser.add_argument('--output-dir', type=Path, default=DEFAULT_REPO / 'results')
    parser.add_argument('--repeats', default=12, type=int)
    parser.add_argument('--saved', type=Path, help='Recompute median and p95 from published samples')
    args = parser.parse_args()
    if args.saved:
        recorded = json.loads(args.saved.read_text())
        metrics = {'A-3.6': summarize(recorded['samples'], FS_METRICS),
                   'A-5.6': summarize(recorded['samples'], A5_METRICS)}
        print(json.dumps(metrics, indent=2))
        return 0 if metrics == recorded['metrics'] else 1
    if args.repeats < 10:
        parser.error('--repeats must be at least 10')
    repo = args.repo.resolve(strict=True)
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(repo), str(repo / 'prototypes/mounted-runtime')]
    from live_b6_mock import Rehearsal, SOCKET, preflight

    output = args.output_dir.resolve(strict=True)
    os.umask(0o077)
    evidence = Path(tempfile.mkdtemp(prefix='mounted-measurements-', dir=output))
    print(f'Evidence directory: {evidence}', flush=True)
    signals = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)

    def interrupted(signum, _frame):
        raise InterruptedError(f'Operator signal {signum}')

    for signum in signals:
        signal.signal(signum, interrupted)
    with (evidence / 'commands.jsonl').open('x') as log:
        bench = Rehearsal(evidence, log)
        bench.summary = {
            'status': 'running', 'mode': 'mounted_course_benchmark', 'evidence': str(evidence),
            'repeats_requested': args.repeats, 'samples': [],
            'stages': {key: {'status': 'not_run'} for key in ('preflight', 'setup', 'attempt', 'cleanup')},
            'method': {
                'A-3.6': 'monotonic timing inside RunCommand on SSHFS /work; reused fixture, no cache flush',
                'A-5.6': 'fresh sandbox start to mount-ready; no-op executor route wall time; '
                         'idle sandbox cgroup v2 memory.current after readiness, before exec',
                'scope': 'one desktop host, one already-running Docker daemon and one SSHFS stack across repeats',
                'exclusions': 'SSHFS/Docker stack startup and shared daemon/broker/host memory',
                'p95': 'nearest rank',
            },
        }

        def check_host():
            preflight()
            os.environ['DOCKER_HOST'] = SOCKET
            condition(Path('/sys/fs/cgroup/cgroup.controllers').is_file(), 'cgroup v2 is required')
            return 'passed', 0

        if not bench.stage('preflight', check_host):
            bench.summary['status'] = 'blocked'
        else:
            measured = False
            try:
                if bench.stage('setup', lambda: bench.setup_fixture(None)):
                    measured = bench.stage('attempt', lambda: benchmark(bench, args.repeats, {}))
            finally:
                for signum in signals:
                    signal.signal(signum, signal.SIG_IGN)
                cleaned = bench.stage('cleanup', bench.cleanup)
                rows = bench.summary['samples']
                confirmed = cleaned and bench.summary['stages']['cleanup']['status'] == 'passed'
                if measured and confirmed and len(rows) == args.repeats:
                    bench.summary['status'] = 'passed'
                    bench.summary['metrics'] = {'A-3.6': summarize(rows, FS_METRICS),
                                                'A-5.6': summarize(rows, A5_METRICS)}
                else:
                    bench.summary['status'] = 'failed'
        bench.save()
        print(f"{bench.summary['status']}: {evidence / 'summary.json'}")
        return {'passed': 0, 'failed': 1, 'blocked': 2}[bench.summary['status']]


if __name__ == '__main__':
    sys.exit(main())
