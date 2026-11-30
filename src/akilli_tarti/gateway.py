"""Tartı köprüsü: bu bilgisayarın Bluetooth'u tartıyı dinler, paketleri sunucuya iletir.

Çalıştırma:
    python -m akilli_tarti.gateway

Ayarlar (.env veya ortam değişkeni):
    GATEWAY_SERVER_URL=http://10.21.41.219:8068
    GATEWAY_TOKEN=<sunucudaki GATEWAY_TOKEN ile aynı>
"""

import asyncio
import logging
from typing import Literal

import httpx
from pydantic_settings import BaseSettings, SettingsConfigDict

from akilli_tarti.scale.ble_source import BleScaleSource
from akilli_tarti.scale.packet import PacketError, parse_packet
from akilli_tarti.scale.source import Advertisement

logger = logging.getLogger("akilli_tarti.gateway")

RETRY_DELAY_SECONDS = 5.0
REQUEST_TIMEOUT_SECONDS = 5.0


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", env_prefix="GATEWAY_", extra="ignore")

    server_url: str
    token: str
    scanning_mode: Literal["active", "passive"] = "passive"


async def run(settings: GatewaySettings) -> None:
    headers = {"Authorization": f"Bearer {settings.token}"}
    async with httpx.AsyncClient(
        base_url=settings.server_url.rstrip("/"), headers=headers, timeout=REQUEST_TIMEOUT_SECONDS
    ) as client:
        await _check_server(client)
        source = BleScaleSource(settings.scanning_mode)
        while True:
            try:
                async for advertisement in source.advertisements():
                    await _forward(client, advertisement)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - Bluetooth adaptör hataları; köprü kapanmadan yeniden dener
                logger.exception("Bluetooth hatası, %s sn sonra yeniden denenecek", RETRY_DELAY_SECONDS)
                await asyncio.sleep(RETRY_DELAY_SECONDS)


async def _check_server(client: httpx.AsyncClient) -> None:
    try:
        response = await client.get("/health")
        response.raise_for_status()
        logger.info("Sunucuya ulaşıldı: %s (kaynak=%s)", client.base_url, response.json().get("source"))
    except httpx.HTTPError as error:
        logger.warning("Sunucuya şu an ulaşılamıyor (%s); paket geldikçe tekrar denenecek", error)


async def _forward(client: httpx.AsyncClient, advertisement: Advertisement) -> None:
    payload = {"packets": [{"raw_hex": advertisement.raw.hex(), "rssi": advertisement.rssi}]}
    try:
        response = await client.post("/api/gateway/packets", json=payload)
    except httpx.HTTPError as error:
        logger.warning("Paket sunucuya iletilemedi: %s", error)
        return
    if response.status_code == 401:
        logger.error("Sunucu köprü anahtarını kabul etmedi; GATEWAY_TOKEN değerlerini kontrol edin")
        return
    if response.status_code == 404:
        logger.error("Sunucuda köprü modu kapalı; sunucuda SCALE_SOURCE=remote ve GATEWAY_TOKEN tanımlayın")
        return
    if response.is_error:
        logger.warning("Sunucu hatası %s: %s", response.status_code, response.text[:200])
        return
    _log_forwarded(advertisement, response.json())


def _log_forwarded(advertisement: Advertisement, result: dict) -> None:
    try:
        packet = parse_packet(advertisement.raw)
    except PacketError:
        return
    if not result.get("scanning"):
        logger.info("Tartı %s görüldü (%s) ama açık bir ölçüm oturumu yok; telefondan 'Tartıyı başlat'a basın",
                    packet.mac, packet.weight.display())
        return
    state = "kesin" if packet.is_locked else "ölçülüyor"
    logger.info("İletildi: %s (%s)", packet.weight.display(), state)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = GatewaySettings()
    logger.info("Tartı köprüsü başlıyor → %s", settings.server_url)
    try:
        asyncio.run(run(settings))
    except KeyboardInterrupt:
        logger.info("Köprü durduruldu")


if __name__ == "__main__":
    main()
