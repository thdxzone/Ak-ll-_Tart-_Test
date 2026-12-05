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
PIN = "1234"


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


def make_app(tmp_path: Path, source: object | None = None, db_name: str = "test.db"):  # noqa: ANN201
    config = Settings(database_url=f"sqlite:///{tmp_path / db_name}", secret_key="test-secret", _env_file=None)
    return create_app(config, source=source or SilentScaleSource())


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(make_app(tmp_path)) as test_client:
        register(test_client, "Ben", weight_kg=80)
        yield test_client


def register(client: TestClient, name: str, weight_kg: float = 70, **extra: object) -> dict:
    payload = {
        "name": name,
        "pin": PIN,
        "birth_date": "1990-01-01",
        "weight_kg": weight_kg,
        "height_cm": 178,
        "gender": "male",
        **extra,
    }
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def active_profile(client: TestClient) -> dict:
    return next(p for p in client.get("/api/profiles").json() if p["is_active"])


def create_profile(client: TestClient, nickname: str) -> dict:
    response = client.post(
        "/api/profiles",
        json={"nickname": nickname, "full_name": nickname, "birth_date": "1960-01-01", "color": "#2f6fe4", "icon": "👤"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def account_id(client: TestClient) -> int:
    return client.get("/api/auth/me").json()["account_id"]


def ingest(client: TestClient, advertisement: Advertisement) -> None:
    client.app.state.container.ingest.handle(advertisement, account_id(client))


def scale_measurements(client: TestClient, **params: object) -> list[dict]:
    return [m for m in client.get("/api/measurements", params=params).json() if m["scale_mac"] == MAC]


def test_registration_creates_profile_with_first_weight(client: TestClient) -> None:
    profile = active_profile(client)

    assert profile["nickname"] == "Ben"
    assert profile["last_weight_kg"] == 80
    assert profile["measurement_count"] == 1


def test_api_requires_login(tmp_path: Path) -> None:
    with TestClient(make_app(tmp_path)) as anonymous:
        assert anonymous.get("/api/profiles").status_code == 401
        assert anonymous.get("/panel", follow_redirects=False).status_code == 303


def test_login_logout_and_wrong_pin(client: TestClient) -> None:
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401

    assert client.post("/api/auth/login", json={"name": "ben", "pin": "9999"}).status_code == 401
    response = client.post("/api/auth/login", json={"name": " BEN ", "pin": PIN})

    assert response.status_code == 200
    assert client.get("/api/auth/me").json()["display_name"] == "Ben"


def test_repeated_wrong_pin_locks_login(client: TestClient) -> None:
    client.post("/api/auth/logout")
    for _ in range(5):
        client.post("/api/auth/login", json={"name": "Ben", "pin": "0000"})

    assert client.post("/api/auth/login", json={"name": "Ben", "pin": PIN}).status_code == 429


def test_duplicate_name_is_rejected(client: TestClient) -> None:
    client.post("/api/auth/logout")
    response = client.post(
        "/api/auth/register",
        json={"name": "ben", "pin": "5678", "birth_date": "1990-01-01", "weight_kg": 60},
    )
    assert response.status_code == 409


def test_accounts_cannot_see_each_other(tmp_path: Path) -> None:
    with TestClient(make_app(tmp_path)) as first, TestClient(first.app) as second:
        register(first, "Ayşe")
        register(second, "Mehmet", height_cm=None, gender=None)
        ayse_profile = active_profile(first)

        assert [p["nickname"] for p in second.get("/api/profiles").json()] == ["Mehmet"]
        assert second.get(f"/api/analytics/{ayse_profile['id']}").status_code == 404
        assert second.get("/api/measurements", params={"profile_id": ayse_profile["id"]}).json() == []
        assert active_profile(second)["bmi"] is None


def test_locked_measurement_is_saved_once_and_assigned_to_active(client: TestClient) -> None:
    profile = active_profile(client)

    for _ in range(4):
        ingest(client, locked_packet(sequence_no=10, weight_kg=78.4))

    measurements = scale_measurements(client, profile_id=profile["id"])
    assert len(measurements) == 1
    assert measurements[0]["weight_kg"] == 78.4
    assert measurements[0]["bmi"] == 24.7
    assert measurements[0]["body_fat_percent"] is not None
    assert measurements[0]["skeletal_muscle_kg"] is not None
    assert measurements[0]["bmr_kcal"] is not None


def test_smart_suggestion_when_weight_matches_other_profile(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    me = active_profile(client)
    dad = create_profile(client, "Babam")
    ingest(client, locked_packet(sequence_no=1, weight_kg=95))
    first_id = scale_measurements(client)[0]["id"]
    client.patch(f"/api/measurements/{first_id}", json={"profile_id": dad["id"]})

    events: list[tuple[str, dict]] = []
    bus = client.app.state.container.bus
    original_publish = bus.publish

    def capture(account: int, kind: str, data: dict) -> None:
        events.append((kind, data))
        original_publish(account, kind, data)

    monkeypatch.setattr(bus, "publish", capture)
    ingest(client, locked_packet(sequence_no=2, weight_kg=94.2))

    saved = next(data for kind, data in events if kind == "measurement_saved")
    assert saved["assigned_profile"]["id"] == me["id"]
    assert saved["suggested_profile"]["id"] == dad["id"]


def test_mac_filter_ignores_other_scales(client: TestClient) -> None:
    client.patch("/api/settings", json={"mac_filter": ["11:22:33:44:55:66"]})

    ingest(client, locked_packet(sequence_no=1, weight_kg=70))

    assert scale_measurements(client) == []
    assert client.get("/api/scales/seen").json()[0]["is_filtered_out"] is True


def test_invalid_mac_filter_is_rejected(client: TestClient) -> None:
    assert client.patch("/api/settings", json={"mac_filter": ["nope"]}).status_code == 422


def test_profile_delete_keeps_measurements_unassigned(client: TestClient) -> None:
    profile = active_profile(client)

    assert client.delete(f"/api/profiles/{profile['id']}").status_code == 204

    unassigned = client.get("/api/measurements", params={"unassigned": True}).json()
    assert len(unassigned) == 1
    assert client.get("/api/settings").json()["settings"]["active_profile_id"] is None


def test_move_tag_and_filter_measurement(client: TestClient) -> None:
    me = active_profile(client)
    dad = create_profile(client, "Babam")
    ingest(client, locked_packet(sequence_no=1, weight_kg=90))
    measurement_id = scale_measurements(client)[0]["id"]

    response = client.patch(
        f"/api/measurements/{measurement_id}",
        json={"profile_id": dad["id"], "tags": ["sabah aç karnına"], "note": "kontrol"},
    )

    assert response.status_code == 200
    assert scale_measurements(client, profile_id=me["id"]) == []
    tagged = client.get(
        "/api/measurements", params={"profile_id": dad["id"], "tags": ["sabah aç karnına"]}
    ).json()
    assert [m["note"] for m in tagged] == ["kontrol"]
    assert client.get("/api/tags").json() == ["sabah aç karnına"]


def test_goal_dashboard_and_exports(client: TestClient) -> None:
    profile = active_profile(client)
    goal = client.put(
        f"/api/profiles/{profile['id']}/goal", json={"direction": "lose", "target_kg": 75}
    ).json()["goal"]
    assert goal["start_kg"] == 80
    assert goal["status"] == "in_progress"

    dashboard = client.get(f"/api/analytics/{profile['id']}").json()
    assert dashboard["summary"]["current_kg"] == 80
    assert len(dashboard["monthly_averages"]) == 1

    csv_response = client.get(f"/api/export/{profile['id']}.csv")
    assert csv_response.status_code == 200
    assert "Ağırlık (kg)" in csv_response.content.decode("utf-8-sig")
    assert client.get(f"/api/export/{profile['id']}.xlsx").content[:2] == b"PK"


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
    with TestClient(make_app(tmp_path, source)) as test_client:
        register(test_client, "Ben")
        assert scale_measurements(test_client) == []

        assert test_client.post("/api/scan/start").status_code == 200
        deadline = time.monotonic() + 5
        while not scale_measurements(test_client) and time.monotonic() < deadline:
            time.sleep(0.05)

        assert [m["weight_kg"] for m in scale_measurements(test_client)] == [68.4]
        assert test_client.app.state.container.ingest.is_scanning is False
        assert source.sessions == 1


def test_second_account_cannot_start_scan_while_busy(tmp_path: Path) -> None:
    with TestClient(make_app(tmp_path)) as first, TestClient(first.app) as second:
        register(first, "Ayşe")
        register(second, "Mehmet")

        assert first.post("/api/scan/start").status_code == 200
        assert second.post("/api/scan/start").status_code == 409
        first.post("/api/scan/stop")


def make_remote_app(tmp_path: Path):  # noqa: ANN201
    config = Settings(
        database_url=f"sqlite:///{tmp_path / 'remote.db'}",
        secret_key="test-secret",
        scale_source="remote",
        gateway_token="gizli-anahtar",
        _env_file=None,
    )
    return create_app(config)


def gateway_post(client: TestClient, advertisement: Advertisement, token: str = "gizli-anahtar"):  # noqa: ANN201
    return client.post(
        "/api/gateway/packets",
        json={"packets": [{"raw_hex": advertisement.raw.hex(), "rssi": advertisement.rssi}]},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_gateway_rejects_wrong_token(tmp_path: Path) -> None:
    with TestClient(make_remote_app(tmp_path)) as client:
        assert gateway_post(client, locked_packet(1, 70), token="yanlis").status_code == 401


def test_gateway_packets_ignored_without_scan_session(tmp_path: Path) -> None:
    with TestClient(make_remote_app(tmp_path)) as client:
        register(client, "Ben")
        response = gateway_post(client, locked_packet(1, 70))

        assert response.json() == {"accepted": 0, "scanning": False}
        assert scale_measurements(client) == []


def test_gateway_packets_recorded_during_scan_session(tmp_path: Path) -> None:
    with TestClient(make_remote_app(tmp_path)) as client:
        register(client, "Ben")
        client.post("/api/scan/start")
        time.sleep(0.1)

        for _ in range(3):
            assert gateway_post(client, locked_packet(7, 71.2)).json()["scanning"] in (True, False)
        deadline = time.monotonic() + 5
        while not scale_measurements(client) and time.monotonic() < deadline:
            time.sleep(0.05)

        assert [m["weight_kg"] for m in scale_measurements(client)] == [71.2]


def test_gateway_disabled_when_source_is_not_remote(client: TestClient) -> None:
    assert gateway_post(client, locked_packet(1, 70)).status_code == 404


def phone_reading(client: TestClient, advertisement: Advertisement, **extra: object):  # noqa: ANN201
    return client.post("/api/scales/readings", json={"raw_hex": advertisement.raw.hex(), **extra})


def test_login_returns_token_usable_without_cookies(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    with TestClient(app) as web, TestClient(app) as phone:
        token = web.post(
            "/api/auth/register",
            json={"name": "Ben", "pin": PIN, "birth_date": "1990-01-01", "weight_kg": 70},
        ).json()["token"]

        assert phone.get("/api/profiles").status_code == 401
        response = phone.get("/api/profiles", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        assert phone.get("/api/profiles", headers={"Authorization": "Bearer sahte"}).status_code == 401


def test_phone_reading_requires_paired_scale(client: TestClient) -> None:
    response = phone_reading(client, locked_packet(3, 72.5))

    assert response.status_code == 403
    assert scale_measurements(client) == []


def test_paired_scale_reading_is_recorded_once(client: TestClient) -> None:
    assert client.post("/api/scales/paired", json={"mac": MAC.lower(), "name": "Banyo"}).status_code == 201
    assert [s["mac"] for s in client.get("/api/scales/paired").json()] == [MAC]

    first = phone_reading(client, locked_packet(3, 72.5)).json()
    repeat = phone_reading(client, locked_packet(3, 72.5)).json()

    assert first["duplicate"] is False
    assert first["measurement"]["assigned_profile"]["nickname"] == "Ben"
    assert repeat["duplicate"] is True
    assert [m["weight_kg"] for m in scale_measurements(client)] == [72.5]


def test_phone_reading_rejects_unlocked_and_future_packets(client: TestClient) -> None:
    client.post("/api/scales/paired", json={"mac": MAC})
    unlocked = build_packet(
        sequence_no=1, raw_weight=700, resistance_ohm=0, attributes=build_attributes(locked=False), mac=MAC
    )

    assert phone_reading(client, Advertisement(unlocked, None)).status_code == 422
    assert phone_reading(client, locked_packet(4, 70), measured_at="2099-01-01T00:00:00Z").status_code == 422


def test_offline_reading_keeps_phone_timestamp(client: TestClient) -> None:
    client.post("/api/scales/paired", json={"mac": MAC})

    phone_reading(client, locked_packet(5, 69.9), measured_at="2026-01-10T07:30:00")

    assert scale_measurements(client)[0]["measured_at"].startswith("2026-01-10T07:30")


def test_unpair_and_invalid_mac(client: TestClient) -> None:
    client.post("/api/scales/paired", json={"mac": MAC})

    assert client.post("/api/scales/paired", json={"mac": "yanlis"}).status_code == 422
    assert client.delete(f"/api/scales/paired/{MAC}").status_code == 204
    assert client.delete("/api/scales/paired/yanlis").status_code == 404
    assert client.get("/api/scales/paired").json() == []
