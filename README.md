# salute-client

Клиент Салюта для облака SberHome, локального управления SBoom и передачи звука SberCast. Пользователи библиотеки — SberHome и SBoom.

Управление колонкой доступно без облака. Речь может использовать открытый канал SBoom.

Проект 1 из 7 в плане выделения библиотек. Пока подготовлены структура пакета
`salute_client`, проверка установки и предложение OpenSpec. Реализация запланирована.

[Общий порядок работ](openspec/README.md) для семи проектов.

## План работ

- [Цель и границы](openspec/changes/extract-salute-client/proposal.md)
- [Устройство библиотеки и переход](openspec/changes/extract-salute-client/design.md)
- [Требования и сценарии](openspec/changes/extract-salute-client/specs/)
- [Задачи и критерии завершения](openspec/changes/extract-salute-client/tasks.md)

## Локальная проверка

Для разработки используем Python 3.13 и uv. Нижняя граница Python 3.11
запланирована для совместимости с потребителями. Для OpenSpec нужны Node.js
и npm. Запускайте команды из корня проекта.

```bash
uv sync --locked --python 3.13
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
./scripts/openspec.sh status --change extract-salute-client
./scripts/openspec.sh validate --all --strict
```

Во время работы отмечайте в `tasks.md` только проверенные задачи. После
переноса и проверки совместимости архивируйте изменение через OpenSpec.
