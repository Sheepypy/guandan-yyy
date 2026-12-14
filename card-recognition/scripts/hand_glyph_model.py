"""Classify the rank and suit of a hand card separately from its location."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import cv2
import numpy as np

from card_glyphs import is_level_heart


@dataclass(frozen=True)
class Marks:
    rank: np.ndarray
    suit: np.ndarray
    color: str
    suit_rgb: np.ndarray


def normalized(mask):
    yy, xx = np.nonzero(mask)
    if not len(xx):
        return None
    crop = mask[yy.min():yy.max() + 1, xx.min():xx.max() + 1].astype(np.float32)
    h, w = crop.shape
    scale = min(28 / h, 28 / w)
    rh, rw = max(1, round(h * scale)), max(1, round(w * scale))
    canvas = np.zeros((32, 32), np.float32)
    y, x = (32 - rh) // 2, (32 - rw) // 2
    canvas[y:y + rh, x:x + rw] = cv2.resize(crop, (rw, rh), interpolation=cv2.INTER_AREA)
    return canvas


def marks(image, corner, width):
    x, y = corner
    start_x, start_y = round(x + .003 * width), round(y + .024 * width)
    crop = image[max(0, start_y):round(y + .57 * width), max(0, start_x):round(x + .84 * width)]
    if not crop.size:
        return None
    hue, sat, value = cv2.split(cv2.cvtColor(crop, cv2.COLOR_RGB2HSV))
    red = ((hue < 13) | (hue > 166)) & (sat >= 75) & (value > 65)
    black = (sat < 95) & (value < 145)
    is_red = red.sum() > black.sum()
    ink = (red if is_red else black).astype(np.uint8)
    _, components, stats, _ = cv2.connectedComponentsWithStats(ink)
    letters = []
    for i, (left, top, w, h, area) in enumerate(stats[1:], 1):
        if (w >= width * .037 and h >= width * .09 and
                area >= width * width * .003 and top < width * .36):
            letters.append((left, top, w, h, i))
    letters.sort()
    if len(letters) not in (2, 3):
        return None
    left, top, w, h, suit_id = letters[-1]
    largest_rank_height = max(letter[3] for letter in letters[:-1])
    if left < .26 * width or h > largest_rank_height * 1.14 or top < .03 * width:
        return None
    rank_mask = np.isin(components, [letter[-1] for letter in letters[:-1]])
    suit_rgb = crop[max(0, top - 3):top + h + 3, max(0, left - 3):left + w + 3]
    return Marks(normalized(rank_mask), normalized(components == suit_id),
                 "red" if is_red else "black", suit_rgb)


def played_marks(image, corner, width):
    x, y = corner
    crop = image[max(0, round(y + .025 * width)):round(y + .91 * width),
                 max(0, round(x + .007 * width)):round(x + .45 * width)]
    if not crop.size:
        return None
    hue, saturation, value = cv2.split(cv2.cvtColor(crop, cv2.COLOR_RGB2HSV))
    red = ((hue < 13) | (hue > 166)) & (saturation >= 75) & (value > 65)
    dark = (saturation < 95) & (value < 145)
    is_red = red.sum() > dark.sum()
    ink = (red if is_red else dark).copy()
    # The narrow dark card seam is not printed ink.
    margin = max(2, round(width * .038))
    for col in range(min(margin, ink.shape[1])):
        if ink[:, col].mean() >= .65:
            ink[:, col] = False
    if is_red:
        yellow = (hue >= 15) & (hue <= 35) & (saturation > 65) & (value > 140)
        offset = round(.35 * width)
        ink[offset:] |= yellow[offset:]
    low, high = round(width * .36), min(ink.shape[0], round(width * .55))
    if high <= low:
        return None
    split = low + int(ink[low:high].sum(axis=1).argmin())
    rank, suit = ink[:split], ink[split:]
    if min(rank.mean(), suit.mean()) < .065:
        return None
    return Marks(normalized(rank), normalized(suit), "red" if is_red else "black", crop[split:])


def _score(mask, templates):
    padded = cv2.copyMakeBorder(mask, 2, 2, 2, 2, cv2.BORDER_CONSTANT)
    return np.array([float(cv2.matchTemplate(padded, template, cv2.TM_CCOEFF_NORMED).max())
                     for template in templates])


def joker_art(image, corner, width):
    """Sample only the illustration on the right, leaving the lettering out."""
    x, y = corner
    bounds = [round(x + .46 * width), round(y + .24 * width),
              round(x + .91 * width), round(y + .97 * width)]
    a, b, c, d = bounds
    if a < 0 or b < 0 or c > image.shape[1] or d > image.shape[0] or c <= a or d <= b:
        return None
    return cv2.resize(image[b:d, a:c], (36, 58), interpolation=cv2.INTER_AREA)


def illustration_scores(art, samples, rows):
    part = art[:rows]
    gray = cv2.cvtColor(part, cv2.COLOR_RGB2GRAY).astype(np.float32)
    if gray.std() < (13 if rows < 25 else 18):
        return {}
    channels = part.astype(np.int16)
    colorful = float(((channels.max(axis=2) - channels.min(axis=2)) > 45).mean())
    scores = {}
    for label, reference in samples:
        # Ignore gray Big Joker and colorful Little Joker candidates.
        if (label == "HR" and colorful < .07) or (label == "SB" and colorful > .12):
            continue
        template = cv2.cvtColor(reference[:rows], cv2.COLOR_RGB2GRAY).astype(np.float32)
        if template.std() < 10:
            continue
        score = float(_score(gray, [template])[0])
        scores[label] = max(scores.get(label, -1), score)
    return scores


def fill_stacked_jokers(corners, cards, width):
    """An unreadable card may inherit a confirmed joker from its two-card column."""
    proposed = {}
    for index, (x, y) in enumerate(corners):
        if cards[index] is not None:
            continue
        column = [j for j, (other_x, _) in enumerate(corners)
                  if abs(other_x - x) <= .065 * width]
        if len(column) != 2:
            continue
        neighbor = next(j for j in column if j != index)
        code = cards[neighbor]
        gap = abs(corners[neighbor][1] - y)
        if code in {"SB", "HR"} and .39 * width <= gap <= .62 * width:
            proposed[index] = code

    seen = Counter(cards)
    additions = Counter(proposed.values())
    return [proposed[i] if i in proposed and seen[proposed[i]] + additions[proposed[i]] <= 2 else card
            for i, card in enumerate(cards)]


class GlyphModel:
    def __init__(self, rank_samples, suit_samples, joker_samples):
        self.rank_samples = rank_samples
        self.suit_samples = suit_samples
        self.joker_samples = joker_samples

    def save(self, path):
        arrays = {}
        for name, samples in (("rank", self.rank_samples), ("suit", self.suit_samples),
                              ("joker_art", self.joker_samples)):
            arrays[name + "_labels"] = np.asarray([label for label, _ in samples])
            arrays[name + "_patterns"] = np.asarray([pattern for _, pattern in samples])
        np.savez_compressed(path, **arrays)

    @classmethod
    def load(cls, path):
        with np.load(path, allow_pickle=False) as data:
            return cls(*(list(zip(data[name + "_labels"].tolist(), data[name + "_patterns"]))
                         for name in ("rank", "suit", "joker_art")))

    @staticmethod
    def _classify(mask, samples, allowed=None):
        entries = [(label, pattern) for label, pattern in samples if allowed is None or label in allowed]
        if not entries:
            return None
        scores = _score(mask, [pattern for _, pattern in entries])
        best = int(scores.argmax())
        label = entries[best][0]
        second = max((score for (other, _), score in zip(entries, scores) if other != label), default=0.)
        if scores[best] < .59 or scores[best] - second < .025:
            return None
        return label

    def read_played_suit(self, image, corner, width):
        """Read the suit below a played card's obscured rank."""
        x, y = corner
        crop = image[round(y + .50 * width):round(y + .84 * width),
                     round(x + .035 * width):round(x + .43 * width)]
        if not crop.size:
            return None
        hue, saturation, value = cv2.split(cv2.cvtColor(crop, cv2.COLOR_RGB2HSV))
        black = (saturation < 95) & (value < 145)
        red = ((hue < 13) | (hue > 166)) & (saturation >= 75) & (value > 65)
        ink, allowed = (red, "HD") if red.sum() > black.sum() else (black, "SC")
        _, components, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
        if len(stats) < 2:
            return None
        index = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
        left, top, w, h, area = stats[index]
        if not (.15 * width <= w <= .37 * width and .13 * width <= h <= .32 * width
                and area >= .015 * width * width):
            return None
        return self._classify(normalized(components == index), self.suit_samples, allowed)

    def read_card(self, image, corner, width, level, *, layout="hand", classify=None):
        classify = classify or self._classify
        pattern = (played_marks if layout == "played" else marks)(image, corner, width)
        if pattern is not None:
            rank = classify(pattern.rank, self.rank_samples)
            if rank:
                if is_level_heart(pattern.suit_rgb, rank, level):
                    return "H" + rank
                suits = "HD" if pattern.color == "red" else "SC"
                suit = classify(pattern.suit, self.suit_samples, suits)
                if suit:
                    return suit + rank
        if layout == "played":
            return self.read_joker(image, corner, width)
        return None

    def read_joker(self, image, corner, width, visible_height=None):
        rows = 58 if visible_height is None else int((visible_height / width - .24) / .73 * 58)
        rows = min(58, rows)
        if rows < 14:
            return None
        x, y = corner
        shift = max(1, round(.022 * width))
        combined = {}
        for dx, dy in ((0, 0), (-shift, 0), (shift, 0), (0, -shift), (0, shift),
                       (-shift, -shift), (shift, -shift)):
            art = joker_art(image, (x + dx, y + dy), width)
            if art is None:
                continue
            for label, score in illustration_scores(art, self.joker_samples, rows).items():
                combined[label] = max(combined.get(label, -1), score)
        if not combined:
            return None
        label = max(combined, key=combined.get)
        threshold = .82 if rows < 25 else .70
        other = max((score for key, score in combined.items() if key != label), default=-1)
        return label if combined[label] >= threshold and combined[label] - other >= .09 else None

    def read_hand(self, image, corners, width, level, *, classify=None):
        cards = [self.read_card(image, point, width, level, classify=classify) for point in corners]
        for index, (x, y) in enumerate(corners):
            if cards[index] is not None:
                continue
            gaps = [by - y for bx, by in corners if abs(bx - x) <= .065 * width and by > y]
            height = min(gaps) - width * .025 if gaps else None
            cards[index] = self.read_joker(image, (x, y), width, height)
        return fill_stacked_jokers(corners, cards, width)


def label_samples(images_and_labels):
    ranks, suits, jokers = [], [], []
    for image, row in images_and_labels:
        width = image.shape[1] * .0644
        for card in row["hand"]:
            label = card["code"]
            if label in {"SB", "HR"}:
                art = joker_art(image, card["corner"], width)
                if art is not None:
                    jokers.append((label, art))
                continue
            pattern = marks(image, card["corner"], width)
            if not pattern or pattern.color != ("red" if label[0] in "HD" else "black"):
                continue
            ranks.append((label[1], pattern.rank))
            if not (label[0] == "H" and is_level_heart(pattern.suit_rgb, label[1], row["level"])):
                suits.append((label[0], pattern.suit))
    return GlyphModel(ranks, suits, jokers)
