"""Run python test_tooltip_crop.py. No game, downloads or running server required."""
from pathlib import Path
import unittest
from unittest.mock import patch

import cv2
import numpy as np

import main
import tooltip_detect as td


class CropTests(unittest.TestCase):
    def setUp(self):
        self.image = cv2.imread(str(Path(__file__).parent / "test_data/tip_tooltip.png"))
        self.capture = self.mock("capture_region", self.image)
        self.ocr = self.mock("recognize_text_fragments", ["item"])
        self.cache = self.mock("has_price_cache", True)
        self.price = self.mock("get_item_price", {"name": "item"})
        self.mock("_diag_save", None)
        self.pool = []

    def mock(self, name, value):
        mock = patch.object(main, name, return_value=value)
        self.addCleanup(mock.stop)
        return mock.start()

    def lookup(self, label="primary"):
        return main._capture_and_lookup(
            500, 300, 533, 124, "en", "regular", label, {},
            rescue_pool=self.pool, monitor_cursor=(1440, 500, 300),
        )

    def test_crop_includes_both_lines(self):
        self.assertEqual(self.lookup()[0], "item")
        self.ocr.assert_called_once()
        np.testing.assert_array_equal(self.ocr.call_args.args[0], self.image[12:107, 22:436])

    def test_miss_reuses_original_frame(self):
        self.ocr.side_effect = [["miss"], ["item"]]
        self.price.side_effect = [{"name": None}, {"name": "item"}]
        self.assertEqual(self.lookup("mirror")[0], "item")
        self.capture.assert_called_once()
        self.assertIs(self.ocr.call_args.args[0], self.image)
        self.assertNotIn("miss", self.pool)

    def test_crop_error(self):
        self.ocr.side_effect = [ValueError(), ["item"]]
        self.assertEqual(self.lookup("wide")[0], "item")
        self.assertIs(self.ocr.call_args.args[0], self.image)

    def test_skip(self):
        for label in ("ground", "center", "scan", "primary"):
            self.cache.return_value = label != "primary"
            self.lookup(label)
            self.assertIs(self.ocr.call_args.args[0], self.image)

    def test_ambiguous_clipped_far_and_small_savings(self):
        self.assertIsNone(td.tooltip_crop(np.vstack([self.image] * 2), 1440, (0, 124)))
        self.assertIsNone(td.tooltip_crop(self.image[:, :300], 1440, (0, 0)))
        self.assertIsNone(td.tooltip_crop(self.image, 1440, (-500, 0)))
        self.assertIsNone(td.tooltip_crop(self.image[12:107, 22:436], 1440, (0, 0)))


if __name__ == "__main__":
    unittest.main()
