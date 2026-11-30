import pytest

from akilli_tarti.domain.units import WeightUnit
from akilli_tarti.scale.packet import (
    PacketError,
    build_attributes,
    build_packet,
    join_manufacturer_data,
    parse_packet,
)

MAC = "C8:47:8C:12:34:56"


def make_packet(
    attributes: int, raw_weight: int, sequence_no: int = 7, resistance_ohm: int = 0
) -> bytes:
    return build_packet(
        sequence_no=sequence_no,
        raw_weight=raw_weight,
        resistance_ohm=resistance_ohm,
        attributes=attributes,
        mac=MAC,
    )


def test_kg_one_decimal_unlocked() -> None:
    packet = parse_packet(make_packet(attributes=0x00, raw_weight=0x01F4))

    assert packet.weight.value == 50.0
    assert packet.weight.unit is WeightUnit.KG
    assert packet.weight.to_kg() == 50.0
    assert packet.is_locked is False


def test_lb_unit() -> None:
    packet = parse_packet(make_packet(attributes=0x10, raw_weight=0x01F4))

    assert packet.weight.value == 50.0
    assert packet.weight.unit is WeightUnit.LB
    assert packet.weight.to_kg() == pytest.approx(22.68, abs=0.01)


def test_stone_pound_unit() -> None:
    packet = parse_packet(make_packet(attributes=0x18, raw_weight=0x0482))

    assert packet.weight.unit is WeightUnit.ST_LB
    assert packet.weight.stones_and_pounds == (4, 13.0)
    assert packet.weight.display() == "4 st 13.0 lb"
    assert packet.weight.to_kg() == pytest.approx(69 * 0.45359237)


@pytest.mark.parametrize(
    ("decimal_code", "raw_weight", "expected"),
    [(0b00, 785, 78.5), (0b01, 78, 78.0), (0b10, 7854, 78.54)],
)
def test_decimal_places(decimal_code: int, raw_weight: int, expected: float) -> None:
    attributes = build_attributes(locked=True, decimal_code=decimal_code)

    assert parse_packet(make_packet(attributes, raw_weight)).weight.value == expected


def test_jin_converts_to_half_kg() -> None:
    attributes = build_attributes(locked=True, unit=WeightUnit.JIN)

    assert parse_packet(make_packet(attributes, 1500)).weight.to_kg() == 75.0


def test_locked_fat_scale_fields() -> None:
    raw = make_packet(attributes=0b0010_0001, raw_weight=0x0310, sequence_no=0xAB, resistance_ohm=0x01E0)

    packet = parse_packet(raw)

    assert packet.is_locked is True
    assert packet.is_fat_scale is True
    assert packet.sequence_no == 0xAB
    assert packet.resistance_ohm == 480
    assert packet.mac == MAC
    assert packet.weight.value == 78.4


def test_rejoins_bleak_company_id_little_endian() -> None:
    raw = make_packet(attributes=0x01, raw_weight=0x01F4, sequence_no=0x2A)
    company_id = int.from_bytes(raw[0:2], "little")

    assert company_id == 0x2AC0
    assert join_manufacturer_data(company_id, raw[2:]) == raw


@pytest.mark.parametrize(
    "raw",
    [
        b"\xc0\x01\x01",
        bytes([0xC1]) + bytes(14),
        bytes.fromhex("c001 01f4 0000 0003 00 c8478c123456".replace(" ", "")),
    ],
    ids=["short", "wrong-version", "wrong-product"],
)
def test_rejects_invalid_frames(raw: bytes) -> None:
    with pytest.raises(PacketError):
        parse_packet(raw)


def test_rejects_unknown_decimal_code() -> None:
    with pytest.raises(PacketError):
        parse_packet(make_packet(attributes=0b0000_0110, raw_weight=500))
