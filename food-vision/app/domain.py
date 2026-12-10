import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
Unit = Literal["tabak", "kase", "adet", "dilim", "kaşık", "bardak", "g"]
Box = tuple[int, int, int, int]


def normalize(value: str) -> str:
    value = value.translate(str.maketrans("İIıÇçĞğÖöŞşÜü", "iiiccggoossuu")).lower()
    return " ".join(re.findall(r"[a-z0-9]+", value))


class Label(BaseModel):
    label_key: str
    name_tr: str
    aliases: list[str]
    default_unit: Unit


def load_labels() -> dict[str, Label]:
    with (ROOT / "labels/foods_tr.csv").open(encoding="utf-8") as stream:
        result = {}
        for row in csv.DictReader(stream):
            label = Label(**{**row, "aliases": list(filter(None, row["aliases"].split("|")))})
            if label.label_key != normalize(label.name_tr) or label.label_key in result:
                raise ValueError("Etiket sözlüğünde geçersiz anahtar var.")
            result[label.label_key] = label
        return result


@dataclass(frozen=True)
class Prediction:
    food_score: float
    scores: dict[str, float]


class FoodRecognizer(Protocol):
    model_id: str

    def predict(self, image: Image.Image) -> Prediction: ...


class Alternative(BaseModel):
    label_key: str
    confidence: float = Field(ge=0, le=1)


class Item(Alternative):
    name: str
    alternatives: list[Alternative]
    quantity: float = Field(gt=0)
    unit: Unit
    box: Box


class Recognition(BaseModel):
    request_id: UUID
    model: str
    items: list[Item]
    unknown_regions: int = Field(ge=0)
    is_food: bool
    warnings: list[str]


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    request_id: UUID
    label_key_true: str
    quantity: float = Field(gt=0)
    unit: Unit
