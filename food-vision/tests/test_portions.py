from uuid import uuid4

from PIL import Image, ImageDraw
from pydantic import ValidationError
import pytest
import torch

from app.domain import Item, load_labels
from app.portions import Calibration, PortionEngine, measure
from conftest import Stub
from test_multiple import Detector


def calibration(**kwargs):
    values = dict(diameter_cm=20, rim_rgb=(0, 0, 190), surface_rgb=(255, 255, 255),
                  rim_tolerance=15, surface_tolerance=25,
                  foods={"mercimek corbasi": {"thickness_cm": 2, "density_g_ml": 1}})
    return Calibration.model_validate({**values, **kwargs})


def plate():
    image = Image.new("RGB", (240, 240), (90,90,90))
    draw = ImageDraw.Draw(image)
    draw.ellipse((20,20,220,220), fill="white", outline=(0,0,190), width=5)
    draw.rectangle((90,90,139,139), fill="brown")
    item = Item(label_key="mercimek corbasi", name="Mercimek çorbası", confidence=0.9,
                alternatives=[], unit="tabak", quantity=1, box=(87,87,143,143))
    return image, item


@pytest.mark.parametrize("device", ["cpu", pytest.param("cuda", marks=pytest.mark.skipif(
    not torch.cuda.is_available(), reason="CUDA aygıtı yok."))])
def test_area_to_mass(device):
    image, item = plate()
    measure(image, [item], calibration(), device)
    assert item.unit == "g" and item.quantity == pytest.approx(50, abs=1)


def test_area_to_serving_and_partial_plate():
    image, item = plate()
    profile = calibration(foods={item.label_key: {"thickness_cm":2, "portion_ml":100, "unit":"kase"}})
    measure(image, [item], profile, "cpu")
    assert item.unit == "kase" and item.quantity == pytest.approx(0.5, abs=0.02)
    image, item = plate()
    warnings = measure(image.crop((0,0,130,230)), [item], profile, "cpu")
    assert warnings and item.quantity == 1 and item.unit == "tabak"


def test_no_calibration_and_veto(monkeypatch):
    monkeypatch.delenv("CALIBRATION_FILE", raising=False)
    monkeypatch.setenv("USE_VLM","false")
    engine = PortionEngine(load_labels(), Stub(), Detector(), "cpu")
    image = Image.new("RGB", (40,30), "red")
    result = engine.analyze(image, "", uuid4())
    assert engine.judge is None and result.warnings and len(result.items) == 2

    class Judge:
        def accept(self, image, key):
            return False

    engine.judge = Judge()
    result = engine.analyze(image, "", uuid4())
    assert result.items == [] and result.unknown_regions == 2 and result.is_food


def test_invalid_profile():
    with pytest.raises(ValidationError):
        calibration(foods={"salata": {"thickness_cm": 1, "unit": "g"}})


def test_plain_rim_without_color_marker():
    image, item = plate()
    measure(image, [item], calibration(rim_rgb=None), "cpu")
    assert item.unit == "g" and item.quantity == pytest.approx(50, abs=2)
