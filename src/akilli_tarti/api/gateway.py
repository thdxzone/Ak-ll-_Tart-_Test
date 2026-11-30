import hmac
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from akilli_tarti.api.deps import ContainerDep
from akilli_tarti.scale.source import Advertisement

router = APIRouter(prefix="/api/gateway", tags=["köprü"])


class GatewayPacket(BaseModel):
    raw_hex: str = Field(pattern=r"^[0-9a-fA-F]{2,64}$")
    rssi: int | None = None


class GatewayBatch(BaseModel):
    packets: list[GatewayPacket] = Field(min_length=1, max_length=100)


@router.post("/packets")
async def receive_packets(
    batch: GatewayBatch,
    container: ContainerDep,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, int | bool]:
    remote = container.remote_source
    token = container.config.gateway_token
    if remote is None or not token:
        raise HTTPException(404, "Köprü modu kapalı (SCALE_SOURCE=remote ve GATEWAY_TOKEN gerekli)")
    if not authorization or not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Köprü anahtarı geçersiz")
    if not container.ingest.is_scanning:
        return {"accepted": 0, "scanning": False}
    accepted = sum(
        remote.submit(Advertisement(bytes.fromhex(packet.raw_hex), packet.rssi)) for packet in batch.packets
    )
    return {"accepted": accepted, "scanning": True}
