"""Candidate positions on the four horizontal rows of played cards."""

from __future__ import annotations

from collections import Counter

import cv2
import numpy as np

ZONES = {
    "opposite": (.33, .67, .136, .181),
    "self": (.31, .69, .300, .341),
    "left": (.118, .42, .252, .304),
    "right": (.63, .875, .252, .304),
}

# Binary silhouette of the light glyphs in the table's pass indicator.
PASS_MASK = np.array([[int(pixel) for pixel in row] for row in (
    "000000000000000000000000", "000000000000000010001000",
    "000000100000000010001000", "000010000000000010001000",
    "000011101100001110011000", "000110101100011111111100",
    "001100100110110011000100", "011000100010110011000100",
    "000000100000110011000100", "000000100000111111111100",
    "000000100000000000000000", "000000000000000000000000",
)], dtype=np.float32)


def read_table_states(image_rgb):
    scaled = cv2.resize(image_rgb, (407, 171), interpolation=cv2.INTER_AREA)
    r, g, b = cv2.split(image_rgb)
    color = cv2.inRange(image_rgb, (196, 151, 0), (255, 255, 204))
    ink = ((color != 0) & (cv2.subtract(r, b) > 30)).astype(np.float32)
    ink = cv2.resize(ink, (407, 171), interpolation=cv2.INTER_AREA)
    states = {}
    for seat, (x1, x2, y1, y2) in {
        "opposite": (181, 224, 23, 42),
        "left": (51, 93, 49, 70),
        "right": (319, 361, 49, 70),
        "self": (181, 224, 50, 72),
    }.items():
        region = ink[y1:y2, x1:x2]
        if cv2.matchTemplate(region, PASS_MASK, cv2.TM_CCOEFF_NORMED).max() >= .63:
            states[seat] = "pass"
    # The blue hint and orange play controls are visible during our turn.
    hint = scaled[44:55, 199:234].astype(np.int16)
    play = scaled[43:54, 251:280].astype(np.int16)
    blue = (hint[:, :, 2] - hint[:, :, 0] > 40).mean()
    orange = ((play[:, :, 0] > 215) & (play[:, :, 2] < 125)).mean()
    if blue > .45 and orange > .45:
        states["self"] = "pending"
    return states


def _runs(mask):
    changes = np.flatnonzero(np.diff(np.r_[0, mask.astype(np.int8), 0]))
    return zip(changes[::2], changes[1::2])


def played_corners(image_rgb):
    """Use the white top edge to locate a row and its internal vertical seams."""
    h, w = image_rgb.shape[:2]
    r, g, b = cv2.split(image_rgb)
    light = cv2.min(cv2.min(r, g), b).astype(np.float32)
    pitch = w * .0245
    card_width = w * .0515
    gap = max(2, round(w * .002))
    edge_kernel = np.ones((1, gap), np.uint8)
    out = {}
    for seat, (x1, x2, y1, y2) in ZONES.items():
        start, stop = round(x1 * w), round(x2 * w)
        best = None
        for y in range(round(y1 * h), round(y2 * h)):
            before = light[y - gap:y - 1, start:stop].mean(axis=0)
            after = light[y + 1:y + gap, start:stop].mean(axis=0)
            edge = ((after > 165) & (after - before > 55)).astype(np.uint8)
            edge = cv2.morphologyEx(edge[None], cv2.MORPH_CLOSE, edge_kernel)[0]
            for left, right in _runs(edge):
                length = right - left
                if length < card_width * .72:
                    continue
                score = length * float((after[left:right] - before[left:right]).mean())
                if best is None or score > best[0]:
                    best = score, start + left, start + right, y
        if best is None:
            out[seat] = ([], card_width)
            continue
        _, left, right, y = best
        first = left - round(w * .002)
        count = max(1, round((right - first - card_width) / pitch) + 1)
        if count > 10:
            out[seat] = ([], card_width)
            continue
        observed_width = right - first - (count - 1) * pitch
        observed_width = max(.83 * card_width, min(observed_width, 1.1 * card_width))
        # Our play button can cover the left edge of the right player's row.
        # Recover its spacing from the continuous paper underneath the button.
        if seat == "right":
            band_y = y + round(.81 * card_width)
            band = light[band_y - 2:band_y + 3, start:stop].mean(axis=0)
            paper = cv2.morphologyEx((band > 155).astype(np.uint8)[None],
                                     cv2.MORPH_CLOSE, np.ones((1, gap * 2), np.uint8))[0]
            for a, b in _runs(paper):
                a, b = a + start, b + start
                if .18 * pitch < first - a < 1.25 * pitch and b > right - .6 * card_width:
                    count += 1
                    if count <= 10:
                        last = right - card_width
                        out[seat] = ([(round(last - (count - 1 - i) * pitch), y - gap // 2)
                                      for i in range(count)], card_width)
                        break
            if seat in out:
                continue
        points = [(first, y - gap // 2)]
        sample = light[y + gap:y + round(.25 * card_width)]
        for index in range(1, count):
            guess = round(first + index * pitch)
            radius = max(gap, round(w * .004))
            candidates = range(max(3, guess - radius), min(w - 3, guess + radius + 1))
            seam = max(candidates, key=lambda x: float((sample[:, x+1] - sample[:, x-2]).mean()))
            points.append((seam, y - gap // 2))
        out[seat] = (points, observed_width)
    return out

def read_played_row(image_rgb, model, level, points, card_width):
    cards = []
    for x, y in points:
        code = model.read_card(image_rgb, (x, y), card_width, level, layout="played")
        if code is None:
            votes = Counter()
            for dx, dy in ((-1, -1), (-1, 0), (0, -1), (1, -1), (1, 0), (0, 1)):
                point = (x + round(dx * .025 * card_width), y + round(dy * .025 * card_width))
                retry = model.read_card(image_rgb, point, card_width, level, layout="played")
                if retry is not None:
                    votes[retry] += 1
            best = votes.most_common(2)
            if best and best[0][1] >= 2 and (len(best) == 1 or best[0][1] > best[1][1]):
                code = best[0][0]
        cards.append(code)
    return cards


def read_played_rows(image_rgb, model, level, read_row=None):
    """Read visible rows. An unreadable slot is neither a pass nor a known card."""
    result = {}
    for seat, (points, card_width) in played_corners(image_rgb).items():
        if read_row is None:
            result[seat] = read_played_row(image_rgb, model, level, points, card_width)
        else:
            result[seat] = read_row(seat, image_rgb, level, points, card_width)
    return result
