"""Kurulum sırasında çalıştırılır. Servis bu modülü içe aktarmaz."""
import argparse
import hashlib
import shutil
import tempfile
import urllib.request
from pathlib import Path

MODELS = {
    "siglip2": ("google/siglip2-base-patch16-224", "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"),
    "smolvlm": ("HuggingFaceTB/SmolVLM-256M-Instruct", "d039ab0d4b9311b617e8ffec1d06c8464364aeb3"),
    "owlv2": ("google/owlv2-base-patch16-ensemble", "cfd3195ba4ea9592eec887ded089f4c08eff231d"),
}


def fetch(directory, model):
    repo, revision = MODELS[model]
    directory.mkdir(parents=True, exist_ok=True)
    manifest = Path(__file__).with_name(f"{model}.sha256")
    for line in manifest.read_text().splitlines():
        digest, name = line.split()
        target = directory / name
        if target.is_file():
            with target.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() == digest:
                    continue
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
            path = Path(tmp.name)
        try:
            with urllib.request.urlopen(f"https://huggingface.co/{repo}/resolve/{revision}/{name}",
                                        timeout=120) as src, path.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError("Model dosyasının bütünlüğü doğrulanamadı.")
            path.chmod(0o644)
            path.replace(target)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sabit sürümdeki yerel model dosyalarını hazırlar.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--model", choices=MODELS, default="siglip2")
    args = parser.parse_args()
    fetch(args.directory, args.model)
