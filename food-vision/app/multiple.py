import csv
import math
import os
from pathlib import Path

from PIL import Image

from .domain import ROOT, Box, FoodRecognizer, Prediction
from .engine import Engine


def area(box: Box) -> int:
    return (box[2] - box[0]) * (box[3] - box[1])


def intersection(a: Box, b: Box) -> int:
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def distinct_regions(candidates, size):
    width, height = size
    selected = []
    for _, coords in sorted(candidates, reverse=True, key=lambda pair: pair[0]):
        x1, y1, x2, y2 = coords
        box = (max(0, math.floor(x1)), max(0, math.floor(y1)),
               min(width, math.ceil(x2)), min(height, math.ceil(y2)))
        if box[2] <= box[0] + 2 or box[3] <= box[1] + 2:
            continue
        if any(intersection(box, b) / (area(box) + area(b) - intersection(box, b)) > 0.45
               for b in selected):
            continue
        selected.append(box)
    # Birkaç yemeği çevreleyen servis tabağını ikinci kez sınıflandırma.
    pieces = [box for box in selected if sum(area(other) < area(box) * 0.6
            and intersection(box, other) > area(other) * 0.85 for other in selected) < 2]
    return [box for box in pieces if not any(
        area(other) > area(box) and intersection(other, box) > area(box) * 0.9
        for other in pieces)]


class OwlDetector:
    model_id = "owlv2-base@v1"

    def __init__(self, device):
        from transformers import Owlv2ForObjectDetection, Owlv2Processor
        self.device = device
        path = Path(os.getenv("DETECTOR_DIR", "models/owlv2")).resolve()
        self.processor = Owlv2Processor.from_pretrained(path, local_files_only=True, use_fast=False)
        self.model = Owlv2ForObjectDetection.from_pretrained(path, local_files_only=True).eval().to(device)
        with (ROOT / "labels/prompts_en.csv").open(encoding="utf-8") as stream:
            self.prompts = [row["description"] for row in csv.DictReader(stream)]
        self.threshold = float(os.getenv("DETECTION_THRESHOLD", "0.20"))
        if not 0 < self.threshold < 1:
            raise ValueError("Tespit eşiği 0 ile 1 arasında olmalıdır.")

    def detect(self, image):
        import torch

        with torch.inference_mode():
            inputs = self.processor(text=[self.prompts], images=image, return_tensors="pt")
            output = self.model(**inputs.to(self.device))
            result, = self.processor.post_process_grounded_object_detection(
                output, threshold=self.threshold, target_sizes=[(image.height, image.width)])
            candidates = zip(result["scores"].tolist(), result["boxes"].tolist())
            return distinct_regions(candidates, image.size)


class Ensemble:
    def __init__(self, members: list[FoodRecognizer]):
        self.members = members
        self.model_id = "+".join(member.model_id for member in members)

    def predict(self, image: Image.Image) -> Prediction:
        votes = [member.predict(image) for member in self.members]
        keys = votes[0].scores.keys()
        if any(v.scores.keys() != keys for v in votes):
            raise ValueError("Tanıyıcıların etiket sözlükleri uyuşmuyor.")
        return Prediction(sum(v.food_score for v in votes) / len(votes),
                          {key: sum(v.scores[key] for v in votes) / len(votes) for key in keys})


class MultiEngine(Engine):
    def __init__(self, labels, recognizer, detector):
        super().__init__(labels, recognizer)
        self.detector = detector

    def analyze(self, image, hint, request_id):
        boxes = self.detector.detect(image) or self.regions(image)
        result = self.analyze_regions(image, hint, request_id, boxes[:32])
        if len(boxes) > 32:
            result.unknown_regions += len(boxes) - 32
            result.is_food = True
            result.warnings.append("Bazı bölgeler işlem sınırını aştı.")
        result.model = f"{self.detector.model_id}+{result.model}"
        return result
