"""Android adapter for the same recognition and tracking source used by the monitor."""
import ast
import base64
import io
import json
import math
from types import SimpleNamespace

import cv2
import numpy as np

import card_geometry
import recognition_rules as rules
from card_corners import locate_hand
from card_display_mode import card_display_mode
from hand_glyph_model import GlyphModel
from played_card_corners import read_played_rows
from src.api.card_tracking import summarize_probe


class DeviceSession:
    def __init__(self, bridge):
        self.bridge = bridge

    def get_inputs(self):
        return [SimpleNamespace(name="image")]

    def run(self, _, inputs):
        encoded = base64.b64encode(inputs["image"].tobytes()).decode("ascii")
        raw = self.bridge.runTensor(False, 640, 640, encoded)
        return [np.frombuffer(base64.b64decode(str(raw)), dtype="<f4").reshape(1, 58, -1)]


class DeviceGame:
    def __init__(self, bridge, templates):
        self.bridge = bridge
        self.records = []
        names = ast.literal_eval(str(bridge.getMetadata(False, "names")))
        self.detector = (card_geometry, DeviceSession(bridge), names)
        alphabet = str(bridge.getMetadata(True, "character"))
        self.alphabet = [""] + alphabet.splitlines() + [" "]
        with np.load(io.BytesIO(base64.b64decode(templates)), allow_pickle=False) as data:
            self.model = GlyphModel(*(list(zip(data[key + "_labels"].tolist(), data[key + "_patterns"]))
                                      for key in ("rank", "suit", "joker_art")))
        self.engine = (self.model, locate_hand, card_display_mode, read_played_rows)

    def read_level_crop(self, crop, **kwargs):
        target_width = max(320, int(48 * crop.shape[1] / crop.shape[0]))
        width = min(target_width, math.ceil(48 * crop.shape[1] / crop.shape[0]))
        tensor = np.zeros((3, 48, target_width), dtype="<f4")
        tensor[:, :, :width] = cv2.resize(crop, (width, 48)).transpose(2, 0, 1) / 127.5 - 1
        raw = self.bridge.runTensor(True, 48, target_width, base64.b64encode(tensor).decode("ascii"))
        scores = np.frombuffer(base64.b64decode(str(raw)), dtype="<f4").reshape(-1, len(self.alphabet))
        labels = scores.argmax(axis=1)
        letters, confidences = [], []
        previous = 0
        for index, label in enumerate(labels):
            if label != previous and label:
                letters.append(self.alphabet[label])
                confidences.append(float(scores[index, label]))
            previous = label
        return ([("".join(letters), sum(confidences) / len(confidences))] if letters else []), None

    def capture(self, encoded_jpeg, opening):
        if not opening and not self.records:
            return json.dumps({"status": "请先采集开局"})
        if opening:
            self.records = []
        # Inject Android inference in place of the server sessions. Recognition and
        # accounting still run the same source staged from the repository.
        rules.detector = lambda: self.detector
        rules.opening_glyph_engine = lambda: self.engine
        rules.level_reader = lambda: self.read_level_crop
        rules.HTTPException = lambda code, message: ValueError(message)
        first = self.records[0]["recognition"]["opening_probe"] if self.records else {}
        result = rules.recognize_frame(
            SimpleNamespace(headers={"content-type": "image/jpeg"}),
            base64.b64decode(encoded_jpeg),
            opening=opening, compare_table=not opening,
            game_level=first.get("level"), opening_grid=first.get("grid"),
        )
        self.records.append({"turn": len(self.records), "recognition": result})
        tracking = summarize_probe(self.records)
        return json.dumps({
            "status": "开局未通过检查" if not tracking or not tracking["initialized"] else "记牌中",
            "tracking": tracking,
            "turn": len(self.records) - 1,
        }, ensure_ascii=False)
