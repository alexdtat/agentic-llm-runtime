"""Rebuild the checkpoint 3 Markdown tables from completed mounted runs."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1] / 'results'
RUNS = {
    'sequential': 'harness-thinking-off-01/sequential-v2',
    'smolagents': 'harness-thinking-off-01/smolagents-v2',
    'sequential, повтор': 'qwen-repeatability-01/sequential-v2',
}


def load(path):
    return json.loads(path.read_text())


def group(task):
    if task.startswith('S-N'):
        return 'S-N'
    if task.startswith('S-B'):
        return task[2:]
    return task.split('.')[0]


def series(folder, paired=None):
    if paired is None:
        progress = load(folder / 'progress.json')
        if progress['status'] != 'complete':
            raise ValueError(f'Incomplete progress at {folder}')
        attempts = progress['attempts']
    else:
        attempts = [dict(task_id=a['task'], repeat=a['repeat'], outcome=a['official'])
                    for a in paired if a['harness'] == folder.name]
    plan = load(folder / 'plan.json')
    expected = {(a['task_id'], a['repeat']) for a in plan['attempts']}
    rows = {}
    for a in attempts:
        key = task, repeat = (a['task_id'], a['repeat'])
        case = folder / f'{repeat:02d}-{task}'
        outcome = load(case / 'grade.json')['outcome']
        if outcome != a['outcome'] or outcome not in ('pass', 'fail') or key in rows:
            raise ValueError(f'Inconsistent result at {case}')
        replies = load(case / 'responses.json')
        tokens = [r.get('completion_tokens') for r in replies]
        rows[key] = (int(outcome == 'pass'), sum(t for t in tokens if t is not None),
                     load(case / 'summary.json')['wall_seconds'], tokens.count(None))
    if rows.keys() != expected or len(expected) != len(plan['attempts']):
        raise ValueError(f'Incomplete series at {folder}')
    return rows


def raw_series(paths=RUNS, paired=None):
    runs = {}
    settings = []
    for name, path in paths.items():
        folder = ROOT / path
        identity = load(folder / 'identity.json')
        identity.pop('harness')
        settings.append(identity)
        runs[name] = series(folder, paired)
    first = next(iter(runs.values()))
    if any(s != settings[0] for s in settings) or any(r.keys() != first.keys() for r in runs.values()):
        raise ValueError('Series settings or attempt keys differ')
    return runs

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw', action='store_true', help='Read the original local evidence directories')
    parser.add_argument('--export', type=Path, help='Write compact data from the original evidence')
    parser.add_argument('--deepseek', type=Path, help='Comparison directory containing both complete DeepSeek series')
    parser.add_argument('--published-deepseek', action='store_true', help='Read compact DeepSeek evidence')
    args = parser.parse_args()
    evidence = ROOT.parent / 'docs/checkpoint3-evidence'
    if args.published_deepseek and (args.deepseek or args.raw or args.export):
        parser.error('--published-deepseek reads only the compact dataset')
    if args.deepseek:
        names = ('sequential-v2', 'smolagents-v2')
        paths = {name: args.deepseek.resolve() / name for name in names}
        for name, folder in paths.items():
            ident = load(folder / 'identity.json')
            if ident['harness'] != name or ident['model'] != 'deepseek-ai/DeepSeek-V4.1-Flash-1017':
                parser.error('Unexpected DeepSeek model or harness')
        manifest = args.deepseek / 'paired-progress.json'
        paired = load(manifest) if manifest.exists() else None
        if paired is not None and {a['harness'] for a in paired} != set(names):
            parser.error('Unexpected harness names in paired progress')
        runs = raw_series(paths, paired)
    elif args.raw or args.export:
        runs = raw_series()
    else:
        filename = 'deepseek-attempts.json' if args.published_deepseek else 'attempts.json'
        data = load(evidence / filename)
        runs = {name: {(task, repeat): (score, tokens, seconds, missing[0] if missing else 0)
                       for task, repeat, score, tokens, seconds, *missing in rows}
                for name, rows in data.items()}
    if args.export:
        data = {name: [[*key, *values] for key, values in rows.items()] for name, rows in runs.items()}
        args.export.write_text(json.dumps(data, ensure_ascii=False) + '\n')
    first = next(iter(runs.values()))
    groups = defaultdict(list)
    for key in first:
        groups[group(key[0])].append(key)
    print('В ячейке — успехи / попытки, затем число успехов отдельно по трём повторам. '
          'Собственные варианты S-B входят в соответствующие Б1–Б8.\n')
    print('| БАФ или составная задача | ' + ' | '.join(runs) + ' |')
    print('|' + '---|' * (len(runs) + 1))
    for name, keys in sorted(groups.items()):
        cells = []
        for run in runs.values():
            scores = [sum(run[k][0] for k in keys if k[1] == i) for i in (1, 2, 3)]
            cells.append(f'{sum(scores)}/{len(keys)} ({", ".join(map(str, scores))})')
        print('| ' + ' | '.join([name, *cells]) + ' |')
    print('\n| Серия | Успехи | Учтённые выходные токены | Вызовы без данных о токенах | Время попытки, медиана, с |')
    print('|---|---:|---:|---:|---:|')
    for name, run in runs.items():
        scores, tokens, seconds, missing = zip(*run.values())
        print(f'| {name} | {sum(scores)}/{len(scores)} | {sum(tokens)} | {sum(missing)} | {median(seconds):.1f} |')
    print('\nВремя включает подготовку стенда, выполнение, оценку и очистку. Токены суммируются по ответам провайдера.')
    print('\n| Парное сравнение | Оба прошли | Только первый | Только второй | Оба упали |')
    print('|---|---:|---:|---:|---:|')
    for other_name, other in list(runs.items())[1:]:
        label = 'его повтор' if other_name == 'sequential, повтор' else other_name
        name = f'{next(iter(runs))} / {label}'
        pairs = Counter((first[k][0], other[k][0]) for k in first)
        print('| ' + name + ' | ' + ' | '.join(str(pairs[p]) for p in [(1,1),(1,0),(0,1),(0,0)]) + ' |')


if __name__ == '__main__':
    main()
