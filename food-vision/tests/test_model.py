import os
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from conftest import recognize


def test_local_model_without_network(monkeypatch, tmp_path):
    if not Path(os.getenv("MODEL_DIR", "models/siglip2"), "model.safetensors").exists():
        pytest.skip("Yerel model ağırlıkları kurulu değil.")

    def offline(*args):
        raise AssertionError("Çıkarım sırasında dış bağlantı denendi.")

    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setenv("DEVICE", "cpu")
    monkeypatch.setenv("STAGE", "1")
    monkeypatch.setenv("FEEDBACK_DB", str(tmp_path / "check.db"))
    with TestClient(create_app()) as client:
        result = recognize(client, 0).json()
        assert result["is_food"] is False and result["items"] == []
