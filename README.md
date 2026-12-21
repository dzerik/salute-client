# salute-client

[![CI](https://github.com/dzerik/salute-client/actions/workflows/ci.yml/badge.svg)](https://github.com/dzerik/salute-client/actions/workflows/ci.yml) [![Аудит](https://github.com/dzerik/salute-client/actions/workflows/security.yml/badge.svg)](https://github.com/dzerik/salute-client/actions/workflows/security.yml)

Асинхронный клиент Салюта для Python 3.11–3.14. Текущая версия исходного кода — 0.4.3.
Облако, локальная колонка и передача звука работают независимо. Для установки
клиента не требуется Home Assistant.

| Группа wheel | Модуль | Что доступно |
|---|---|---|
| `home` | `salute_client.home` | Вход, обновление токенов, REST, DTO, дерево дома, кэш, сценарии и WebSocket |
| `sboom` | `salute_client.sboom` | Объявления StarOS, сопряжение, команды, события, общий канал, датчики и инвентарь |
| `cast` | `salute_client.cast` | Сеанс SberCast, синхронизация времени, речь и отправка аудио |
| `audio` | `salute_client.audio` | Загрузка и декодирование аудио через PyAV |

Для речи через Cast достаточно `cast` и уже полученных данных подключения.
Для самостоятельного запроса этих данных у облака добавьте `home`.
Базовый пакет не устанавливает сторонних зависимостей.

## Установка из исходников

Проект сообщества, неофициальная реализация. Python 3.11 или новее.
Выполните в пустом каталоге. В Windows активируйте окружение через `.venv\Scripts\Activate.ps1`.

```bash
git clone https://github.com/dzerik/salute-client.git
cd salute-client
python -m venv .venv
. .venv/bin/activate
python -m pip install '.[home,cast,audio,sboom]'
python -c "import salute_client"
```

## Установка и примеры

Из каталога проекта выполните команды в отдельном виртуальном окружении.

```bash
uv build
python -m pip install 'dist/salute_client-0.4.3-py3-none-any.whl[home,sboom]'
python examples/list_devices.py --demo
python examples/ws_listen.py --demo
```

Демонстрации используют синтетические данные. Без `--demo` скрипты запросят
токен Companion через скрытое приглашение. Для длительной работы с обновлением
токенов используйте `SberClient.from_oauth_setup` или свой `AuthManager`.

```python
from salute_client.home import SberClient


async def device_names(token: str) -> list[str]:
    async with await SberClient.from_companion_token(token) as client:
        return [d.display_name or "—" for d in await client.devices.list()]
```

Фабрики `SberClient` закрывают созданный ими HTTP-клиент. Переданный через
`http=` пул остаётся у вызывающего кода. При прямом создании `HttpTransport`
укажите `owns_http=False` для общего пула. Аргумент `ssl_provider` применяется
только при создании нового пула. Отдельный `WebSocketClient` запускается
внутри `async with ws` вызовом `await ws.run()`. Для остановки вызовите
`await ws.stop()`. Один экземпляр обслуживает одно подключение с переподключениями.

### Локальная колонка

```python
from salute_client.sboom import SberSpeakerClient


async def state(host: str, client_id: str, saved_token: str):
    async with SberSpeakerClient(
        host, client_id=client_id, pin_access_token=saved_token
    ) as speaker:
        speaker.start_listening()
        return await speaker.get_state()
```

При первом входе создайте клиент и вызовите `await speaker.pair_with_button()`
до запуска чтения. Подтвердите запрос кнопкой на колонке. Сохраните возвращённый
токен и `speaker.client_id` в защищённом хранилище приложения. Повторный запуск
использует сохранённую пару значений. Не передавайте токен в аргументах CLI.

SBoom остаётся единственным читателем физического WebSocket. Логический
канал `speaker.open_raw_channel()` выделяется на одну операцию Cast.
Потребитель проверяет сертификат устройства перед передачей данных. Закрытие
канала освобождает его без разрыва родительского соединения. После отправки
команды с неопределённым результатом не повторяйте её на другом канале.

### Обнаружение и дополнительные датчики

Приложение получает объявления `_staros._tcp.local.` через свой провайдер mDNS
и передаёт поля сервисной записи в `parse_discovery`. Функция работает без сети.
Она сохраняет код модели и серийный номер, использует объявленный порт или
20000 при его отсутствии. Для устройства без имени можно передать функцию
`product_name=` из каталога моделей. Неизвестный тип сохраняется как есть.

```python
from salute_client.sboom import SpeakerHardware, parse_discovery


async def read_speaker(host: str, port: int, props: dict[bytes, bytes]):
    device = parse_discovery(host, port, props)
    if device is None:
        return
    hardware = SpeakerHardware(device.host)
    available = await hardware.async_probe()
    if available.iio.has_illuminance:
        print(hardware.iio_reading.illuminance_lux)
    if available.iio.has_thermal:
        print(hardware.iio_reading.soc_temp_c)
    if available.zigbee:
        print(len(hardware.zigbee_devices))
    if available.matter:
        print(len(hardware.matter_devices))
```

Вызывайте `async_probe()` для выбранной колонки. Запросы к libiio на TCP 30431
и хабу на TCP 4242 выполняются только для чтения. Поддержка каждой функции
определяется по ответу устройства. Для последующих опросов используйте
`await hardware.async_refresh()`, а для чтения только датчиков —
`await hardware.async_refresh(include_inventory=False)`. При сбое чтения
инвентаря остаётся последний полученный список. Подтверждённый пустой ответ
очищает его. SDK не запускает таймер или сетевой поиск.

## Температура климатических устройств

С версии 0.4.1 свойство `target_temperature` читает `hvac_temp_set_float` из
`reported_state` без потери точности. Если дробного ключа нет или устройство заявило только
целочисленный вариант, сохраняется прежнее чтение
целого `hvac_temp_set`. В `float_values.range.step` возвращается шаг из ответа
Gateway либо `None`. Для отправки дробного значения используйте
`AttributeValueDto.of_float("hvac_temp_set_float", 21.5)` только для устройств с этим ключом.

HTTP-запросы авторизации, Gateway и аудио ожидают ответ без сжатия. Сжатые тела отклоняются до чтения. См. [политику безопасности](https://github.com/dzerik/salute-client/blob/main/SECURITY.md).

## Разработка

```bash
uv sync --locked --all-extras --python 3.13
uv run --locked --all-extras pytest -q
uv run --locked --all-extras ruff check src tests scripts examples
uv run --locked --all-extras ruff format --check src tests scripts examples
uv run --locked --all-extras mypy
uv build
python scripts/check_wheel.py dist/salute_client-0.4.3-py3-none-any.whl
```

Последняя команда создаёт 20 чистых окружений, проверяет базовый импорт,
каждую группу отдельно и оба автономных примера. Нужен uv.

## Поставка в HACS

До публикации на PyPI в каждую интеграцию попадают нужные файлы из wheel
и лицензии. У SberHome это `home`, `cast` и `audio`, у SBoom только `sboom`.
Модули в `custom_components/<domain>/_salute_client/` генерируются, правки
вносите в `src/salute_client/`. В манифестах HA остаются зависимости
выбранных модулей. Для проверки запустите следующие команды из корня SDK.

```bash
# Версия из _salute_client/GENERATED.md в SberHome 7.1.0b17
wheel=dist/salute_client-0.4.1-py3-none-any.whl
python scripts/sync_integrations.py "$wheel" --home ../ha-sberhome --check
```

При независимом обновлении указывайте wheel из файла `_salute_client/GENERATED.md`
проверяемой интеграции. Для SBoom передайте `--sboom ../sboom_ha` с указанной в нём версией.

Для обновления уберите `--check`. Лишние файлы скрипт показывает и оставляет
для ручной проверки. Для обновления одного проекта передайте только его путь.

Проверка обновления и отката использует Python с зависимостями обеих интеграций,
включая HA и `zvuk-client`. Нужны локальные исходные репозитории и сохранённые
коммиты до переноса. Тест использует временные каталоги и имитирует соединения.
С версии 0.4.2 проверка находит модуль голосового транспорта как в корне
SberHome, так и в пакете `audio/`. Для этого изменения обновлять клиент
в установленных интеграциях не требуется.

```bash
python scripts/check_integrations.py --wheel dist/salute_client-0.4.3-py3-none-any.whl \
  --home ../ha-sberhome --sboom ../sboom_ha \
  --previous-home 7498539 --previous-sboom f7f2eb4
```

Сравниваются дерево, обновление состояния одного устройства, URL подписки,
число событий, команда громкости и срок жизни общего канала. Проверка
не запускает HA на сервере и не воспроизводит звук дома.

[Задачи и проверка на R2](https://github.com/dzerik/salute-client/blob/main/openspec/changes/extract-salute-client/tasks.md) ·
[Порядок выделения библиотек](https://github.com/dzerik/salute-client/blob/main/openspec/README.md)

## Сообщество и лицензия

[Изменения](https://github.com/dzerik/salute-client/blob/main/CHANGELOG.md) · [Помощь](https://github.com/dzerik/salute-client/blob/main/SUPPORT.md) · [Участие](https://github.com/dzerik/salute-client/blob/main/CONTRIBUTING.md) · [Правила общения](https://github.com/dzerik/salute-client/blob/main/CODE_OF_CONDUCT.md) · [Безопасность](https://github.com/dzerik/salute-client/blob/main/SECURITY.md) · [MIT](https://github.com/dzerik/salute-client/blob/main/LICENSE) · [Правовые сведения](https://github.com/dzerik/salute-client/blob/main/LEGAL.md)
