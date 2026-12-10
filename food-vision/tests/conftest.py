import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.domain import Prediction
from app.engine import Engine
from app.main import create_app


class Stub:
    model_id = "test@v1"

    def predict(self, image):
        red = image.getpixel((0, 0))[0]
        if red == 0:
            return Prediction(0.1, {})
        top = 0.24 if red == 100 else 0.87
        return Prediction(0.96, {"mercimek corbasi": top, "ezogelin corbasi": 0.08,
                                 "yayla corbasi": 0.04})


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("FEEDBACK_DB", str(tmp_path / "feedback.db"))
    monkeypatch.setenv("MIN_CONFIDENCE", "0.25")
    with TestClient(create_app(lambda labels: Engine(labels, Stub()))) as client:
        yield client


def png(red=230):
    stream = io.BytesIO()
    Image.new("RGB", (43, 27), (red, 16, 210)).save(stream, "PNG")
    return stream.getvalue()


def recognize(client, red=230, **kwargs):
    return client.post("/v1/recognize", files={"image": ("private.png", png(red), "image/png")}, **kwargs)
