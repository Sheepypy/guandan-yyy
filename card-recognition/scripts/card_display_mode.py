"""Classify the right-hand card-size button as normal, enlarged or unknown."""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np


def button_mode(button_rgb: np.ndarray) -> str:
    if min(button_rgb.shape[:2]) < 16:
        return "unknown"
    hue, saturation, value = cv2.split(cv2.cvtColor(button_rgb, cv2.COLOR_RGB2HSV))
    paper = (hue > 16) & (hue < 50) & (saturation < 155) & (value > 170)
    ink = (hue < 26) & (saturation > 80) & (value > 75)
    _, _, cards, _ = cv2.connectedComponentsWithStats(paper.astype(np.uint8))
    _, _, marks, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))

    matches = []
    for x, y, w, h, area in cards[1:]:
        if w < 12 or not .63 <= w / h <= .98 or area < w * h * .53:
            continue
        for ax, ay, aw, ah, _ in marks[1:]:
            if not (x < ax and ax + aw < x + w and y < ay and ay + ah < y + h):
                continue
            if not .70 <= aw / ah <= 1.20 or not .36 <= aw / w <= .83:
                continue
            if abs((ax + aw / 2 - x) / w - .5) > .22:
                continue
            if abs((ay + ah / 2 - y) / h - .5) > .22:
                continue
            ratio = ah / h
            if .36 <= ratio <= .48:
                matches.append("normal")
            elif .53 <= ratio <= .69:
                matches.append("enlarged")
    return matches[0] if matches and len(set(matches)) == 1 else "unknown"


def card_display_mode(frame_rgb: np.ndarray) -> str:
    """Inspect only the right-side button area of an uncropped table screenshot."""
    height, width = frame_rgb.shape[:2]
    return button_mode(frame_rgb[int(.53 * height):int(.68 * height),
                                 int(.88 * width):int(.97 * width)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--button-only", action="store_true")
    args = parser.parse_args()
    read_mode = button_mode if args.button_only else card_display_mode
    for path in args.images:
        image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        mode = "unknown" if image is None else read_mode(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
        print(f"{mode}	{path}")


if __name__ == "__main__":
    main()
