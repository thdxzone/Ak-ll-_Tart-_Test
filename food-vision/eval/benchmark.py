"""Doğrulamayı dış ağ kullanmadan, HTTP sözleşmesi üzerinden çalıştırır."""
import argparse
import csv
import hashlib
import json
import os
import tempfile
import time
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient
from app.domain import load_labels
from app.main import create_app

ROOT = Path(__file__).resolve().parent


def evaluate(manifest: Path, output: Path, device: str):
    labels = list(load_labels())
    target = set(labels[:30])
    totals = Counter()
    matrix = Counter()
    durations = []
    seen = set()
    top1 = top3 = 0
    os.environ["DEVICE"] = device
    os.environ["STAGE"] = "1"
    rows = list(csv.DictReader(manifest.open(encoding="utf-8")))
    if not rows:
        raise ValueError("Doğrulama kümesi boş.")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["FEEDBACK_DB"] = str(Path(tmp) / "feedback.db")
        with TestClient(create_app()) as client:
            for row in rows:
                truth = row["label_key"]
                data = (manifest.parent / row["path"]).read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                if truth not in target or digest != row["sha256"] or digest in seen:
                    raise ValueError("Doğrulama manifesti geçersiz.")
                seen.add(digest)
                start = time.perf_counter()
                res = client.post("/v1/recognize", files={"image": ("image", data, "image/jpeg")})
                res.raise_for_status()
                durations.append(time.perf_counter() - start)
                items = res.json()["items"]
                ranks = [items[0]["label_key"], *[a["label_key"] for a in items[0]["alternatives"]]] if items else []
                first = ranks[0] if ranks else "__rejected__"
                matrix[truth, first] += 1
                totals[truth] += 1
                top1 += first == truth
                top3 += truth in ranks
    output.mkdir(exist_ok=True, parents=True)
    n = sum(totals.values())
    summary = dict(device=device, count=n, classes=len(totals), top1=top1/n, top3=top3/n,
                   mean_seconds=sum(durations)/n, min_confidence=os.getenv("MIN_CONFIDENCE", "0.25"))
    summary["acceptance"] = (device == "cpu" and set(totals) == target and summary["top3"] >= 0.85
                             and summary["mean_seconds"] <= 2)
    with (output / f"confusion-{device}.csv").open("w") as f:
        writer = csv.writer(f)
        columns = labels + ["__rejected__"]
        writer.writerow(["label_key", *columns])
        for key in labels[:30]:
            writer.writerow([key, *[matrix[key, col] for col in columns]])
    (output / f"summary-{device}.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="İlk 30 sınıf için doğruluk ve süre ölçümü.")
    parser.add_argument("--manifest", type=Path, default=ROOT/"manifest.csv")
    parser.add_argument("--output", type=Path, default=ROOT/"results")
    parser.add_argument("--device", choices=["cpu", "cuda"], required=True)
    args = parser.parse_args()
    evaluate(args.manifest, args.output, args.device)
