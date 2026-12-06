"""Reproduce the two full three-pair matrices using the published attempt records."""
from collections import Counter
import json
from pathlib import Path
from statistics import median

from checkpoint3_matrix import group

EVIDENCE = Path(__file__).resolve().parents[1] / 'docs/checkpoint3-evidence'


def main():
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
