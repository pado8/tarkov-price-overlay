"""Run python test_reader_memory.py. No OCR model downloads required."""
from concurrent.futures import ThreadPoolExecutor
import time
import unittest
from unittest.mock import patch

import ocr


class ReaderTests(unittest.TestCase):
    def setUp(self):
        cache = patch.object(ocr, "_readers", {})
        cache.start()
        self.addCleanup(cache.stop)

    def test_concurrent_first_use(self):
        def create(*args, **kwargs):
            time.sleep(0.02)
            return object()

        with patch.object(ocr, "_Reader", side_effect=create) as factory:
            with ThreadPoolExecutor(4) as executor:
                results = list(executor.map(ocr._get_reader, [("ko", "en")] * 4))
        self.assertTrue(all(reader is results[0] for reader in results))
        factory.assert_called_once()

    def test_languages_keep_distinct_readers_and_share_craft(self):
        def init(reader, *args, **kwargs):
            reader.device = "cpu"
            reader.detect_network = "craft"
            reader.quantize = True
            reader.detector = reader.initDetector("craft.pth")

        with patch.object(ocr.easyocr.Reader, "__init__", init), \
                patch.object(ocr, "_load_craft", return_value=object()) as load:
            first = ocr._get_reader(("ko", "en"))
            second = ocr._get_reader(("ru", "en"))
            self.assertIsNot(first, second)
            self.assertIs(first.detector, second.detector)
            load.assert_called_once_with("craft.pth", True)

    def test_fallback_for_older_torch(self):
        reader = object.__new__(ocr._Reader)
        reader.device, reader.detect_network, reader.quantize = "cpu", "craft", True
        with patch.object(ocr, "_load_craft", side_effect=TypeError("unsupported assign")), \
                patch.object(ocr.easyocr.Reader, "initDetector") as standard:
            self.assertIs(reader.initDetector("model"), standard.return_value)
            standard.assert_called_once_with("model")


if __name__ == "__main__":
    unittest.main()
