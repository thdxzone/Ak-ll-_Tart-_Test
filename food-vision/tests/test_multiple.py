from uuid import uuid4

from PIL import Image
from app.domain import Prediction, load_labels
from app.multiple import Ensemble, MultiEngine, distinct_regions
from conftest import Stub


class Detector:
    model_id = "test-boxes"

    def detect(self, image):
        return [(0, 0, 20, 30), (20, 0, 40, 30)]


def test_two_regions_and_unknown():
    image = Image.new("RGB", (40, 30), (230, 0, 0))
    image.paste((100, 0, 0), (20, 0, 40, 30))
    engine = MultiEngine(load_labels(), Stub(), Detector())
    result = engine.analyze(image, "", uuid4())
    assert result.is_food and result.unknown_regions == 1 and len(result.items) == 1
    assert result.items[0].box == (0, 0, 20, 30)
    image.paste((230, 0, 0), (20, 0, 40, 30))
    assert len(engine.analyze(image, "", uuid4()).items) == 2


def test_duplicate_boxes_and_bounds():
    candidates = [(0.9, (-1,-4,40,30)), (0.8,(0,0,15,30)), (0.81,(0,0,15,29)),
                  (0.76,(25,0,41,30)), (0.99,(9,0,2,1))]
    assert distinct_regions(candidates, (40,30)) == [(0,0,15,29), (25,0,40,30)]


def test_ensemble_averages_independent_votes():
    class Vote:
        model_id = "second"
        def predict(self, image):
            return Prediction(0.64, {"mercimek corbasi": 0.13, "ezogelin corbasi": 0.8,
                                     "yayla corbasi": 0.07})
    result = Ensemble([Stub(), Vote()]).predict(Image.new("RGB", (10,10), "red"))
    assert result.scores["mercimek corbasi"] == 0.5 and result.food_score == 0.8
