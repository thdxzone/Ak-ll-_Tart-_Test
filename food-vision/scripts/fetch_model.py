"""Kurulum sırasında çalıştırılır. Servis bu modülü içe aktarmaz."""
import argparse
import hashlib
import shutil
import tempfile
import urllib.request
from pathlib import Path

REPO = "google/siglip2-base-patch16-224"
REVISION = "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"


def fetch(directory):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = Path(__file__).with_name("siglip2.sha256")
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
            with urllib.request.urlopen(f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}",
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
    fetch(parser.parse_args().directory)
