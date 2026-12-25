"""Клиент debug-CLI колонки (:4242) — инвентарь Zigbee и Matter.

ВАЖНО: CLI есть только у моделей с локальным Zigbee-координатором
(SberBoom R2). На остальных порт закрыт → probe вернёт None, сенсор не
создаётся. CLI даёт ТОЛЬКО инвентарь/топологию (read-only): состояние
устройств (on/off) и управление он не отдаёт — это идёт через облако Sber.

Протокол текстовый: команда + LF, ответ — ASCII-таблица `zigbee list`.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from dataclasses import dataclass

_LOGGER = logging.getLogger(__name__)

DEFAULT_CLI_PORT = 4242
_CONNECT_TIMEOUT = 4.0
_READ_TIMEOUT = 3.0


@dataclass(frozen=True)
class ZigbeeDevice:
    ieee: str
    nwk: str
    state: str
    manufacturer: str
    model: str
    power_source: str
    rssi: int | None


def parse_zigbee_list(text: str) -> list[ZigbeeDevice]:
    """ASCII-таблица `zigbee list` → список устройств.

    Заголовок: | # | IEEE Address | NWK | XID | State | Manufacturer name |
    Model ID | Pwr src | OTA perm. | App | Has OTA | RSSI |
    Строки-разделители (|---|) и пустые пропускаем.
    """
    devices: list[ZigbeeDevice] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|") or set(line) <= {"|", "-", " "}:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 12 or cells[0] in ("#", ""):
            continue  # заголовок или битая строка
        try:
            rssi = int(cells[11])
        except (ValueError, IndexError):
            rssi = None
        devices.append(
            ZigbeeDevice(
                ieee=cells[1],
                nwk=cells[2],
                state=cells[4],
                manufacturer=cells[5],
                model=cells[6],
                power_source=cells[7],
                rssi=rssi,
            )
        )
    return devices


@dataclass(frozen=True)
class MatterDevice:
    node_id: str
    serial: str
    model: str
    rssi: int | None
    xid: str = ""


def _is_node_id(s: str) -> bool:
    """NodeId — 16-значный hex. Отсекает заголовок 'NodeId' и разделители '---'."""
    return len(s) >= 8 and all(c in "0123456789abcdefABCDEF" for c in s)


def parse_matter_list(text: str) -> list[MatterDevice]:
    """ASCII-таблица `matter list` → список Matter-устройств.

    Заголовок: | NodeId | XID | Serial number | Model ID | Can report RSSI | RSSI |
    Строка данных распознаётся по NodeId (hex) в первой колонке — заголовок
    ('NodeId') и разделители ('|---|') отсекаются автоматически. Пустой
    список ('...is empty') → [].
    """
    devices: list[MatterDevice] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 4 or not _is_node_id(cells[0]):
            continue  # заголовок / разделитель / битая строка
        try:
            rssi = int(cells[5])
        except (ValueError, IndexError):
            rssi = None
        devices.append(
            MatterDevice(
                node_id=cells[0],
                xid=cells[1],
                serial=cells[2],
                model=cells[3],
                rssi=rssi,
            )
        )
    return devices


class HubClient:
    """Одноразовые соединения к debug-CLI :4242 (per-poll).

    Обслуживает и Zigbee, и Matter — общий текстовый CLI на одном порту.
    """

    def __init__(self, host: str, port: int = DEFAULT_CLI_PORT) -> None:
        self._host = host
        self._port = port

    async def _run(self, command: str) -> str | None:
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port), _CONNECT_TIMEOUT
            )
        except (OSError, TimeoutError) as exc:
            _LOGGER.debug("Hub connection failed: %s", type(exc).__name__)
            return None
        try:
            # проглотить приветствие «CLI connection established»
            async with asyncio.timeout(2 * _READ_TIMEOUT):
                await self._drain(reader, 0.6)
                writer.write((command + "\n").encode())
                await writer.drain()
                return (await self._drain(reader, _READ_TIMEOUT)).decode("utf-8", "ignore")
        except (OSError, TimeoutError) as exc:
            _LOGGER.debug("Hub read failed: %s", type(exc).__name__)
            return None
        finally:
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()

    @staticmethod
    async def _drain(
        reader: asyncio.StreamReader, timeout: float, idle_timeout: float = 0.3
    ) -> bytes:
        """Читать до тишины: первый чанк ждём до `timeout`, продолжение —
        до `idle_timeout` паузы.

        CLI не шлёт EOF/терминатор — конец вывода определяется паузой. Без
        короткого idle-таймаута каждая команда сжигала бы полный `timeout`
        после последнего чанка (~3.6 c на CLI-опрос внутри цикла координатора).
        """
        buf = b""
        try:
            buf += await asyncio.wait_for(reader.read(4096), timeout)
            while buf:
                chunk = await asyncio.wait_for(reader.read(4096), idle_timeout)
                if not chunk:
                    break
                if len(buf) + len(chunk) > 1024 * 1024:
                    raise OSError("Hub response too long")
                buf += chunk
        except TimeoutError:
            pass
        return buf

    async def async_probe(self) -> bool:
        """Check Zigbee support independently of Matter."""
        reply = await self._run("zigbee version")
        return _valid_response(reply) and "version" in (reply or "").casefold()

    async def async_list_devices(self) -> list[ZigbeeDevice] | None:
        """Return the Zigbee inventory, or None when no reliable response arrived."""
        text = await self._run("zigbee list")
        if not text or not _valid_response(text):
            return None
        devices = parse_zigbee_list(text)
        if devices or _empty_inventory(text, "ieee address"):
            return devices
        return None

    async def async_matter_probe(self) -> bool:
        """A valid table or an explicit empty reply confirms Matter support."""
        return await self.async_matter_list() is not None

    async def async_matter_list(self) -> tuple[list[MatterDevice], str] | None:
        """Read the Matter inventory and preserve the original table for callers."""
        text = await self._run("matter list")
        if not text or not _valid_response(text):
            return None
        devices = parse_matter_list(text)
        if devices or _empty_inventory(text, "nodeid"):
            return devices, text.strip()
        return None


def _valid_response(text: str | None) -> bool:
    if not text or not text.strip():
        return False
    lowered = text.casefold()
    return not any(
        word in lowered for word in ("not found", "valid commands", "unknown command", "error:")
    )


def _empty_inventory(text: str, column: str) -> bool:
    """Distinguish a real empty inventory from a timeout or unknown response."""
    lowered = text.casefold()
    if "list is empty" in lowered or "list empty" in lowered:
        return True
    rows = [
        line for line in lowered.splitlines() if line.strip().startswith("|") and line.strip("| -")
    ]
    return len(rows) == 1 and column in rows[0] and "model id" in rows[0]
