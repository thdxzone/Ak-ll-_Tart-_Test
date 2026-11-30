import asyncio
import random
from collections.abc import AsyncIterator
from dataclasses import dataclass

from akilli_tarti.domain.units import WeightUnit
from akilli_tarti.scale.packet import build_attributes, build_packet
from akilli_tarti.scale.source import Advertisement

_INITIAL_DELAY_SECONDS = 3.0
_PACKET_GAP_SECONDS = 0.4
_LOCKED_REPEATS = 4


@dataclass(frozen=True)
class FakePersona:
    weight_kg: float
    resistance_ohm: int


_PERSONAS = (
    FakePersona(78.4, 480),
    FakePersona(61.2, 560),
    FakePersona(92.7, 430),
)


class FakeScaleSource:
    """Tartı yokken gerçekçi paket dizileri üretir: yükselen kilitsiz paketler, ardından kilitli paket."""

    name = "fake"

    def __init__(
        self,
        mac: str,
        interval_seconds: float,
        rng: random.Random | None = None,
        packet_gap_seconds: float = _PACKET_GAP_SECONDS,
    ) -> None:
        self._mac = mac
        self._interval_seconds = interval_seconds
        self._packet_gap_seconds = packet_gap_seconds
        self._rng = rng or random.Random()
        self._sequence_no = self._rng.randrange(256)

    async def advertisements(self) -> AsyncIterator[Advertisement]:
        await asyncio.sleep(_INITIAL_DELAY_SECONDS)
        while True:
            for raw in self.next_measurement():
                yield Advertisement(raw=raw, rssi=self._rng.randint(-85, -50))
                await asyncio.sleep(self._packet_gap_seconds)
            await asyncio.sleep(self._interval_seconds)

    def next_measurement(self) -> list[bytes]:
        persona = self._rng.choice(_PERSONAS)
        final_kg = round(persona.weight_kg + self._rng.uniform(-0.8, 0.8), 1)
        resistance = persona.resistance_ohm + self._rng.randint(-25, 25)
        settling = [self._unlocked(final_kg * fraction) for fraction in self._settling_fractions()]
        locked = self._locked(final_kg, resistance)
        return settling + [locked] * _LOCKED_REPEATS

    def _settling_fractions(self) -> list[float]:
        steps = self._rng.randint(4, 7)
        rising = [(step / steps) ** 0.5 for step in range(1, steps + 1)]
        wobble = [1 + self._rng.uniform(-0.006, 0.006) for _ in range(self._rng.randint(2, 4))]
        return rising + wobble

    def _unlocked(self, weight_kg: float) -> bytes:
        return self._encode(weight_kg, resistance_ohm=0, locked=False)

    def _locked(self, weight_kg: float, resistance_ohm: int) -> bytes:
        return self._encode(weight_kg, resistance_ohm=resistance_ohm, locked=True)

    def _encode(self, weight_kg: float, resistance_ohm: int, locked: bool) -> bytes:
        self._sequence_no = (self._sequence_no + 1) % 256
        attributes = build_attributes(locked=locked, unit=WeightUnit.KG, fat_scale=True)
        return build_packet(
            sequence_no=self._sequence_no,
            raw_weight=round(weight_kg * 10),
            resistance_ohm=resistance_ohm,
            attributes=attributes,
            mac=self._mac,
        )
