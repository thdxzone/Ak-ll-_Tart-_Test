import asyncio
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from akilli_tarti.config import Settings
from akilli_tarti.main import create_app
from akilli_tarti.scale.packet import build_attributes, build_packet
from akilli_tarti.scale.source import Advertisement

MAC = "C8:47:8C:00:00:01"


class ScriptedScaleSource:
    """Başlatılınca önce kilitsiz, sonra tekrar eden kilitli paket gönderir."""

    name = "scripted"

    def __init__(self, packets: list[Advertisement]) -> None:
        self.packets = packets
        self.sessions = 0

    async def advertisements(self) -> AsyncIterator[Advertisement]:
        self.sessions += 1
        for packet in self.packets:
            yield packet
        await asyncio.Event().wait()


class SilentScaleSource:
    name = "test"

    async def advertisements(self) -> AsyncIterator[Advertisement]:
        await asyncio.Event().wait()
        yield Advertisement(b"", None)


def locked_packet(sequence_no: int, weight_kg: float, resistance_ohm: int = 480) -> Advertisement:
    raw = build_packet(
        sequence_no=sequence_no,
        raw_weight=round(weight_kg * 10),
        resistance_ohm=resistance_ohm,
        attributes=build_attributes(locked=True, fat_scale=True),
        mac=MAC,
    )
    return Advertisement(raw, -60)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    config = Settings(database_url=f"sqlite:///{tmp_path / 'test.db'}", _env_file=None)
    app = create_app(config, source=SilentScaleSource())
    with TestClient(app) as test_client:
        yield test_client


def create_profile(client: TestClient, nickname: str) -> dict:
    response = client.post(
        "/api/profiles",
        json={
            "nickname": nickname,
            "full_name": "Test Kişi",
            "gender": "male",
            "birth_date": "1990-01-01",
            "height_cm": 178,
            "color": "#2f6fe4",
            "icon": "👤",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def ingest(client: TestClient, advertisement: Advertisement) -> None:
    client.app.state.container.ingest.handle(advertisement)


def test_locked_measurement_is_saved_once_and_assigned_to_active(client: TestClient) -> None:
    profile = create_profile(client, "Ben")
    assert profile["is_active"] is True

    for _ in range(4):
        ingest(client, locked_packet(sequence_no=10, weight_kg=78.4))

    measurements = client.get("/api/measurements", params={"profile_id": profile["id"]}).json()
    assert len(measurements) == 1
    assert measurements[0]["weight_kg"] == 78.4
    assert measurements[0]["bmi"] == 24.7
    assert measurements[0]["body_fat_percent"] is not None


def test_smart_suggestion_when_weight_matches_other_profile(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    me = create_profile(client, "Ben")
    dad = create_profile(client, "Babam")
    ingest(client, locked_packet(sequence_no=1, weight_kg=90))
    first_id = client.get("/api/measurements").json()[0]["id"]
    client.patch(f"/api/measurements/{first_id}", json={"profile_id": dad["id"]})

    events: list[tuple[str, dict]] = []
    bus = client.app.state.container.bus
    original_publish = bus.publish
    monkeypatch.setattr(bus, "publish", lambda kind, data: (events.append((kind, data)), original_publish(kind, data)))
    ingest(client, locked_packet(sequence_no=2, weight_kg=89.2))

    saved = next(data for kind, data in events if kind == "measurement_saved")
    assert saved["assigned_profile"]["id"] == me["id"]
    assert saved["suggested_profile"]["id"] == dad["id"]


def test_mac_filter_ignores_other_scales(client: TestClient) -> None:
    create_profile(client, "Ben")
    client.patch("/api/settings", json={"mac_filter": ["11:22:33:44:55:66"]})

    ingest(client, locked_packet(sequence_no=1, weight_kg=70))

    assert client.get("/api/measurements").json() == []
    assert client.get("/api/scales/seen").json()[0]["is_filtered_out"] is True


def test_invalid_mac_filter_is_rejected(client: TestClient) -> None:
    response = client.patch("/api/settings", json={"mac_filter": ["nope"]})

    assert response.status_code == 422


def test_profile_delete_keeps_measurements_unassigned(client: TestClient) -> None:
    profile = create_profile(client, "Ben")
    ingest(client, locked_packet(sequence_no=1, weight_kg=70))

    assert client.delete(f"/api/profiles/{profile['id']}").status_code == 204

    unassigned = client.get("/api/measurements", params={"unassigned": True}).json()
    assert len(unassigned) == 1
    assert client.get("/api/settings").json()["settings"]["active_profile_id"] is None


def test_move_tag_and_filter_measurement(client: TestClient) -> None:
    me = create_profile(client, "Ben")
    dad = create_profile(client, "Babam")
    ingest(client, locked_packet(sequence_no=1, weight_kg=90))
    measurement_id = client.get("/api/measurements").json()[0]["id"]

    response = client.patch(
        f"/api/measurements/{measurement_id}",
        json={"profile_id": dad["id"], "tags": ["sabah aç karnına"], "note": "kontrol"},
    )

    assert response.status_code == 200
    assert client.get("/api/measurements", params={"profile_id": me["id"]}).json() == []
    tagged = client.get(
        "/api/measurements", params={"profile_id": dad["id"], "tags": ["sabah aç karnına"]}
    ).json()
    assert [m["note"] for m in tagged] == ["kontrol"]


def test_goal_dashboard_and_exports(client: TestClient) -> None:
    profile = create_profile(client, "Ben")
    ingest(client, locked_packet(sequence_no=1, weight_kg=80))
    goal = client.put(
        f"/api/profiles/{profile['id']}/goal", json={"direction": "lose", "target_kg": 75}
    ).json()["goal"]
    assert goal["start_kg"] == 80
    assert goal["status"] == "in_progress"

    dashboard = client.get(f"/api/analytics/{profile['id']}").json()
    assert dashboard["summary"]["current_kg"] == 80
    assert len(dashboard["series"]) == 1

    csv_response = client.get(f"/api/export/{profile['id']}.csv")
    assert csv_response.status_code == 200
    assert "Ağırlık (kg)" in csv_response.content.decode("utf-8-sig")
    xlsx_response = client.get(f"/api/export/{profile['id']}.xlsx")
    assert xlsx_response.content[:2] == b"PK"


def test_pages_render(client: TestClient) -> None:
    for path in ("/", "/panel", "/panel/profiles", "/panel/history", "/panel/analytics", "/panel/compare",
                 "/panel/settings", "/panel/report"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert "Akıllı Tartı" in response.text


def test_scan_session_saves_first_locked_measurement_then_stops(tmp_path: Path) -> None:
    unlocked = build_packet(
        sequence_no=1, raw_weight=600, resistance_ohm=0, attributes=build_attributes(locked=False), mac=MAC
    )
    source = ScriptedScaleSource([Advertisement(unlocked, -60)] + [locked_packet(2, 68.4)] * 3)
    config = Settings(database_url=f"sqlite:///{tmp_path / 'scan.db'}", _env_file=None)
    with TestClient(create_app(config, source=source)) as test_client:
        create_profile(test_client, "Ben")
        assert test_client.get("/api/measurements").json() == []

        test_client.post("/api/scan/start")
        deadline = time.monotonic() + 5
        while not test_client.get("/api/measurements").json() and time.monotonic() < deadline:
            time.sleep(0.05)

        measurements = test_client.get("/api/measurements").json()
        assert [m["weight_kg"] for m in measurements] == [68.4]
        assert test_client.app.state.container.ingest.is_scanning is False
        assert source.sessions == 1
