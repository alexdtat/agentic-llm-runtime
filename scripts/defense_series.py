"""Launch a fresh comparison from the verified historical checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys

repo = Path(__file__).resolve().parents[1]
mode, study_arg = sys.argv[1:]
study = Path(study_arg)
runtime = study / 'runtime'
sys.path[:0] = [str(runtime), str(runtime / 'prototypes/mounted-runtime')]
import live_baf_batch as batch

protocol = json.loads((repo / 'docs/checkpoint3-evidence/deepseek-protocol.json').read_text())
plan = batch.build_plan()
identity = batch.runtime_identity()
expected = [(task, repeat) for repeat in range(1, protocol['repeats'] + 1) for task in protocol['tasks']]
actual = [(a['task_id'], a['repeat']) for a in plan['attempts']]
if (identity != (protocol['git_revision'], protocol['runtime_sha256']) or actual != expected or
        plan['suite_sha256'] != '7207cb69ca9f00ebe832ac472d6de95689887a868a8760af2ac0daaee6fd509e'):
    sys.exit('Historical runtime or task plan differs')
print(f'Verified runtime {identity[1]}, {len(actual)} planned attempts per pair', flush=True)
if mode == '--verify':
    sys.exit(0)
if mode != '--run':
    sys.exit('Expected --run or --verify')
from track_a.harnesses import resolve
import yaml

resolve('smolagents-v2')
if yaml.__version__ != '6.0.3':
    sys.exit('Expected PyYAML 6.0.3')
key = os.environ.pop('COURSE_LITELLM_KEY', '')
if not key:
    sys.exit('Set COURSE_LITELLM_KEY in the calling terminal')
base = batch.course_probe.BASE
opener = batch.build_opener(batch.ProxyHandler({}), batch.NoRedirect)
model = protocol['model']
third = 'deepseek-ai/DeepSeek-V4-Flash-0731'
if not {model, third}.issubset(batch.course_probe.catalog(opener, key)):
    sys.exit('Both models must be available to the course key')
with batch.batch_lock():
    subprocess.run(['sudo', '-v'], check=True)
    batch.preflight()
    os.environ['DOCKER_HOST'] = 'unix:///var/run/docker.sock'
    harnesses = ('sequential-v2', 'smolagents-v2')
    paired = study / '1017'
    paired.mkdir()
    for harness in harnesses:
        folder = paired / harness
        folder.mkdir()
        settings = dict(git_revision=identity[0], runtime_sha256=identity[1],
                        suite_sha256=plan['suite_sha256'], model=model, model_endpoint=base,
                        profile='mounted_v2_live', response_format='json_object', harness=harness,
                        thinking='provider default', max_tokens=2048, temperature=0,
                        provider_timeout_s=60, proxy_timeout_s=65, task_ids=protocol['tasks'])
        batch.baf_attempt.persist(folder / 'identity.json', settings)
        batch.baf_attempt.persist(folder / 'plan.json', plan)
    rows = []
    consecutive_infra = 0
    for i, attempt in enumerate(plan['attempts']):
        for harness in (harnesses if i % 2 == 0 else reversed(harnesses)):
            folder = paired / harness
            case = folder / f"{attempt['repeat']:02d}-{attempt['task_id']}"
            subprocess.run(['sudo', '-v'], check=True)
            case.mkdir()
            with (case / 'commands.jsonl').open('x') as log:
                batch.Case(case, log, batch.read_json(folder / 'identity.json'), folder / 'plan.json',
                           attempt, (base, model, key, opener)).execute_case()
            summary = batch.read_json(case / 'summary.json')
            grade = batch.read_json(case / 'grade.json')
            if (summary['stages']['cleanup']['status'] != 'passed' or
                    summary['stages']['attempt'].get('close') != 'confirmed' or
                    grade['outcome'] != summary['status']):
                sys.exit(f'Inspect attempt at {case}')
            rows.append(dict(harness=harness, task=attempt['task_id'], repeat=attempt['repeat'],
                             official=grade['outcome'], reason=grade.get('reason')))
            batch.baf_attempt.persist(paired / 'paired-progress.json', rows)
            print(f"{len(rows)}/234 {harness} {case.name} {grade['outcome']}", flush=True)
            consecutive_infra = consecutive_infra + 1 if grade['outcome'] == 'infra_error' else 0
            if consecutive_infra >= 2:
                sys.exit(f'Inspect consecutive infrastructure failures at {paired}')
    folder = study / '0731-sequential-v2'
    folder.mkdir()
    sys.exit(batch.run_batch(folder, (base, third, key, opener), 'sequential-v2',
                             course_limits=(2048, 60), json_object=True))
