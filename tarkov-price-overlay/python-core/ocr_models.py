"""Run once before offline development or packaging to stage all recognizers."""
import hashlib
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

# RapidAI RapidOCR v3.10.0 default_models.yaml, ONNX mobile recognition.
BASE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv4/rec/"
MODELS = {
    "ko": ("korean_PP-OCRv4", "ab151ba9065eccd98f884cf4d927db091be86137276392072edd4f9d43ad7426"),
    "ru": ("cyrillic_PP-OCRv3", "1efb65bdc460af1c0e8733d005b20952b17ca5aac10ddb56c968333791c5eaa3"),
    "en": ("en_PP-OCRv4", "e8770c967605983d1570cdf5352041dfb68fa0c21664f49f47b155abd3e0e318"),
}


def model_path(lang: str) -> Path:
    name, digest = MODELS[lang]
    path = Path(__file__).parent / "models" / "rapidocr" / (name + ".onnx")
    if path.exists() or getattr(sys, "frozen", False):
        # Verify bundled weights without holding a second model-sized buffer.
        checksum = hashlib.sha256()
        with path.open("rb") as model:
            for block in iter(lambda: model.read(256 * 1024), b""):
                checksum.update(block)
        if checksum.hexdigest() != digest:
            raise ValueError(f"OCR model checksum mismatch: {path}")
        return path

    import requests
    response = requests.get(BASE + name + "_rec_mobile.onnx", timeout=60)
    response.raise_for_status()
    data = response.content
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"OCR model checksum mismatch: {path}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).replace(path)
    return path


if __name__ == "__main__":
    for language in MODELS:
        print(model_path(language))
