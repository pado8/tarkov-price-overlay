"""Offline checks for the RapidOCR adapter."""
import unittest
from unittest.mock import patch

import numpy as np

import ocr


class RapidTests(unittest.TestCase):
    def test_idle_language_eviction(self):
        with patch.object(ocr, "_engine", None), patch.object(ocr, "_recognizers", {}), \
                patch.object(ocr, "_last_used", {}), patch("ocr.time.monotonic") as clock, \
                patch("ocr.model_path", return_value="test.onnx"), \
                patch("rapidocr_onnxruntime.RapidOCR") as factory, \
                patch("rapidocr_onnxruntime.ch_ppocr_rec.TextRecognizer") as recognizer:
            clock.return_value = 0
            ocr._engine_for(("ko", "en"))
            active = ocr._engine_for(("en",)).text_rec
            clock.return_value = 301
            self.assertIs(ocr._engine_for(("en",)).text_rec, active)
            self.assertEqual(list(ocr._recognizers), ["en"])
            factory.assert_called_once()
            recognizer.assert_called_once()

    def test_reuse(self):
        with patch.object(ocr, "_engine", None), patch.object(ocr, "_recognizers", {}), \
                patch("ocr.model_path", return_value="test.onnx"), \
                patch("rapidocr_onnxruntime.RapidOCR") as factory, \
                patch("rapidocr_onnxruntime.ch_ppocr_rec.TextRecognizer") as recognizer:
            first = ocr._engine_for(("ko", "en"))
            original = first.text_rec
            self.assertIs(first, ocr._engine_for(("ru", "en")))
            self.assertIs(first.text_rec, recognizer.return_value)
            self.assertIs(ocr._engine_for(("ko", "en")).text_rec, original)
            factory.assert_called_once()
            recognizer.assert_called_once()

    @patch("ocr._engine_for")
    def test_scale_and_filter(self, engine):
        image = np.full((60, 120, 4), 25, dtype=np.uint8)
        box = [[15, 15], [90, 15], [90, 45], [15, 45]]
        engine.return_value.return_value = ([(box, "  Bolts ", .99)], [])
        with patch("ocr._has_tooltip_background", return_value=True) as check:
            self.assertEqual(ocr.recognize_text_fragments(image), ["Bolts"])
            self.assertEqual(check.call_args.args[1][2], [60, 30])
        frame = engine.return_value.call_args.args[0]
        self.assertEqual(frame.shape, (90, 180))
        self.assertLess(frame.max(), 25)
        self.assertEqual(image.min(), 25)

    @patch("ocr._engine_for")
    def test_empty(self, engine):
        engine.return_value.return_value = (None, None)
        with patch("builtins.print") as log:
            self.assertEqual(ocr.recognize_text(np.zeros((300, 400), np.uint8)), "")
            self.assertIn(" ms", log.call_args.args[0])
        self.assertEqual(engine.return_value.call_args.args[0].shape, (300, 400))


if __name__ == "__main__":
    unittest.main()
