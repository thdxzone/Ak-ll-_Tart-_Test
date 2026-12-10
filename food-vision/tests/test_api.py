import sqlite3
import uuid

import pytest
from conftest import recognize, png
from app.main import LIMIT


def test_contract_and_privacy(client, caplog, tmp_path):
    caplog.set_level("INFO", logger="food_vision")
    response = recognize(client, data={"hint": "özel program metni"}).json()
    uuid.UUID(response["request_id"])
    assert set(response) == {"request_id", "model", "items", "unknown_regions", "is_food", "warnings"}
    item, = response["items"]
    assert set(item) == {"box", "unit", "quantity", "alternatives", "label_key", "name", "confidence"}
    assert item["label_key"] == "mercimek corbasi" and item["name"] == "Mercimek çorbası"
    assert item["quantity"] == 1 and item["box"] == [0, 0, 43, 27]
    assert [a["label_key"] for a in item["alternatives"]] == ["ezogelin corbasi", "yayla corbasi"]
    assert response["is_food"] and response["unknown_regions"] == 0
    assert "private.png" not in caplog.text and "özel program" not in caplog.text
    assert b"private.png" not in (tmp_path / "feedback.db").read_bytes()


def test_non_food(client):
    result = recognize(client, 0, data={"hint": "mercimek çorbası"}).json()
    assert (result["is_food"], result["items"], result["unknown_regions"]) == (False, [], 0)


def test_uncertain(client):
    result = recognize(client, 100, data={"hint": "mercimek çorbası"}).json()
    assert (result["is_food"], result["items"], result["unknown_regions"]) == (True, [], 1)


@pytest.mark.parametrize(("data","mime","code"), [
    (b"x" * (LIMIT+1), "image/jpeg", 413), (b"x" * (LIMIT+70000), "image/jpeg", 413),
    (b"not a picture", "image/png", 415), (png(), "image/jpeg", 415),
    (b"GIF89a", "image/gif", 415), (png()[:33], "image/png", 415)])
def test_reject(client, data, mime, code):
    res = client.post("/v1/recognize", files={"image": ("private", data, mime)})
    assert res.status_code == code and "private" not in res.text


def test_feedback(client, tmp_path):
    rid = recognize(client).json()["request_id"]
    feedback = dict(request_id=rid, label_key_true="yayla corbasi", quantity=1.5, unit="kase")
    for _ in range(2):
        assert client.post("/v1/feedback", json=feedback).status_code == 200
    assert client.post("/v1/feedback", json={**feedback, "quantity": 0}).status_code == 422
    assert client.post("/v1/feedback", json={**feedback, "unit": "kalori"}).status_code == 422
    assert client.post("/v1/feedback", json={**feedback, "label_key_true": "x"}).status_code == 422
    assert client.post("/v1/feedback", json={**feedback, "request_id": str(uuid.uuid4())}).status_code == 404
    with sqlite3.connect(tmp_path / "feedback.db") as db:
        assert db.execute("SELECT * FROM feedback").fetchall() == [(rid, "yayla corbasi")]


def test_routes(client):
    assert client.get("/healthz").status_code == 200
    labels = client.get("/v1/labels").json()
    assert len(labels) == 100 and len({x["label_key"] for x in labels}) == 100
    assert all(x["label_key"].isascii() for x in labels)
    assert client.post("/v1/recognize", files={"other": ("x", png(), "image/png")}).status_code == 422
