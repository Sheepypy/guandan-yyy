"""Extract card markings using the two layouts used by the game client."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class CardGlyphs:
    rank: np.ndarray
    suit: np.ndarray


# Bounds are measured in card widths from the top-left corner. Visible height
# varies for stacked hands and cannot be used to scale the printed markings.
REGIONS = {
    "hand": ((.01, .02, .45, .59), (.43, .08, .74, .52)),
    "played": ((.01, .02, .49, .48), (.04, .43, .47, .87)),
}


def card_glyphs(image: np.ndarray, box, layout: str) -> CardGlyphs | None:
    """Crop the two markings, or return None when the visible box omits either."""
    x1, y1, x2, y2 = map(float, box)
    width = x2 - x1
    if width <= 0 or y2 <= y1:
        return None
    height, image_width = image.shape[:2]
    crops = []
    for left, top, right, bottom in REGIONS[layout]:
        a, b = round(x1 + left * width), round(y1 + top * width)
        c, d = round(x1 + right * width), round(y1 + bottom * width)
        if max(0, a) >= min(image_width, c) or max(0, b) >= min(height, d):
            return None
        if y2 < y1 + (top + (bottom - top) * .65) * width:
            return None
        crops.append(image[max(0, b):min(height, round(y2), d), max(0, a):min(image_width, c)])
    return CardGlyphs(*crops)

def is_level_heart(suit_rgb: np.ndarray, rank: str | None, level: str | None) -> bool:
    """Detect the yellow-filled, red-outlined heart only on the current rank."""
    if not level or rank != level or not suit_rgb.size:
        return False
    hue, saturation, value = cv2.split(cv2.cvtColor(suit_rgb, cv2.COLOR_RGB2HSV))
    yellow = cv2.inRange(hue, 15, 35).astype(bool) & (saturation > 65) & (value > 140)
    red = ((hue < 14) | (hue > 168)) & (saturation > 75) & (value > 65)
    if not .08 <= yellow.mean() <= .65:
        return False
    border = cv2.dilate(yellow.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & ~yellow
    yellow_pixels = int(yellow.sum())
    return float((border & red).sum()) / yellow_pixels >= .04
