"""Run once per mode in fresh Windows processes to isolate PyTorch's allocator.

python bench_tooltip_crop.py full [path/to/models/easyocr]
python bench_tooltip_crop.py crop [path/to/models/easyocr]

Reports OCR only (including panel detection for crop), before catalog matching.
"""
import argparse
import ctypes
from pathlib import Path
import statistics
import time

import cv2
import ocr
from tooltip_detect import tooltip_crop


def working_set_mib():
    # PROCESS_MEMORY_COUNTERS starts with two DWORDs then peak/current SIZE_Ts.
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                    ("peak", ctypes.c_size_t), ("current", ctypes.c_size_t),
                    ("other", ctypes.c_size_t * 6)]

    counters = Counters()
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
        ctypes.c_void_p(-1), ctypes.byref(counters), ctypes.sizeof(counters)
    ):
        raise ctypes.WinError()
    return round(counters.current / 2**20, 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["full", "crop"])
    parser.add_argument("models", nargs="?", default=ocr.MODEL_DIR)
    args = parser.parse_args()
    ocr.MODEL_DIR = args.models
    ocr._get_reader(("ko", "en"))
    image = cv2.imread(str(Path(__file__).parent / "test_data/tip_tooltip.png"))
    print("ready MiB", working_set_mib())
    times = []
    for _ in range(5):
        start = time.perf_counter()
        sample = image
        if args.mode == "crop":
            x, y, w, h = tooltip_crop(image, 1440, (0, 0))
            sample = image[y:y+h, x:x+w]
        fragments = ocr.recognize_text_fragments(sample)
        times.append(round((time.perf_counter() - start) * 1000))
        print(sample.shape, times[-1], "ms", working_set_mib(), "MiB", fragments)
    print(args.mode, "median ms", statistics.median(times))
