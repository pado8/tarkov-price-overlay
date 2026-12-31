"""자동 조회 — 같은 툴팁인지 글자 모양으로 비교(tooltip_detect.text_sig·same_sig)."""
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from tooltip_detect import same_sig, text_sig


def tip(text: str, x: int = 20, y: int = 20, noise: int = 40) -> np.ndarray:
    im = np.full((130, 420, 3), noise, np.uint8)
    cv2.rectangle(im, (x, y), (x + 300, y + 58), (87, 87, 87), 1)
    cv2.rectangle(im, (x + 1, y + 1), (x + 299, y + 57), (0, 0, 0), -1)
    pic = Image.fromarray(im)
    ImageDraw.Draw(pic).text((x + 18, y + 20), text, fill=(200, 200, 200), font=ImageFont.load_default(size=16))
    return np.array(pic)


a = text_sig(tip("5.56x45mm M855"))
assert a
assert same_sig(a, text_sig(tip("5.56x45mm M855", 71, 33, 60))), "자리·배경이 달라도 같은 물건"
assert not same_sig(a, text_sig(tip("5.56x45mm M856"))), "한 글자만 달라도 다른 물건"
assert not same_sig(a, text_sig(tip("5.56x45mm M855A1")))
assert text_sig(np.full((130, 420, 3), 40, np.uint8)) is None, "툴팁이 없으면 없음"
for bad in (None, "", "x", "10x10:", "10x10:!!!", "-5x3:AAAA", "99999999x9:AAAA"):
    assert not same_sig(a, bad) and not same_sig(bad, a), bad
assert not same_sig(None, None)
print("OK")
