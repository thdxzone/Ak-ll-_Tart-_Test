import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from typing import Any, Literal

from bleak import BleakScanner
from bleak.assigned_numbers import AdvertisementDataType
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData

from akilli_tarti.scale.packet import PROTOCOL_VERSION, join_manufacturer_data, looks_like_scale_packet
from akilli_tarti.scale.source import Advertisement

logger = logging.getLogger(__name__)

_QUEUE_SIZE = 256


class BleScaleSource:
    """bleak ile yayın paketlerini dinler; cihaza bağlanmaz, eşleştirme yapmaz."""

    name = "ble"

    def __init__(self, scanning_mode: Literal["active", "passive"]) -> None:
        self._scanning_mode = scanning_mode

    async def advertisements(self) -> AsyncIterator[Advertisement]:
        queue: asyncio.Queue[Advertisement] = asyncio.Queue(maxsize=_QUEUE_SIZE)
        previous_by_device: dict[str, set[bytes]] = {}

        def on_detection(device: BLEDevice, data: AdvertisementData) -> None:
            packets = {
                raw
                for company_id, payload in data.manufacturer_data.items()
                if looks_like_scale_packet(raw := join_manufacturer_data(company_id, payload))
            }
            # BlueZ önceki yayınların manufacturer verisini biriktirir; yalnızca yenileri ilet.
            new_packets = packets - previous_by_device.get(device.address, set())
            previous_by_device[device.address] = packets
            for raw in new_packets:
                if queue.full():
                    logger.warning("BLE kuyruğu dolu, paket atlandı")
                    continue
                queue.put_nowait(Advertisement(raw=raw, rssi=data.rssi))

        async with BleakScanner(detection_callback=on_detection, **self._scanner_options()):
            logger.info("BLE taraması başladı (%s)", self._scanning_mode)
            while True:
                yield await queue.get()

    def _scanner_options(self) -> dict[str, Any]:
        if self._scanning_mode == "passive" and sys.platform.startswith("linux"):
            return {"scanning_mode": "passive", "bluez": {"or_patterns": _bluez_scale_patterns()}}
        return {"scanning_mode": self._scanning_mode}


def _bluez_scale_patterns() -> list[tuple[int, AdvertisementDataType, bytes]]:
    return [(0, AdvertisementDataType.MANUFACTURER_SPECIFIC_DATA, bytes([PROTOCOL_VERSION]))]
