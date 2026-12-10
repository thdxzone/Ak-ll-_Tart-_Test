import importlib
import os
from uuid import UUID

from PIL import Image

from .domain import Alternative, Box, FoodRecognizer, Item, Label, Recognition, normalize


def load_plugin(path: str, **kwargs):
    module, name = path.split(":")
    return getattr(importlib.import_module(module), name)(**kwargs)


def get_device() -> str:
    import torch

    device = os.getenv("DEVICE", "auto")
    if device not in {"auto", "cpu", "cuda"} or (device == "cuda" and not torch.cuda.is_available()):
        raise ValueError("İşlem aygıtı geçersiz veya kullanılamıyor.")
    torch.set_num_threads(int(os.getenv("CPU_THREADS", "2")))
    return ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device


class Engine:
    def __init__(self, labels: dict[str, Label], recognizer: FoodRecognizer):
        self.labels = labels
        self.recognizer = recognizer
        self.minimum = float(os.getenv("MIN_CONFIDENCE", "0.25"))
        self.food_minimum = float(os.getenv("MIN_FOOD_SCORE", "0.5"))
        if not all(0 <= x <= 1 for x in (self.minimum, self.food_minimum)):
            raise ValueError("Güven eşiği 0 ile 1 arasında olmalıdır.")

    def regions(self, image: Image.Image) -> list[Box]:
        return [(0, 0, *image.size)]

    def analyze(self, image: Image.Image, hint: str, request_id: UUID) -> Recognition:
        return self.analyze_regions(image, hint, request_id, self.regions(image))

    def analyze_regions(self, image, hint, request_id, boxes):
        result = Recognition(request_id=request_id, model=self.recognizer.model_id,
                             items=[], unknown_regions=0, is_food=False, warnings=[])
        hint = f" {normalize(hint)} "
        for box in boxes:
            prediction = self.recognizer.predict(image.crop(box))
            if prediction.food_score < self.food_minimum:
                continue
            result.is_food = True
            scores = prediction.scores
            ranked = sorted(scores, key=scores.get, reverse=True)
            if not ranked or scores[ranked[0]] < self.minimum:
                result.unknown_regions += 1
                continue
            # İpucu görselde zayıf kalan bir sınıfı kabul eşiğinin üzerine taşıyamaz.
            def rank(key):
                names = [key, *self.labels[key].aliases]
                mentioned = any(f" {normalize(n)} " in hint for n in names)
                return scores[key] * (1.12 if mentioned and scores[key] >= self.minimum else 1)

            ranked.sort(key=rank, reverse=True)
            key = ranked[0]
            label = self.labels[key]
            result.items.append(Item(label_key=key, name=label.name_tr, confidence=scores[key],
                                     alternatives=[Alternative(label_key=k, confidence=scores[k])
                                                   for k in ranked[1:3]],
                                     quantity=1, unit="adet" if label.default_unit == "adet" else "tabak",
                                     box=box))
        return result


def build_engine(labels):
    from .multiple import Ensemble, MultiEngine, OwlDetector

    stage = os.getenv("STAGE", "1")
    if stage not in {"1", "2", "3"}:
        raise ValueError("Geçersiz aşama.")
    device = get_device()
    paths = os.getenv("RECOGNIZER", "app.siglip:SiglipRecognizer").split(",")
    members = [load_plugin(path.strip(), labels=labels, device=device) for path in paths]
    recognizer = members[0] if len(members) == 1 else Ensemble(members)
    if stage == "1":
        return Engine(labels, recognizer)
    detector = OwlDetector(device)
    if stage == "2":
        return MultiEngine(labels, recognizer, detector)
    from .portions import PortionEngine
    return PortionEngine(labels, recognizer, detector, device)
