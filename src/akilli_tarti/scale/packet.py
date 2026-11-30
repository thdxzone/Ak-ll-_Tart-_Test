from dataclasses import dataclass

from akilli_tarti.domain.units import WeightReading, WeightUnit

PACKET_LENGTH = 15
PROTOCOL_VERSION = 0xC0
PRODUCT_ID = 0x0002

_LOCKED_BIT = 0b0000_0001
_DECIMAL_MASK, _DECIMAL_SHIFT = 0b0000_0110, 1
_UNIT_MASK, _UNIT_SHIFT = 0b0001_1000, 3
_FAT_SCALE_BIT = 0b0010_0000

_DIVISOR_BY_DECIMAL_CODE = {0b00: 10, 0b01: 1, 0b10: 100}
_UNIT_BY_CODE = {
    0b00: WeightUnit.KG,
    0b01: WeightUnit.JIN,
    0b10: WeightUnit.LB,
    0b11: WeightUnit.ST_LB,
}
_CODE_BY_UNIT = {unit: code for code, unit in _UNIT_BY_CODE.items()}


class PacketError(ValueError):
    pass


@dataclass(frozen=True)
class ScalePacket:
    sequence_no: int
    weight: WeightReading
    resistance_ohm: int
    is_locked: bool
    is_fat_scale: bool
    mac: str


def join_manufacturer_data(company_id: int, payload: bytes) -> bytes:
    """bleak 0xFF verisinin ilk 2 baytını little-endian company_id olarak ayırır; geri birleştirir."""
    return company_id.to_bytes(2, "little") + payload


def looks_like_scale_packet(raw: bytes) -> bool:
    return len(raw) == PACKET_LENGTH and raw[0] == PROTOCOL_VERSION


def parse_packet(raw: bytes) -> ScalePacket:
    _validate_frame(raw)
    attributes = raw[8]
    return ScalePacket(
        sequence_no=raw[1],
        weight=_decode_weight(int.from_bytes(raw[2:4], "big"), attributes),
        resistance_ohm=int.from_bytes(raw[4:6], "big"),
        is_locked=bool(attributes & _LOCKED_BIT),
        is_fat_scale=bool(attributes & _FAT_SCALE_BIT),
        mac=format_mac(raw[9:15]),
    )


def format_mac(raw: bytes) -> str:
    return ":".join(f"{byte:02X}" for byte in raw)


def build_attributes(
    *, locked: bool, unit: WeightUnit = WeightUnit.KG, decimal_code: int = 0b00, fat_scale: bool = False
) -> int:
    return (
        (_LOCKED_BIT if locked else 0)
        | (decimal_code << _DECIMAL_SHIFT)
        | (_CODE_BY_UNIT[unit] << _UNIT_SHIFT)
        | (_FAT_SCALE_BIT if fat_scale else 0)
    )


def build_packet(
    *, sequence_no: int, raw_weight: int, resistance_ohm: int, attributes: int, mac: str
) -> bytes:
    return (
        bytes([PROTOCOL_VERSION, sequence_no])
        + raw_weight.to_bytes(2, "big")
        + resistance_ohm.to_bytes(2, "big")
        + PRODUCT_ID.to_bytes(2, "big")
        + bytes([attributes])
        + bytes.fromhex(mac.replace(":", ""))
    )


def _validate_frame(raw: bytes) -> None:
    if len(raw) != PACKET_LENGTH:
        raise PacketError(f"Paket uzunluğu {PACKET_LENGTH} bayt olmalı, gelen: {len(raw)}")
    if raw[0] != PROTOCOL_VERSION:
        raise PacketError(f"Bilinmeyen protokol sürümü: 0x{raw[0]:02X}")
    product_id = int.from_bytes(raw[6:8], "big")
    if product_id != PRODUCT_ID:
        raise PacketError(f"Bilinmeyen ürün ID: 0x{product_id:04X}")


def _decode_weight(raw_weight: int, attributes: int) -> WeightReading:
    unit = _UNIT_BY_CODE[(attributes & _UNIT_MASK) >> _UNIT_SHIFT]
    if unit is WeightUnit.ST_LB:
        stones, tenth_pounds = divmod(raw_weight, 256)
        return WeightReading.from_stone_pounds(stones, tenth_pounds / 10)
    decimal_code = (attributes & _DECIMAL_MASK) >> _DECIMAL_SHIFT
    divisor = _DIVISOR_BY_DECIMAL_CODE.get(decimal_code)
    if divisor is None:
        raise PacketError(f"Geçersiz ondalık kodu: {decimal_code:02b}")
    return WeightReading(raw_weight / divisor, unit)
