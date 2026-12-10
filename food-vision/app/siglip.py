import csv
import os
from pathlib import Path

import torch
from PIL import Image
from transformers import SiglipModel, AutoProcessor

from .domain import ROOT, Label, Prediction


class SiglipRecognizer:
    model_id = "siglip2-turkishfoods@v1"

    def __init__(self, labels: dict[str, Label], device: str):
        self.device = device
        directory = Path(os.getenv("MODEL_DIR", "models/siglip2")).resolve()
        if not directory.is_dir():
            raise ValueError("Yerel model dizini bulunamadı.")
        self.processor = AutoProcessor.from_pretrained(directory, local_files_only=True, use_fast=False)
        self.model = SiglipModel.from_pretrained(directory, local_files_only=True).eval().to(device)
        self.keys = list(labels)
        with (ROOT / "labels/prompts_en.csv").open(encoding="utf-8") as stream:
            descriptions = {row["label_key"]: row["description"] for row in csv.DictReader(stream)}
        prompts = [f"a photo of {descriptions[k]}." for k in self.keys]
        self.food_prompts = ["a photo of a meal on a plate.", "a photo of food or a drink."]
        negatives = ["a photo of an empty plate.", "a photo of an indoor room.",
                     "a photo of a person.", "a photo of a landscape.", "a photo of an animal.",
                     "a photo of a computer or electronic device.", "a drawing of geometric shapes.",
                     "a photo of a household object.", "a blank solid color image."]
        vectors = []
        prompts += self.food_prompts + negatives
        with torch.inference_mode():
            for start in range(0, len(prompts), 8):
                tokens = self.processor.tokenizer(prompts[start:start+8], padding="max_length",
                                                  max_length=64, truncation=True, return_tensors="pt")
                vector = self.model.get_text_features(input_ids=tokens.input_ids.to(device))
                vectors.append(torch.nn.functional.normalize(vector, dim=-1))
            self.text_vectors = torch.cat(vectors)
            self.scale = self.model.logit_scale.exp().detach()

    @torch.inference_mode()
    def predict(self, image: Image.Image) -> Prediction:
        pixels = self.processor.image_processor(images=image, return_tensors="pt").pixel_values
        features = self.model.get_image_features(pixel_values=pixels.to(self.device))
        features = torch.nn.functional.normalize(features, dim=-1)
        logits = (features @ self.text_vectors.T)[0] * self.scale
        count = len(self.keys)
        split = count + len(self.food_prompts)
        food_score = (logits[:split].max() - logits[split:].max()).sigmoid().item()
        probabilities = logits[:count].softmax(dim=0).tolist()
        return Prediction(food_score, dict(zip(self.keys, probabilities, strict=True)))
