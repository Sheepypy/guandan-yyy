"""Build a balanced template model from visually reviewed hand-card crops."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

import cv2
import numpy as np

from card_display_mode import card_display_mode
from card_glyphs import is_level_heart
from hand_glyph_model import GlyphModel, joker_art, marks

ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "dataset-capture/annotations"
ORDINARY = tuple(suit + rank for suit in "SHCD" for rank in "23456789TJQKA")
JOKERS = ("HR", "SB")


@dataclass(frozen=True)
class Sample:
    game: str
    image: str
    corner: list[int]
    pattern: object


def read_samples(manifests):
    cards = defaultdict(list)
    rejected = Counter()
    for path in manifests:
        for text in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(text)
            if row["split"] != "train":
                continue
            image_bytes = (ROOT / row["image"]).read_bytes()
            if sha256(image_bytes).hexdigest() != row["sha256"]:
                raise ValueError(f"Source changed: {row['image']}")
            image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            if card_display_mode(rgb) != "normal":
                rejected["not_confirmed_normal_mode"] += len(row.get("cards", row.get("hand", [])))
                continue
            width = rgb.shape[1] * .0644
            for card in row.get("cards", row.get("hand", [])):
                code = card["code"]
                corner = card["corner"]
                if code in JOKERS:
                    pattern = joker_art(rgb, corner, width)
                else:
                    pattern = marks(rgb, corner, width)
                    if pattern and (card.get("yellow_level_heart") or
                                    (code[0] == "H" and is_level_heart(pattern.suit_rgb, code[1], row.get("level")))):
                        rejected["yellow_level_heart"] += 1
                        continue
                    if pattern and pattern.color != ("red" if code[0] in "HD" else "black"):
                        pattern = None
                if pattern is None:
                    rejected["unusable_glyph_crop"] += 1
                    continue
                cards[code].append(Sample(row["game"], row["image"], corner, pattern))
    return cards, rejected


def select(samples, limit):
    """Prefer different games before taking additional samples from a game."""
    chosen, deferred, games = [], [], set()
    for item in samples:
        if item.game in games:
            deferred.append(item)
        else:
            chosen.append(item)
            games.add(item.game)
    return (chosen + deferred)[:limit]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ordinary", type=int, default=4)
    parser.add_argument("--jokers", type=int, default=7)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    if min(args.ordinary, args.jokers) < 1:
        parser.error("both quotas must be positive")
    samples, rejected = read_samples([LABELS / "opening-hands-v1.jsonl", LABELS / "hand-glyphs-extra-v1.jsonl"])
    selected = {code: select(samples[code], args.jokers if code in JOKERS else args.ordinary)
                for code in (*ORDINARY, *JOKERS)}
    ranks, suits, jokers = [], [], []
    rank_by_color = Counter()
    for code, items in selected.items():
        for item in items:
            if code in JOKERS:
                jokers.append((code, item.pattern))
            else:
                ranks.append((code[1], item.pattern.rank))
                suits.append((code[0], item.pattern.suit))
                rank_by_color[code[1] + "_" + item.pattern.color] += 1
    GlyphModel(ranks, suits, jokers).save(args.output)
    report = {
        "available_per_card": {code: len(samples[code]) for code in selected},
        "used_per_card": {code: len(items) for code, items in selected.items()},
        "rank_by_color": dict(sorted(rank_by_color.items())),
        "suits": dict(Counter(code for code, _ in suits)),
        "jokers": dict(Counter(code for code, _ in jokers)),
        "skipped": dict(rejected),
        "sources": {code: [{"image": item.image, "corner": item.corner} for item in items]
                    for code, items in selected.items()},
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Templates:", len(ranks), "rank,", len(suits), "suit,", len(jokers), "joker")
    print("Below quota:", {code: len(items) for code, items in selected.items()
                            if len(items) < (args.jokers if code in JOKERS else args.ordinary)})


if __name__ == "__main__":
    main()
