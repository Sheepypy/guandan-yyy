"""Android adapter for the same recognition and tracking source used by the monitor."""
import ast
import io
import json
import math
from functools import lru_cache
from types import SimpleNamespace
from time import perf_counter

import cv2
import numpy as np

import card_geometry
import recognition_rules as rules
from card_corners import locate_hand
from card_display_mode import card_display_mode
from hand_glyph_model import GlyphModel
from played_card_corners import read_played_row, read_played_rows
from src.api.card_tracking import summarize_probe
from src.guandan.engine.types import DIGITAL


class DeviceSession:
    def __init__(self, bridge):
        self.bridge = bridge

    def get_inputs(self):
        return [SimpleNamespace(name="image")]

    def run(self, _, inputs):
        raw = self.bridge.runTensor(False, 640, 640, inputs["image"].tobytes())
        return [np.frombuffer(bytes(raw), dtype="<f4").reshape(1, 58, -1)]


class DeviceGame:
    def __init__(self, bridge, templates):
        self.bridge = bridge
        self.records = []
        self.level_cache = None
        self.hand_cache = None
        self.played_row_cache = {}
        names = ast.literal_eval(str(bridge.getMetadata(False, "names")))
        self.detector = (card_geometry, DeviceSession(bridge), names)
        alphabet = str(bridge.getMetadata(True, "character"))
        self.alphabet = [""] + alphabet.splitlines() + [" "]
        with np.load(io.BytesIO(bytes(templates)), allow_pickle=False) as data:
            self.model = GlyphModel(*(list(zip(data[key + "_labels"].tolist(), data[key + "_patterns"]))
                                      for key in ("rank", "suit", "joker_art")))
        self.classify_hand_glyph = lru_cache(maxsize=512)(self.classify_hand_glyph)

    def read_level_crop(self, crop, **kwargs):
        target_width = max(320, int(48 * crop.shape[1] / crop.shape[0]))
        width = min(target_width, math.ceil(48 * crop.shape[1] / crop.shape[0]))
        tensor = np.zeros((3, 48, target_width), dtype="<f4")
        tensor[:, :, :width] = cv2.resize(crop, (width, 48)).transpose(2, 0, 1) / 127.5 - 1
        raw = self.bridge.runTensor(True, 48, target_width, tensor.tobytes())
        scores = np.frombuffer(bytes(raw), dtype="<f4").reshape(-1, len(self.alphabet))
        labels = scores.argmax(axis=1)
        letters, confidences = [], []
        previous = 0
        for index, label in enumerate(labels):
            if label != previous and label:
                letters.append(self.alphabet[label])
                confidences.append(float(scores[index, label]))
            previous = label
        return ([("".join(letters), sum(confidences) / len(confidences))] if letters else []), None

    def read_frame_levels(self, image, timings):
        height, width = image.shape[:2]
        # Cover both OCR crop variants, including their rounding differences.
        region = image[int(.042 * height):math.ceil(.105 * height),
                       int(.095 * width):math.ceil(.173 * width)]
        # Area averaging removes JPEG noise. Keep the last OCR-read image as the
        # reference so many small frame changes cannot accumulate unnoticed.
        signature = cv2.resize(region, (72, 28), interpolation=cv2.INTER_AREA) if region.size else None
        cached = self.level_cache
        reused = False
        if cached is not None and cached[0] == image.shape and signature is not None:
            difference = cv2.absdiff(cached[1], signature)
            reused = difference.max() <= 12 and difference.mean() <= 1.5
        reused = bool(reused)
        timings["level_reused"] = reused
        if reused:
            return cached[2]

        levels = rules.read_levels(image)
        self.level_cache = (image.shape, signature, levels) if levels["current"] and signature is not None else None
        return levels

    def classify_hand_glyph(self, mask_bytes, rank, allowed):
        mask = np.frombuffer(mask_bytes, dtype=np.float32).reshape(32, 32)
        samples = self.model.rank_samples if rank else self.model.suit_samples
        return self.model._classify(mask, samples, allowed)

    def read_hand(self, image, corners, width, level, timings):
        key = (image.shape, tuple(corners), level)

        def patches(cards):
            for (x, y), card in zip(corners, cards):
                if card in {"SB", "HR"}:
                    # Include the shifted illustration crops used by read_joker.
                    pad = max(1, round(.022 * width))
                    yield image[max(0, y - pad):y + math.ceil(.97 * width) + pad,
                                max(0, x - pad):x + math.ceil(.91 * width) + pad]
                else:
                    yield image[max(0, round(y + .024 * width)):round(y + .57 * width),
                                max(0, round(x + .003 * width)):round(x + .84 * width)]

        cached = self.hand_cache
        reused = cached is not None and cached[0] == key and all(
            np.array_equal(previous, current)
            for previous, current in zip(cached[2], patches(cached[1]))
        )
        timings["hand_reused"] = reused
        if reused:
            return list(cached[1])

        hits_before = self.classify_hand_glyph.cache_info().hits

        def classify(mask, samples, allowed=None):
            return self.classify_hand_glyph(mask.tobytes(), samples is self.model.rank_samples, allowed)

        cards = self.model.read_hand(image, corners, width, level, classify=classify)
        timings["hand_glyph_cache_hits"] = self.classify_hand_glyph.cache_info().hits - hits_before
        self.hand_cache = None
        if level and cards and all(card in DIGITAL for card in cards):
            self.hand_cache = (key, tuple(cards), tuple(patch.copy() for patch in patches(cards)))
        return cards

    def read_table(self, image, model, level, timings):
        reused = []

        def read_row(seat, frame, rank, points, width):
            cached = self.played_row_cache.pop(seat, None)
            if not points:
                return []
            xs, ys = zip(*points)
            # Include every glyph, joker crop and retry offset used by read_played_row.
            pad = math.ceil(width * .08) + 2
            extent = math.ceil(width) + pad
            crop = frame[max(0, min(ys) - pad):max(ys) + extent,
                         max(0, min(xs) - pad):max(xs) + extent]
            key = (frame.shape, tuple(points), width, rank)
            if cached is not None and cached[0] == key and np.array_equal(cached[1], crop):
                reused.append(seat)
                self.played_row_cache[seat] = cached
                return list(cached[2])
            cards = read_played_row(frame, model, rank, points, width)
            if all(card is not None for card in cards):
                self.played_row_cache[seat] = (key, crop.copy(), tuple(cards))
            return cards

        plays = read_played_rows(image, model, level, read_row=read_row)
        timings["table_rows_reused"] = reused
        return plays

    def capture(self, jpeg, opening):
        if not opening and not self.records:
            return json.dumps({"status": "请先采集开局"})
        if opening:
            self.records = []
            self.level_cache = None
            self.hand_cache = None
            self.played_row_cache.clear()
            self.classify_hand_glyph.cache_clear()
        # Inject Android inference in place of the server sessions. Recognition and
        # accounting still run the same source staged from the repository.
        rules.detector = lambda: self.detector
        rules.level_reader = lambda: self.read_level_crop
        rules.HTTPException = lambda code, message: ValueError(message)
        first = self.records[0]["recognition"].get("opening_probe", {}) if self.records else {}
        timings = {}
        rules.opening_glyph_engine = lambda: (
            self.model, locate_hand, card_display_mode,
            lambda image, model, level: self.read_table(image, model, level, timings),
        )
        started = perf_counter()
        frame = bytes(jpeg)
        timings["jpeg_bridge_ms"] = round((perf_counter() - started) * 1000, 1)
        started = perf_counter()
        result = rules.recognize_frame(
            SimpleNamespace(headers={"content-type": "image/jpeg"}),
            frame,
            opening=opening, compare_table=not opening,
            game_level=first.get("level"), table_only=not opening, timings=timings,
            read_frame_levels=lambda image: self.read_frame_levels(image, timings),
            read_hand=lambda image, corners, width, level: self.read_hand(image, corners, width, level, timings),
        )
        timings["recognize_total_ms"] = round((perf_counter() - started) * 1000, 1)
        started = perf_counter()
        self.records.append({"turn": len(self.records), "recognition": result})
        tracking = summarize_probe(self.records)
        timings["tracking_ms"] = round((perf_counter() - started) * 1000, 1)
        return json.dumps({
            "status": "开局未通过检查" if not tracking or not tracking["initialized"] else "记牌中",
            "tracking": tracking,
            "timings_ms": timings,
            "turn": len(self.records) - 1,
        }, ensure_ascii=False)
