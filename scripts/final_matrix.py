"""Reproduce the two full three-pair matrices using the published attempt records."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from checkpoint3_matrix import group, load, series

EVIDENCE = Path(__file__).resolve().parents[1] / 'docs/checkpoint3-evidence'


def export_attempts(roots):
    published = {}
    for harness, model in [('sequential-v2', '1017'), ('smolagents-v2', '1017'), ('sequential-v2', '0731')]:
        batches = {}
        published[f'{harness} + {model}'] = batches
        for label, (paired_root, single_root) in zip(('исходная', 'повтор'), (roots[:2], roots[2:])):
            paired = model == '1017'
            folder = paired_root / harness if paired else single_root
            identity = load(folder / 'identity.json')
            if identity['harness'] != harness or not identity['model'].endswith('-' + model):
                raise ValueError(f'Unexpected model or harness at {folder}')
            manifest = load(paired_root / 'paired-progress.json') if paired else None
            rows = []
            batches[label] = rows
            for (task, repeat), (_, tokens, seconds, missing) in series(folder, manifest).items():
                case = folder / f'{repeat:02d}-{task}'
                summary = load(case / 'summary.json')
                grade = load(case / 'grade.json')
                stages = summary['stages']
                if (summary['identity'] != identity or summary['status'] != grade['outcome']
                        or stages['cleanup']['status'] != 'passed' or stages['attempt'].get('close') != 'confirmed'):
                    raise ValueError(f'Inconsistent evidence at {case}')
                responses = load(case / 'responses.json')
                timeouts = sum(r.get('request_error') == 'TimeoutError' for r in responses)
                rows.append(dict(task=task, repeat=repeat, outcome=grade['outcome'], reason=grade['reason'],
                                 seconds=seconds, tokens=tokens, missing_usage=missing, timeouts=timeouts))
    print(json.dumps(published, ensure_ascii=False, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export-inputs', type=Path, nargs=4,
                        metavar=('ORIG_1017', 'ORIG_0731', 'REPEAT_1017', 'REPEAT_0731'),
                        help='Reconstruct the compact JSON from four complete result directories')
    args = parser.parse_args()
    if args.export_inputs:
        return export_attempts(args.export_inputs)
    data = json.loads((EVIDENCE / 'final-attempts.json').read_text())
    protocol = json.loads((EVIDENCE / 'deepseek-protocol.json').read_text())
    expected = {(task, rep) for task in protocol['tasks'] for rep in range(1, protocol['repeats'] + 1)}
    groups = sorted({group(task) for task, _ in expected})
    by_function = {name: [] for name in groups}
    print('# Полное сравнение трёх пар\n')
    print('Каждая строка охватывает 39 задач по три повтора. Время включает подготовку, оценку и очистку. '
          'Токены суммируются по ответам с доступной статистикой.\n')
    print('| Пара | Серия | Успехи | По повторам | Медиана, с | Выходные токены | Без статистики | Дедлайн | Таймауты запроса | infra_error |')
    print('|---|---|---:|---|---:|---:|---:|---:|---:|---:|')
    for pair, batches in data.items():
        for label in ('исходная', 'повтор'):
            rows = batches[label]
            if len(rows) != len(expected) or {(r['task'], r['repeat']) for r in rows} != expected:
                raise ValueError(f'Incomplete or duplicate attempts: {pair}, {label}')
            passed = [r for r in rows if r['outcome'] == 'pass']
            repeats = Counter(r['repeat'] for r in passed)
            cols = [pair, label, f'{len(passed)}/{len(rows)}', ' / '.join(str(repeats[i]) for i in (1, 2, 3)),
                    f"{median(r['seconds'] for r in rows):.1f}", sum(r['tokens'] for r in rows),
                    sum(r['missing_usage'] for r in rows), sum(r['reason'] == 'deadline_exceeded' for r in rows),
                    sum(r['timeouts'] for r in rows), sum(r['outcome'] == 'infra_error' for r in rows)]
            print('| ' + ' | '.join(map(str, cols)) + ' |')
            counts = Counter(group(r['task']) for r in passed)
            for name in groups:
                by_function[name].append(counts[name])
    print('\nВ каждой ячейке приведены успехи исходной серии и повтора. Свои варианты S-B входят в соответствующие Б1–Б8.\n')
    print('| БАФ | Попыток на серию | ' + ' | '.join(data) + ' |')
    print('|---|---:|' + '---:|' * len(data))
    for name, counts in by_function.items():
        n = sum(group(task) == name for task, _ in expected)
        print(f'| {name} | {n} | ' + ' | '.join(f'{a} → {b}' for a, b in zip(counts[::2], counts[1::2])) + ' |')


if __name__ == '__main__':
    main()
