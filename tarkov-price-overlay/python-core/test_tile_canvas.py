"""Offline pixel regression for both tile maps. Run python test_tile_canvas.py."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
import requests

import radar


def check_map(slug):
    radar.map_image_meta(slug)
    plan = radar._tile_plan(radar._TD_MAPS[slug])
    x0, x1 = plan["X"]
    y0, y1 = plan["Y"]
    ts = plan["ts"]

    def tile(x, y):
        size = ts if x % 2 else ts // 2
        im = Image.new("RGBA", (size, size), (x, y, 99, 150))
        im.paste((50, 25, 100, 255), (0, 0, size // 2, size // 2))
        return im

    def fetch(url, **kwargs):
        x, y = map(int, url.removesuffix(".png").split("/")[-2:])
        if (x, y) == (x0 + 1, y0 + 1):
            return SimpleNamespace(status_code=404, content=b"")
        buf = BytesIO()
        tile(x, y).save(buf, "PNG")
        return SimpleNamespace(status_code=200, content=buf.getvalue())

    with TemporaryDirectory() as tmp, patch("quest_tracker._state_dir", return_value=Path(tmp)), \
            patch.object(requests.Session, "get", side_effect=fetch):
        path = radar.map_tile_png(slug)
        assert path
        with Image.open(path) as result:
            reference = Image.new("RGBA", ((x1-x0+1)*ts, (y1-y0+1)*ts))
            for x in range(x0, x1+1):
                for y in range(y0, y1+1):
                    if (x, y) != (x0+1, y0+1):
                        reference.paste(tile(x, y).resize((ts, ts)), ((x-x0)*ts, (y-y0)*ts))
            expected = reference.crop(plan["crop"])
            assert result.size == expected.size and result.tobytes() == expected.tobytes()
            print(slug, result.size, "RGBA pixels match")


def test_tile_canvas():
    for slug in ("the-lab", "the-labyrinth"):
        check_map(slug)


if __name__ == "__main__":
    test_tile_canvas()
