# Среда исполнения LLM-агента — задание A

## Финальная защита

[Слайды PDF](docs/defense.pdf) · [PowerPoint с заметками](docs/defense.pptx) · [Схема архитектуры](docs/defense-architecture.svg) · [Матрица БАФ](docs/checkpoint3-evidence/final-matrix.md) · [Отчёт и разбор ошибок](docs/checkpoint-3.md) · [Выбор пары](track_a/docs/adr/0006-harness-pair.md) · [Двухмашинное демо](#сервер-и-клиент-с-настоящим-work) · [Трасса демо](docs/checkpoint3-evidence/mounted-compose-vm.jsonl) · [Результаты CI](docs/checkpoint3-evidence/offline-ci-summary.log)

Из корня клона команды ниже воспроизводят таблицы по сохранённым данным без ключей модели и GPU:

```bash
make matrix-final                                # Три пары, исходная серия и полный повтор
make matrix                                      # Детали исходного парного сравнения 1017
python3 scripts/checkpoint3_matrix.py            # Qwen, включая контрольный повтор
python3 prototypes/mounted-runtime/measure.py --saved docs/checkpoint2-evidence/measurements.json
```

Последняя команда пересчитывает медиану и p95 из [сырых замеров](docs/checkpoint2-evidence/measurements.json) и сверяет их с отчётом. Для **новых** измерений тем же протоколом из корня выполните `python3 prototypes/mounted-runtime/measure.py --repeats 12`. Нужен подготовленный однохостовый [стенд ЧП2](prototypes/mounted-runtime/README.md) с cgroup v2, UID 1000, готовыми диагностическими образами, Docker, FUSE и действующим разрешением sudo. Новая серия создаёт отдельный каталог в `results/`. [Условия модели и результаты по попыткам](docs/checkpoint3-evidence/deepseek-attempts.json) · [Протокол серии](docs/checkpoint3-evidence/deepseek-protocol.json)

Для **новой серии БАФ** (39 задач × 3 повтора × 3 пары) используйте полный Git-клон и активируйте Python-окружение стенда. Команда `bash scripts/reproduce-defense.sh --verify` без ключа и запросов к моделям восстанавливает измеренную версию в отдельном каталоге `results/`, сверяет хеши среды и набора задач, порядок задач и повторов. Для запуска на подготовленном Linux-стенде с Docker, FUSE, UID 1000, sudo, историческими образами `course-feasibility:2026-11-06` и `agentic-sandbox:cpu-v1`, PyYAML 6.0.3 и [зависимостями харнессов](track_a/harness-requirements.txt) экспортируйте `COURSE_LITELLM_KEY` с доступом к обеим моделям и выполните `bash scripts/reproduce-defense.sh --run`. Команда запускает 351 попытку с лимитом 2048 выходных токенов на вызов. Для независимого повтора запустите её ещё раз. Каждая серия получает собственный каталог с протоколами попыток и оценками. [Подготовка стенда](prototypes/mounted-runtime/README.md)

Из сырых каталогов двух завершённых серий файл опубликованных данных собирается командой ниже. В качестве `FIRST` и `REPEAT` укажите каталоги, напечатанные скриптом запуска.

```bash
python3 scripts/final_matrix.py --export-inputs "$FIRST/1017" "$FIRST/0731-sequential-v2" "$REPEAT/1017" "$REPEAT/0731-sequential-v2"
```

## ЧП3 · проверка из чистого клона

Из корня проекта выполните `make matrix-final`. Нужны Make и Python 3. Команда восстановит из сохранённых попыток DeepSeek таблицу по каждой БАФ, итоги по трём повторам и сводку по обеим сериям. Ключ модели и каталог сырых результатов не требуются. [Данные всех 702 попыток](docs/checkpoint3-evidence/final-attempts.json) · [Протокол и результаты](docs/checkpoint-3.md#итоговое-парное-сравнение-deepseek)

Для демонстрации клиента выполните `make demo` (Linux, Python 3, Docker Engine и Compose v2 с поддержкой `--wait`). Команда запускает Application, ModelProxy и FixtureExecutor в отдельном Compose-проекте, открывает сессию штатным CLI, отправляет сообщение, выводит вызовы WriteFile и ReadFile, проверяет содержимое mock.txt и закрывает сессию. При выходе удаляются контейнеры и тома этой демонстрации. Порт на loopback назначается автоматически. Первая сборка может потребовать доступа к реестру образов.

В демо используются mock-модель и временная файловая среда. [Сценарий с настоящей клиентской папкой через SSHFS](docs/two-host-checkpoint2.md) и [графический клиент для подготовленного экспорта](docs/checkpoint-3.md#desktop-клиент-подготовленного-экспорта) описаны отдельно.

## Что это

Клиент отправляет задачу серверному харнесу. Харнес по очереди вызывает модель и инструменты, а команды агента выполняются в изолированном Docker-контейнере. В профиле ЧП2 рабочая папка клиента доступна контейнеру как `/work` через SSHFS.

**[Отчёт ЧП2: схема, трейсы, результаты БАФ и замеры](docs/checkpoint-2.md).** Между ThinkPad и desktop проверена запись и чтение в обе стороны. Полный БАФ выполнен отдельно на desktop с синтетическим экспортом и локальной Qwen. [Двуххостовая демонстрация](docs/two-host-checkpoint2.md) · [Результаты по попыткам](docs/checkpoint2-evidence/baf.json)

[Сравнение харнессов после ЧП2: схема, реальные границы SSE, очистка и команды эксперимента](docs/harness-comparison.md)

## Архитектура

В mounted v2 клиент обращается к Application по HTTP. Application проверяет владельца сессии и запускает агентный цикл. ModelProxy отправляет сообщения провайдеру модели. Когда модель запрашивает инструмент, MountedExecutor выполняет его в sandbox текущего запуска и возвращает результат харнесу. В двуххостовом режиме broker монтирует папку клиентского SFTP-экспортера через SSH-туннель; sandbox получает её через bind mount. [Подробная схема и жизненный цикл](docs/checkpoint-2.md) · [Архитектурные решения](track_a/docs/adr/)

Sandbox работает без сети, с UID 1000, файловой системой образа только для чтения и ограничениями ресурсов. Docker socket доступен исполнителю и даёт широкие права на хосте. Стенд рассчитан на одного доверенного оператора. [Проверки изоляции и отказов](docs/mounted-checkpoint2-failures.md) · [Лимиты](docs/mounted-limits-checkpoint2.md)

## Сервер и клиент с настоящим `/work`

Нужны две Linux-машины (для клиента подходит ВМ), Docker Engine и Compose v2 на сервере, Python 3 и копия репозитория на обеих. Для примера используется одна выделенная пустая папка, один оператор и CPU-модель-заглушка. Клиент владеет файлами, сервер запускает Application, ModelProxy и MountedExecutor, каждый run получает отдельный sandbox. Для первой сборки может понадобиться доступ к реестру образов.

**1. На клиенте подготовьте папку и SSH-доступ.** Создайте тестовый каталог, например `mkdir -p "$HOME/agentic-work"`. Серверу нужен SFTP-доступ к этой папке по SSH-ключу; проверьте отпечаток ключа хоста при настройке SSH. Обозначим адрес, доступный с сервера, через `CLIENT_HOST`, имя клиента через `CLIENT_USER`, полный путь папки через `CLIENT_DIR`. У QEMU с пробросом SSH это может быть `127.0.0.1` и отдельный порт. Для маршрута через обратный туннель и экспортера с ограниченным деревом и защитой `.git` см. [двухмашинный стенд](docs/two-host-checkpoint2.md). Обычный SFTP-доступ ниже предназначен для выделенной тестовой папки; он сам не добавляет эти ограничения.

**2. На сервере подключите экспорт.** Укажите значения для своего клиента. `CLIENT_KEY` и `KNOWN_HOSTS` — абсолютные пути к ключу и файлу проверенных ключей хостов на сервере. Используйте пустую точку монтирования. Sandbox работает с UID:GID 1000:1000, поэтому этому пользователю необходим доступ к тестовой папке. Выполняйте команды из корня репозитория.

```bash
CLIENT_HOST=laptop.example
CLIENT_PORT=22
CLIENT_USER=ubuntu
CLIENT_DIR=/home/ubuntu/agentic-work
CLIENT_KEY="$HOME/.ssh/agentic-client"
KNOWN_HOSTS="$HOME/.ssh/known_hosts"
MOUNT="$PWD/.runtime/mount"
mkdir -p "$MOUNT"
sudo sshfs -F /dev/null -p "$CLIENT_PORT" \
  -o "IdentityFile=$CLIENT_KEY,UserKnownHostsFile=$KNOWN_HOSTS,StrictHostKeyChecking=yes,IdentitiesOnly=yes,BatchMode=yes" \
  -o allow_other,default_permissions,nodev,nosuid,noexec,dir_cache=no,attr_timeout=0,entry_timeout=0,negative_timeout=0 \
  "$CLIENT_USER@$CLIENT_HOST:$CLIENT_DIR" "$MOUNT"
findmnt --mountpoint "$MOUNT" -o TARGET,FSTYPE
```

Должен появиться тип `fuse.sshfs`. Пакет `sshfs` устанавливается на сервере. Для режима только чтения добавьте `ro` к опциям SSHFS и укажите `MOUNT_ACCESS_MODE=ro` в серверном `.env`.

**3. На сервере поднимите сервисы.** При первом запуске генератор создаёт локальный `.env` с отдельными случайными токенами и grant для этого экспорта. Для существующего `.env` сверьте поля с [.env.example](.env.example). Клиенту по доверенному каналу передайте только `PROBE_TOKEN` и `EXPORT_GRANT`.

```bash
python3 scripts/mounted-env.py "$MOUNT"  # один раз
docker compose up --build -d --wait
docker compose ps
```

API слушает `127.0.0.1:8080` на сервере. Executor проверяет наличие SSHFS и передаёт Docker путь к экспорту на хосте. Тома хранят состояние и трассы. Смена экспорта требует остановки Compose, закрытия старых сессий и нового grant. Для независимого экспорта используйте отдельное имя Compose-проекта и отдельные учётные данные.

**4. На клиенте подключитесь и проверьте обмен.** Откройте SSH-туннель к API в отдельном терминале (замените `user@server` своим адресом):

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18080:127.0.0.1:8080 user@server
```

В другом клиентском терминале из корня клона введите полученные значения и запустите проверку на подготовленной RW-папке:

```bash
read -rsp 'Client token: ' PROBE_TOKEN; echo; export PROBE_TOKEN
read -rsp 'Export grant: ' EXPORT_GRANT; echo; export EXPORT_GRANT
python3 -m track_a.mounted_check --url http://127.0.0.1:18080 --export "$HOME/agentic-work"
```

Клиент сверит выбранную папку с grant. Mock через WriteFile создаст содержимое `mock.txt`, клиент проверит его и запишет случайную строку, затем ReadFile прочитает её из sandbox. Команда завершается строкой `PASS session=…`, закрывает сессию и убирает тестовый файл. Если `mock.txt` уже существует, проверка останавливается. Для чата откройте `python3 -m track_a.desktop --port 18080 --grant "$EXPORT_GRANT"` и выберите ту же папку (нужен Python с Tk). При использовании внешней модели параметры `MODEL_BACKEND=openai-compatible`, `MODEL_BASE_URL`, `MODEL_NAME` и `MODEL_API_KEY` читает ModelProxy; автоматическая проверка выше рассчитана на mock.

**Проверка ЧП3, 3 декабря 2026.** Клиент Ubuntu в QEMU подключился к корневому Compose на desktop. В первом запуске клиент увидел запись из sandbox, во втором sandbox прочитал изменённые клиентом байты. Оба запуска завершены, сессия закрыта. После остановки проверено отсутствие тестового файла, монтирования, контейнеров, сетей и томов этого прогона. [JSONL-трасса сессии](docs/checkpoint3-evidence/mounted-compose-vm.jsonl).

**Остановка.** Закройте сессию и клиентский туннель. На сервере выполните `docker compose down`, затем `sudo umount -- "$MOUNT"`. Опция `docker compose down -v` также удаляет тома с состоянием и трассами.

**Прежний CPU-v1** с временным `/work` доступен отдельно: задайте `PROBE_TOKEN` и выполните `docker compose -f track_a/compose.yaml up --build -d --wait`. Для CLI и остановки используйте тот же `-f track_a/compose.yaml`. [Команды CPU-v1](track_a/README.md)

## Трассы сессий v2

Application пишет по одной строке JSON на событие в `STATE_DIR/traces/<session_id>.jsonl`. В корневом Compose это `/state/traces/` внутри Application. Пока стенд работает, трассу открытой или уже закрытой сессии можно прочитать командой:

```bash
docker compose exec -T application cat "/state/traces/$sid.jsonl"
```

В строках есть общий `trace_id`, последовательность, время, ID запуска, тип инструмента и ID операции. Для завершённых операций записываются длительность в миллисекундах, исход или код возврата. Вызов модели содержит счётчики токенов, когда их вернул провайдер. Сообщения, ответы, аргументы команд и байты файлов в трассу не входят. Закрытие сессии сохраняет трассу; удаление тома Application удаляет её вместе с состоянием. Для старых сессий история до обновления недоступна.

## Тесты

**Полный набор CI запускается командой `make ci`.** Из корня клона один раз подготовьте зависимости с доступом к сети. Нужны Linux, Python 3.12 с поддержкой venv, Make, Docker Engine, Compose 2.24.4+ и полная история Git. На Linux x86-64:

```bash
python3 -m venv .runtime/ci
.runtime/ci/bin/python -m pip install -r requirements.txt -r track_a/harness-requirements.txt -r track_a/baf-v2/grader-requirements.txt
curl -fsSL --retry 2 -o .runtime/ci/gitleaks.tar.gz https://github.com/gitleaks/gitleaks/releases/download/v8.24.3/gitleaks_8.24.3_linux_x64.tar.gz
echo '9991e0b2903da4c8f6122b5c3186448b927a5da4deef1fe45271c3793f4ee29c  .runtime/ci/gitleaks.tar.gz' | sha256sum --check && tar -xzf .runtime/ci/gitleaks.tar.gz -C .runtime/ci/bin gitleaks
make ci-images
```

Повторите `make ci-images` после изменения исходников, входящих в Docker-образы. После подготовки можно отключить интернет:

```bash
make ci
```

Команда проверяет историю Git, UI/CLI, инфраструктуру, сохранённые матрицы и дымовой набор БАФ на обоих харнесах с mock-моделью. Затем выполняет HTTP-демо v2 и Docker-проверки CPU-v1 с аварийным перезапуском и очисткой. Использует локальные образы, внутренние сети Docker и loopback. Нужен доступ к локальному Docker-сокету. Ключи модели, SSHFS, ВМ и сервер из корневого Compose для CI не требуются. Код возврата ненулевой при ошибке любого этапа. [Результат локального прогона без внешнего интерфейса](docs/checkpoint3-evidence/offline-ci-summary.log).

Команды запускаются из корня репозитория. [Полный перечень шагов GitHub Actions](.github/workflows/cpu.yml) · [Успешная проверка сдаваемой ревизии ЧП2](https://github.com/alexdtat/agentic-llm-runtime/actions/runs/44729876856)

| Команда | Что проверяет |
|---|---|
| `python3 -m unittest -v tests.test_runtime_v2` | HTTP и CLI v2, историю сессии, отмену и восстановление |
| `python3 -m unittest -v tests.test_mounted_runtime tests.test_mounted_failures` | Mounted-профиль, режимы доступа и обработку сбоев офлайн |
| `python3 -m track_a.baf_smoke --output results/baf-smoke-ci` | Восемь простых задач со скриптовым mock; сохраняет результаты попыток |
| `python3 -m unittest -v tests.test_baf_smoke` | Границы smoke-теста и классификацию исходов |
| `make test` или `./scripts/check.sh` | Docker-интеграцию CPU-v1, исторический replay Б1–Б5, восстановление после перезапуска и очистку |

Docker-проверка создаёт отдельный Compose-проект и сохраняет журналы в `results/agentic-check-*/`. Для полного БАФ с реальной моделью есть [отдельная команда и требования к стенду](docs/baf-smoke-v2.md#полный-живой-mounted-баф). Для замеров A-3.6 и A-5.6 опубликованы [методика, сырые значения, медиана и p95](docs/checkpoint2-evidence/measurements.json).

## Структура

| Компонент | Где искать |
|---|---|
| Клиент и контракты | [CLI](track_a/cli.py), [HTTP-клиент](track_a/client.py), [схема v2](track_a/protocol-v2.schema.json) |
| Gateway и харнес v2 | [Application](track_a/application.py), [агентный цикл](track_a/run_loop.py) |
| LLM-прокси и провайдер | [ModelProxy](track_a/model_proxy.py), [адаптер модели](track_a/model.py) |
| Сандбокс и монтирование | [MountedExecutor](track_a/mounted_executor.py), [стенд, broker и двуххостовый runner](prototypes/mounted-runtime/) |
| БАФ | [Задачи v2](track_a/baf-v2/), [исторические фикстуры](track_a/baf/), [чекер результатов](track_a/baf_grade.py) |
| Отчёты | [ЧП3](docs/checkpoint-3.md), [ЧП2](docs/checkpoint-2.md), [свидетельства ЧП2](docs/checkpoint2-evidence/), [исторический пакет ЧП1](docs/checkpoint-1.md) |

## Модели

В полном БАФ для ЧП2 использована локальная **Qwen3.8-27B** через ModelProxy. Она сама генерировала действия. Доступ к целевой DeepSeek на момент прогона ещё не был получен; соответствие Qwen порогу Artificial Analysis Intelligence Index на дату выбора не подтверждено. В CI smoke v2 использует скриптовый mock. [Условия и ограничения эксперимента](docs/checkpoint-2.md) · [Критерий выбора модели](https://github.com/deeppavlov/agentic-course-itmo/blob/main/projects/README.md#0-1-модели)

Для внешнего провайдера в CPU-v1 задайте `MODEL_BACKEND=openai-compatible`, `MODEL_BASE_URL` с суффиксом `/v1`, `MODEL_NAME` и при необходимости `MODEL_API_KEY`, затем пересоздайте gateway. Адрес должен быть доступен из контейнера: его `127.0.0.1` указывает на сам контейнер. Ключ провайдера в CPU-v1 получает gateway. [Настройки CPU-v1](track_a/README.md)
