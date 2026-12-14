"""Benchmark geometry and glyph recognition against manual opening hands."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from src.api.mobile_assist import detect_cards, detector, read_levels

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "card-recognition" / "scripts"))

from card_corners import locate_hand
from card_display_mode import card_display_mode
from hand_glyph_model import GlyphModel, label_samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=ROOT / "dataset-capture/annotations/opening-hands-v1.jsonl")
    parser.add_argument("--output", type=Path, required=True)
    model_args = parser.add_mutually_exclusive_group()
    model_args.add_argument("--export-model", type=Path)
    model_args.add_argument("--model", type=Path, help="Evaluate an existing model without fitting templates.")
    args = parser.parse_args()
    engine, session, names = detector()
    cv = engine.cv2
    examples = []
    for line in args.labels.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        path = ROOT / row["image"]
        data = path.read_bytes()
        if sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"Image no longer matches annotation: {path}")
        image = cv.imdecode(engine.np.frombuffer(data, dtype=engine.np.uint8), cv.IMREAD_COLOR)
        examples.append((image, cv.cvtColor(image, cv.COLOR_BGR2RGB), row))
    model = (GlyphModel.load(args.model) if args.model else
             label_samples((rgb, row) for _, rgb, row in examples if row["split"] == "train"))
    if args.export_model:
        model.save(args.export_model)
        model = GlyphModel.load(args.export_model)
    print(f"Trained with {len(model.rank_samples)} rank and {len(model.suit_samples)} suit templates")
    report = []
    for image, rgb, row in examples:
        detections = detect_cards(engine, session, names, image)
        grid, corners = locate_hand(rgb, [item["xyxy"] for item in detections])
        level = read_levels(image)["current"]
        mode = card_display_mode(rgb)
        width = image.shape[1] * .0644
        readings = model.read_hand(rgb, corners, width, level)
        expected = row["hand"]
        paired = set()
        matched = correct = 0
        errors = []
        for card in expected:
            x, y = card["corner"]
            options = [(abs(a - x) + abs(b - y), i) for i, (a, b) in enumerate(corners)
                       if i not in paired and abs(a-x) <= width*.08 and abs(b-y) <= width*.08]
            if options:
                _, i = min(options)
                matched += 1
                paired.add(i)
                actual = readings[i]
            else:
                actual = None
            if actual == card["code"]:
                correct += 1
            else:
                errors.append({"corner": [x, y], "expected": card["code"], "actual": actual})
        exact = Counter(readings) == Counter(card["code"] for card in expected)
        result = {"image": row["image"], "split": row["split"], "actual_mode": mode, "level": level,
                  "level_correct": level == row["level"], "detected_corners": len(corners),
                  "matched_corners": matched, "correct_cards_at_corner": correct,
                  "whole_hand_correct": exact, "unknown_cards": readings.count(None), "errors": errors}
        report.append(result)
        print(row["split"], mode, row["game"], f"corners {len(corners)}/{matched}",
              f"cards {correct}/27", "level", level, flush=True)
    with args.output.open("w", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
