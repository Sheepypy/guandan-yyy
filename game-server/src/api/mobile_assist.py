"""Screen recognition shared by the computer monitor and Android app."""

import ast
import importlib.util
import os
import sys
from collections import Counter
from functools import lru_cache
from itertools import product
from pathlib import Path
from time import perf_counter

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from ..guandan.engine.types import DIGITAL
from ..guandan.engine.python_rules import first_actions, straight_rank_sequences

router = APIRouter(tags=["mobile"])
DETECTOR = Path(os.getenv("CARD_DETECTOR_DIR", Path(__file__).resolve().parents[3] / "card-recognition"))


@lru_cache(maxsize=1)
def detector():
    spec = importlib.util.spec_from_file_location("card_detector", DETECTOR / "scripts/infer_onnx.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    options = module.ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = module.ort.InferenceSession(
        str(DETECTOR / "artifacts/card_model.onnx"), sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    names = ast.literal_eval(session.get_modelmeta().custom_metadata_map["names"])
    return module, session, names


def card_id(label: str) -> str:
    jokers = {"小王": "SB", "大王": "HR", "SJ": "SB", "BJ": "HR"}
    if label in jokers:
        return jokers[label]
    suit = {"♠": "S", "♥": "H", "♣": "C", "♦": "D"}.get(label[-1:])
    return suit + label[:-1].replace("10", "T") if suit else label


def hand_detections(detections, width, height):
    """Find hand columns by following cards stacked above the bottom row."""
    hand = {i for i, d in enumerate(detections)
            if d["xyxy"][1] >= height * .66 and d["xyxy"][3] >= height * .85}
    while True:
        previous = len(hand)
        for i, item in enumerate(detections):
            if i in hand:
                continue
            x1, y1, x2, y2 = item["xyxy"]
            for j in tuple(hand):
                bx1, by1, bx2, _ = detections[j]["xyxy"]
                if abs((x1 + x2 - bx1 - bx2) / 2) <= width * .018 and abs(y2 - by1) <= height * .025 and y1 < by1:
                    hand.add(i)
                    break
        if len(hand) == previous:
            return hand


def suppress_duplicate_cards(detections, image, names, np):
    """Keep one class per overlapping box, preferring the visible ink colour."""
    remaining = sorted(detections, key=lambda d: d["confidence"], reverse=True)
    result = []
    while remaining:
        first = remaining.pop(0)
        x1, y1, x2, y2 = first["xyxy"]
        group, rest = [first], []
        for item in remaining:
            a, b, c, d = item["xyxy"]
            intersection = max(0, min(x2, c) - max(x1, a)) * max(0, min(y2, d) - max(y1, b))
            union = (x2 - x1) * (y2 - y1) + (c - a) * (d - b) - intersection
            (group if union and intersection / union >= .75 else rest).append(item)
        remaining = rest
        # The upper left of a card contains the rank/suit ink. A coloured-ink
        # check can disambiguate overlapping red and black class predictions.
        crop = image[max(0, int(y1)):min(image.shape[0], int(y1 + min(65, (y2-y1)*.8))),
                     max(0, int(x1)):min(image.shape[1], int(x1 + min(110, (x2-x1)*.7)))]
        if crop.size:
            b, g, r = (crop[:, :, i].astype(np.int32) for i in range(3))
            red = ((r > 80) & (r * 100 > g * 135) & (r * 100 > b * 125)).mean() > .035
            matching = [item for item in group if names[item["class_id"]][-1:] in
                        (("♥", "♦") if red else ("♠", "♣"))]
            if matching:
                first = matching[0]
        result.append(first)
    return result


@lru_cache(maxsize=1)
def level_reader():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def read_levels(image):
    """Read the two team level indicators in the supported game layout."""
    height, width = image.shape[:2]
    def read_pair(top, round_bounds):
        levels = []
        pixel = round if round_bounds else int
        for side in range(2):
            crop = image[pixel(top * height):pixel(.105 * height),
                         pixel((.095 + side * .041) * width):pixel((.132 + side * .041) * width)]
            if not crop.size:
                levels.append(None)
                continue
            found, _ = level_reader()(crop, use_det=False, use_cls=False)
            rank = None
            if found:
                text, confidence = found[0]
                candidate = text.upper().replace("10", "T").strip()
                if len(candidate) == 1 and candidate in "23456789TJQKA" and confidence >= .75:
                    rank = candidate
            levels.append(rank)
        return levels

    ours, theirs = read_pair(.047, False)
    if not ours or not theirs:
        retry_ours, retry_theirs = read_pair(.042, True)
        if retry_ours and retry_ours == retry_theirs and ours in (None, retry_ours) and theirs in (None, retry_theirs):
            ours, theirs = retry_ours, retry_theirs
    return {"ours": ours, "theirs": theirs, "current": ours if ours and ours == theirs else None}


@router.get("/health")
def health():
    return {"ok": True, "detector": DETECTOR.is_dir()}


@router.get("/ready")
def readiness():
    checks = {}
    for name, load in (("detector", detector), ("glyph_model", opening_glyph_engine), ("level_ocr", level_reader)):
        try:
            if load() is None:
                raise RuntimeError("model unavailable")
            checks[name] = {"ready": True}
        except Exception as error:
            checks[name] = {"ready": False, "error": str(error)}
    ready = all(check["ready"] for check in checks.values())
    return JSONResponse({"ready": ready, "checks": checks}, status_code=200 if ready else 503)


def has_level_badge(module, image, box):
    x1, y1, x2, y2 = map(int, box)
    width = x2 - x1
    crop = image[max(0, y1):min(y2, y1 + int(width * .34)),
                 max(0, x1 + int(width * .74)):x1 + int(width * .98)]
    if not crop.size:
        return False
    hue, saturation, value = module.cv2.split(module.cv2.cvtColor(crop, module.cv2.COLOR_BGR2HSV))
    green = (hue >= 35) & (hue <= 85) & (saturation >= 45) & (value >= 100)
    return float(green.mean()) >= .28


def detect_cards(module, session, names, image, level=None):
    tensor, ratio, padding = module.preprocess(image)
    raw = session.run(None, {session.get_inputs()[0].name: tensor})[0]

    def decode(confidence):
        items = module.decode(raw, image.shape, ratio, padding, confidence=confidence)
        return suppress_duplicate_cards(items, image, names, module.np)

    normal = decode(.4)
    if not level:
        return normal
    height, width = image.shape[:2]
    normal_hand = hand_detections(normal, width, height)
    if len(normal_hand) >= 27:
        return normal
    candidates = []
    for item in decode(.025):
        label = card_id(names[item["class_id"]])
        if item["confidence"] >= .4 or label not in DIGITAL or label[1:] != level:
            continue
        x, y, _, _ = item["xyxy"]
        if y < height * .40 or any(
            abs(x - known["xyxy"][0]) < width * .014 and abs(y - known["xyxy"][1]) < height * .033
            for known in normal + candidates
        ):
            continue
        if has_level_badge(module, image, item["xyxy"]):
            candidates.append(item)
    combined = normal + candidates
    hand_indices = hand_detections(combined, width, height)
    recovered = [item for i, item in enumerate(combined) if i >= len(normal) and i in hand_indices]
    hand = Counter(card_id(names[combined[i]["class_id"]]) for i in hand_indices)
    if len(hand_indices) > 27 or hand - Counter({card: 2 for card in DIGITAL}):
        return normal
    return normal + recovered


def played_seat(box, width, height):
    x1, y1, x2, y2 = box
    x, y = (x1 + x2) / (2 * width), (y1 + y2) / (2 * height)
    if .13 <= y <= .56:
        if .10 <= x < .36:
            return "left"
        if .64 < x <= .90:
            return "right"
        if .36 <= x <= .64 and y <= .48:
            return "opposite"
    if .32 <= x <= .68 and .49 <= y <= .69:
        return "self"
    return None


@lru_cache(maxsize=1)
def opening_glyph_engine():
    model_path = Path(os.environ.get("CARD_GLYPH_MODEL", DETECTOR / "artifacts" / "opening-glyph-model-v3.npz"))
    if not model_path.is_file():
        return None
    scripts = str(DETECTOR / "scripts")
    if scripts not in sys.path:
        sys.path.append(scripts)
    from card_corners import locate_hand
    from card_display_mode import card_display_mode
    from hand_glyph_model import GlyphModel
    from played_card_corners import read_played_rows

    return GlyphModel.load(model_path), locate_hand, card_display_mode, read_played_rows


def inspect_opening(module, image, detections, level, opening_grid=None, read_hand=None):
    engine = opening_glyph_engine()
    if engine is None:
        return None
    model, locate_hand, card_display_mode, _ = engine
    rgb = module.cv2.cvtColor(image, module.cv2.COLOR_BGR2RGB)
    grid, corners = locate_hand(rgb, [item["xyxy"] for item in detections], opening_grid)
    width = image.shape[1] * .0644
    cards = (read_hand or model.read_hand)(rgb, corners, width, level)
    known = [card for card in cards if card is not None]
    valid = (len(corners) == len(known) == 27 and level is not None
             and not (Counter(known) - Counter({card: 2 for card in DIGITAL})))
    result = {"mode": card_display_mode(rgb), "corners": len(corners), "hand": known,
              "unknown": cards.count(None), "level": level, "valid": valid}
    if grid is not None:
        height, image_width = image.shape[:2]
        result["grid"] = {
            "baseline": grid.anchor[1] / height,
            "column_step": grid.column_step / image_width,
            "row_step": grid.row_step / height if grid.row_step else None,
        }
    return result


def inspect_plays(rgb, level):
    engine = opening_glyph_engine()
    if engine is None:
        return None
    model, _, _, read_played_rows = engine
    return read_played_rows(rgb, model, level)


def legal_occluded_cards(cards, missing_suits, level):
    """Return the exact cards that all plausible legal combinations agree on."""
    missing = [index for index, card in enumerate(cards) if card is None]
    if not missing or len(missing) > 2 or (len(missing) == 2 and None in missing_suits):
        return {}
    options = [
        [code for code in DIGITAL if suit is None or (code[0] == suit and code not in ("HR", "SB"))]
        for suit in missing_suits
    ]
    possible = None
    wild = "H" + level
    for replacement in product(*options):
        candidate = list(cards)
        for index, code in zip(missing, replacement):
            candidate[index] = code
        if max(Counter(candidate).values()) > 2:
            continue
        for pattern, _, action_cards in first_actions(candidate, current_rank=level):
            if len(action_cards) != len(candidate):
                continue
            if pattern in ("Straight", "StraightFlush"):
                # The played row shows the sequence in rank order.
                if not any(
                    all(card == wild or card[1] == rank for card, rank in zip(candidate, order))
                    for sequence in straight_rank_sequences(level)
                    for order in (sequence, sequence[::-1])
                ):
                    continue
            if possible is None:
                possible = [{code} for code in replacement]
            else:
                for codes, code in zip(possible, replacement):
                    codes.add(code)
            if all(len(codes) > 1 for codes in possible):
                return {}
            break
    return {index: next(iter(codes)) for index, codes in zip(missing, possible or []) if len(codes) == 1}


def recover_occluded_plays(rgb, plays, level):
    from played_card_corners import played_corners

    if level not in set("23456789TJQKA"):
        return []
    recovered = []
    geometry = None
    for seat, cards in plays.items():
        missing = [index for index, card in enumerate(cards) if card is None]
        if not 1 <= len(missing) <= 2 or len(cards) < 2 or len(missing) == len(cards):
            continue
        if geometry is None:
            geometry = played_corners(rgb)
        points, width = geometry[seat]
        model = opening_glyph_engine()[0]
        suits = [model.read_played_suit(rgb, points[index], width) for index in missing]
        corrections = legal_occluded_cards(cards, suits, level)
        for index, code in corrections.items():
            cards[index] = code
        if corrections:
            recovered.append(seat)
    return recovered


@router.post("/recognize")
def recognize(request: Request, frame: bytes = __import__("fastapi").Body(media_type="image/jpeg"), opening: bool = False, compare_table: bool = False, game_level: str | None = None):
    return recognize_frame(request, frame, opening, compare_table, game_level)


def recognize_frame(request, frame, opening=False, compare_table=False, game_level=None, opening_grid=None,
                    timings=None, read_frame_levels=None, read_hand=None, table_only=False):
    timings = timings if timings is not None else {}
    table_only = table_only and compare_table and not opening
    started = perf_counter()
    if request.headers.get("content-type") != "image/jpeg" or not 0 < len(frame) <= 4_000_000:
        raise HTTPException(400, "截图格式或大小不支持")
    try:
        module, session, names = detector()
    except Exception as error:  # noqa: BLE001 - surfaced to the phone as-is
        raise HTTPException(503, f"识别模型不可用：{error}") from error
    image = module.cv2.imdecode(module.np.frombuffer(frame, dtype=module.np.uint8), module.cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(422, "无法解码截图")
    means, deviations = module.cv2.meanStdDev(image)
    variance = module.np.mean(deviations ** 2) + module.np.var(means)
    if variance < 9:
        raise HTTPException(422, "截图为空或画面受保护（可能开启了安全截屏）")
    timings["decode_validate_ms"] = round((perf_counter() - started) * 1000, 1)
    started = perf_counter()
    levels = (read_frame_levels or read_levels)(image)
    timings["level_ocr_ms"] = round((perf_counter() - started) * 1000, 1)
    started = perf_counter()
    level = levels["current"]
    if compare_table and game_level in set("23456789TJQKA") and (read_frame_levels is None or level is None):
        level = game_level
    height, width = image.shape[:2]
    result = {"levels": levels, "width": width, "height": height}
    if not table_only:
        detections = detect_cards(module, session, names, image, level)
        timings["card_detection_ms"] = round((perf_counter() - started) * 1000, 1)
        hand, table = [], []
        last_plays = {seat: [] for seat in ("self", "right", "opposite", "left")}
        hand_indices = hand_detections(detections, width, height)
        for index, item in sorted(enumerate(detections), key=lambda pair: (pair[1]["xyxy"][0], pair[1]["xyxy"][1])):
            label = card_id(names[item["class_id"]])
            if label not in DIGITAL:
                continue
            target = hand if index in hand_indices else table
            target.append(label)
            if index not in hand_indices:
                seat = played_seat(item["xyxy"], width, height)
                if seat is not None:
                    last_plays[seat].append(label)
        result.update(hand=hand, table=table, last_plays=last_plays)
    if opening:
        try:
            started = perf_counter()
            probe = inspect_opening(module, image, detections, levels["current"], read_hand=read_hand)
            timings["hand_ms"] = round((perf_counter() - started) * 1000, 1)
            if probe is not None:
                result["opening_probe"] = probe
        except Exception as error:
            result["opening_probe"] = {"error": str(error)}
    if compare_table:
        try:
            started = perf_counter()
            rgb = module.cv2.cvtColor(image, module.cv2.COLOR_BGR2RGB)
            plays = inspect_plays(rgb, level)
            timings["table_ms"] = round((perf_counter() - started) * 1000, 1)
            if plays is not None:
                from played_card_corners import read_table_states

                started = perf_counter()
                states = read_table_states(rgb)
                recovered = recover_occluded_plays(rgb, plays, level)
                timings["table_states_rules_ms"] = round((perf_counter() - started) * 1000, 1)
                result["table_probe"] = {"plays": plays, "states": states, "inferred_plays": recovered}
                if not table_only:
                    started = perf_counter()
                    hand_probe = inspect_opening(module, image, detections, level, opening_grid, read_hand)
                    timings["hand_ms"] = round((perf_counter() - started) * 1000, 1)
                    if hand_probe and hand_probe["mode"] == "normal" and hand_probe["corners"] and not hand_probe["unknown"]:
                        result["table_probe"]["hand"] = hand_probe["hand"]
        except Exception as error:
            result["table_probe"] = {"error": str(error)}
    return result
