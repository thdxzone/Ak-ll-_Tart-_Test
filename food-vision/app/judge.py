import csv
import os
from pathlib import Path

import torch
from transformers import AutoProcessor, Idefics3ForConditionalGeneration

from .domain import ROOT


class LocalJudge:
    def __init__(self, device):
        path = Path(os.getenv("VLM_DIR", "models/smolvlm")).resolve()
        self.device = device
        self.processor = AutoProcessor.from_pretrained(path, local_files_only=True, use_fast=False)
        self.model = Idefics3ForConditionalGeneration.from_pretrained(
            path, local_files_only=True, attn_implementation="eager").eval().to(device)
        with (ROOT / "labels/prompts_en.csv").open(encoding="utf-8") as stream:
            self.descriptions = {row["label_key"]: row["description"] for row in csv.DictReader(stream)}

    @torch.inference_mode()
    def accept(self, image, key):
        messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text",
            "text": f"Does this image show {self.descriptions[key]}? Answer only yes or no."}]}]
        text = self.processor.apply_chat_template(messages, add_generation_prompt=True)
        inputs = self.processor(text=text, images=[image], return_tensors="pt")
        answer = self.model.generate(**inputs.to(self.device), do_sample=False, max_new_tokens=4)
        tokens = answer[:, inputs.input_ids.shape[-1]:]
        word = self.processor.batch_decode(tokens, skip_special_tokens=True)[0].strip().lower().rstrip(".!")
        return word == "yes"
