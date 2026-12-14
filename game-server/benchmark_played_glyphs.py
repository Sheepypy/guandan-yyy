"""Compare both table recognizers against manually labeled screenshots."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from starlette.requests import Request

from src.api.mobile_assist import detector, recognize

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LABELS = ROOT / "dataset-capture/annotations/table-plays-v1.jsonl"


def check(expected, observed):
    matched = {seat: Counter(cards) == Counter(observed.get(seat, []))
               for seat, cards in expected.items()}
    return {"seats": matched, "frame": all(matched.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels", type=Path, default=DEFAULT_LABELS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cv = detector()[0].cv2
    request = Request({"type": "http", "headers": [(b"content-type", b"image/jpeg")]})
    report = []
    for line in args.labels.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        path = ROOT / row["image"]
        if sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"Image no longer matches annotation: {path}")
        image = cv.imdecode(np.fromfile(path, dtype=np.uint8), cv.IMREAD_COLOR)
        ok, jpeg = cv.imencode(".jpg", image)
        if not ok:
            raise ValueError(f"Unable to encode: {path}")
        result = recognize(request, jpeg.tobytes(), compare_table=True)
        probe = result["table_probe"]["plays"]
        complete = {seat: cards for seat, cards in probe.items() if cards and all(cards)}
        expected = row["visible_plays"]
        old = check(expected, result["last_plays"])
        new = check(expected, complete)
        report.append({"image": row["image"], "split": row["split"], "expected": expected,
                       "baseline": result["last_plays"], "candidate": probe,
                       "candidate_committed": complete, "baseline_correct": old, "candidate_correct": new})
        print(row["split"], path.name, f"baseline {sum(old['seats'].values())}/4",
              f"candidate {sum(new['seats'].values())}/4", flush=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
