"""Windows OCR parity benchmark. Run in separate processes for each revision.

python bench_reader_memory.py baseline models/easyocr before.json
python bench_reader_memory.py candidate models/easyocr after.json --compare before.json

Memory pairs are current and peak process working set in MiB.
The baseline constructs stock EasyOCR readers just like the original app.
"""
import argparse
import ctypes
import json
from pathlib import Path
import statistics
import time

import cv2
import easyocr
import torch

import ocr
from bench_ocr import NAMES, VARIANTS, make_img, norm


def memory():
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                    ("peak", ctypes.c_size_t), ("current", ctypes.c_size_t),
                    ("other", ctypes.c_size_t * 6)]

    counters = Counters()
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.c_void_p(-1), ctypes.byref(counters), ctypes.sizeof(counters)
    ):
        raise ctypes.WinError()
    return [round(n / 2**20, 1) for n in (counters.current, counters.peak)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["baseline", "candidate"])
    parser.add_argument("models")
    parser.add_argument("output")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    ocr.MODEL_DIR = args.models
    report = {"torch": torch.__version__, "easyocr": easyocr.__version__,
              "threads": ocr.OCR_THREADS, "start": memory(), "outputs": {}}
    readers = []

    def load(langs):
        start = time.perf_counter()
        if args.mode == "baseline":
            reader = easyocr.Reader(list(langs), gpu=False, model_storage_directory=args.models)
        else:
            reader = ocr._get_reader(langs)
        readers.append(reader)
        key = langs[0]
        report[key + "_load_ms"] = round(1000 * (time.perf_counter() - start))
        report[key + "_loaded"] = memory()
        print(key, report[key + "_load_ms"], report[key + "_loaded"], flush=True)
        return reader

    def read(reader, key, image):
        start = time.perf_counter()
        result = reader.readtext(image, detail=1, paragraph=False, mag_ratio=1.5)
        elapsed = (time.perf_counter() - start) * 1000
        report["outputs"][key] = [
            [[[float(x), float(y)] for x, y in box], text, float(score)]
            for box, text, score in result
        ]
        return elapsed, "".join(text for _, text, _ in result)

    reader = load(("ko", "en"))
    for path in sorted(Path(__file__).with_name("test_data").glob("*.png")):
        read(reader, path.name, cv2.imread(str(path), cv2.IMREAD_GRAYSCALE))
    report["fixtures"] = memory()
    times = []
    matches = 0
    for name in NAMES[:2] if args.quick else NAMES:
        for i, variant in enumerate(VARIANTS):
            elapsed, text = read(reader, f"{name}-{i}", make_img(name, *variant))
            times.append(elapsed)
            matches += norm(text) == norm(name)
    report["exact"] = [matches, len(times)]
    report["median_ms"] = round(statistics.median(times), 1)
    report["single"] = memory()
    second = load(("ru", "en"))
    for name in ("Аптечка", "Видеокарта", "Болты", "Salewa"):
        read(second, name, make_img(name, *VARIANTS[0]))
    report["multi"] = memory()
    report["detectors"] = len({id(r.detector) for r in readers})
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    print({k: v for k, v in report.items() if k != "outputs"})
    if args.compare:
        expected = json.loads(args.compare.read_text(encoding="utf-8"))["outputs"]
        actual = report["outputs"]
        changed = sorted(k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k))
        if changed:
            raise SystemExit(f"OCR output differs for {changed}")
        print(f"Identical boxes, text and confidence on {len(actual)} images")


if __name__ == "__main__":
    main()
