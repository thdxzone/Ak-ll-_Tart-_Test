import math
import os
from pathlib import Path
from typing import Annotated, Literal

import cv2
import numpy as np
import torch
from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, model_validator

from .multiple import MultiEngine

Channel = Annotated[int, Field(ge=0, le=255)]
Color = tuple[Channel, Channel, Channel]


class Measured(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Serving(Measured):
    thickness_cm: PositiveFloat
    density_g_ml: PositiveFloat | None = None
    portion_ml: PositiveFloat | None = None
    unit: Literal["g", "tabak", "kase"] = "g"

    @model_validator(mode="after")
    def conversion(self):
        if (self.unit == "g" and self.density_g_ml is None) or (self.unit != "g" and self.portion_ml is None):
            raise ValueError("Birim için kurum ölçümü gerekiyor.")
        return self


class Calibration(Measured):
    diameter_cm: PositiveFloat
    rim_rgb: Color | None = None
    surface_rgb: Color
    rim_tolerance: int = Field(default=15, ge=1, le=90)
    surface_tolerance: int = Field(ge=1, le=90)
    foods: dict[str, Serving]


def find_rim(rgb, calibration):
    # Çap, kalibre edilen renkli çemberin dış kenarında ölçülür.
    if calibration.rim_rgb is None:
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        mask = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 40, 100)
    else:
        color = np.array(calibration.rim_rgb)
        mask = cv2.inRange(rgb, np.maximum(color-calibration.rim_tolerance, 0).astype("uint8"),
                           np.minimum(color+calibration.rim_tolerance, 255).astype("uint8"))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    height, width = mask.shape
    matches = []
    for contour in contours:
        if len(contour) < 20 or cv2.contourArea(contour) < width * height * 0.08:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if x <= 1 or y <= 1 or x+w >= width-1 or y+h >= height-1:
            continue
        ellipse = cv2.fitEllipse(contour)
        center, axes, angle = ellipse
        major, minor = max(axes), min(axes)
        if minor < major * 0.85 or major < 40:
            continue
        ellipse_area = math.pi * major * minor / 4
        if abs(cv2.contourArea(contour) / ellipse_area - 1) > 0.04:
            continue
        outline = np.zeros_like(mask)
        cv2.ellipse(outline, ellipse, 255, 1)
        near_rim = cv2.dilate(mask, np.ones((5, 5), np.uint8))
        if np.mean(near_rim[outline > 0] > 0) < 0.95:
            continue
        inside = np.zeros_like(mask)
        cv2.ellipse(inside, (center, (axes[0]*0.90, axes[1]*0.90), angle), 255, -1)
        if np.mean(mask[inside > 0] > 0) > 0.1:
            continue
        matches.append((inside, calibration.diameter_cm**2 / (major*minor)))
    return matches[0] if len(matches) == 1 else None


def measure(image, items, calibration, device):
    view = image.copy()
    view.thumbnail((900, 900))
    rgb = np.array(view)
    rim = find_rim(rgb, calibration)
    if rim is None:
        return ["Tabak veya kase çemberi tam olarak doğrulanamadı. Varsayılan porsiyon kullanıldı."]
    inside, cm2_per_pixel = rim
    pixels = torch.from_numpy(rgb).to(device=device, dtype=torch.int16)
    surface = torch.tensor(calibration.surface_rgb, device=device, dtype=torch.int16)
    dish = torch.from_numpy(inside > 0).to(device)
    foreground = (pixels - surface).abs().amax(dim=2) > calibration.surface_tolerance
    warnings = set()
    measured = False
    for item in items:
        serving = calibration.foods.get(item.label_key)
        if serving is None:
            warnings.add("Bazı yemeklerin porsiyon kalibrasyonu eksik. Varsayılan porsiyon kullanıldı.")
            continue
        x1, y1, x2, y2 = item.box
        roi = (slice(math.floor(y1*view.height/image.height), math.ceil(y2*view.height/image.height)),
               slice(math.floor(x1*view.width/image.width), math.ceil(x2*view.width/image.width)))
        local = foreground[roi]
        valid = dish[roi]
        count = (valid & local).sum().item()
        if count < 32 or valid.float().mean().item() < 0.85 or count < 0.08 * local.numel():
            warnings.add("Yemeğin görünür alanı ölçülemedi. Varsayılan porsiyon kullanıldı.")
            continue
        volume = count * cm2_per_pixel * serving.thickness_cm
        value = volume * serving.density_g_ml if serving.unit == "g" else volume / serving.portion_ml
        quantity = round(value, 0 if serving.unit == "g" else 2)
        if quantity <= 0:
            warnings.add("Porsiyon ölçüm duyarlılığının altında. Varsayılan porsiyon kullanıldı.")
            continue
        item.quantity, item.unit = quantity, serving.unit
        measured = True
    if measured:
        warnings.add("Porsiyon hesabı kurumda ölçülen ortalama yemek kalınlığına dayanır.")
    return sorted(warnings)


class PortionEngine(MultiEngine):
    def __init__(self, labels, recognizer, detector, device):
        super().__init__(labels, recognizer, detector)
        self.device = device
        path = os.getenv("CALIBRATION_FILE")
        self.calibration = Calibration.model_validate_json(Path(path).read_text()) if path else None
        if self.calibration and self.calibration.foods.keys() - labels.keys():
            raise ValueError("Kalibrasyonda sözlük dışı yemek var.")
        setting = os.getenv("USE_VLM", "false").lower()
        if setting not in {"true", "false"}:
            raise ValueError("USE_VLM true veya false olmalıdır.")
        self.judge = None
        if setting == "true":
            from .judge import LocalJudge
            self.judge = LocalJudge(device)

    def analyze(self, image, hint, request_id):
        result = super().analyze(image, hint, request_id)
        result.model += "+portion@v1"
        if self.judge:
            result.model += "+smolvlm-256m@v1"
            accepted = [item for item in result.items if self.judge.accept(image.crop(item.box), item.label_key)]
            result.unknown_regions += len(result.items) - len(accepted)
            result.items = accepted
        if result.items:
            if self.calibration:
                result.warnings.extend(measure(image, result.items, self.calibration, self.device))
            else:
                result.warnings.append("Kurum kalibrasyonu girilmedi. Varsayılan porsiyon kullanıldı.")
        return result
