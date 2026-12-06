"""Create a YOLO dataset with provisional labels, leaving the collected test split untouched."""

import argparse
import ast
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from infer_onnx import decode, model_input_size, preprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path)
    parser.add_argument("teacher", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    capture_root = args.captures.resolve() / "train"
    output = args.output.resolve()
    games = sorted(path for path in capture_root.glob("game_*") if path.is_dir())
    if len(games) < 2:
        parser.error("need at least two training games for a game-level validation split")
    validation = set(games[4::5] or games[-1:])
    output.mkdir(parents=True)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(args.teacher), options, providers=["CPUExecutionProvider"])
    size = model_input_size(session)
    names = ast.literal_eval(session.get_modelmeta().custom_metadata_map["names"])
    cv2.setNumThreads(1)
    counts = {"train": 0, "val": 0}
    index = []
    for game in games:
        split = "val" if game in validation else "train"
        images, labels = (output / kind / split for kind in ("images", "labels"))
        images.mkdir(parents=True, exist_ok=True)
        labels.mkdir(parents=True, exist_ok=True)
        for source in sorted(game.glob("*.png")):
            if source.stem.endswith(("_ad", "_settlement", "_ending", "_lobby", "_waiting_attention", "_unrecognized_menu")):
                continue
            image = cv2.imdecode(np.fromfile(source, dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                continue
            tensor, ratio, padding = preprocess(image, size)
            raw = session.run(None, {session.get_inputs()[0].name: tensor})[0]
            boxes = decode(raw, image.shape, ratio, padding, .60, input_size=size, agnostic_nms=True)
            if not boxes:
                continue
            key = game.name + "_" + source.stem
            h, w = image.shape[:2]
            rows = []
            for box in boxes:
                x1, y1, x2, y2 = box["xyxy"]
                rows.append(f"{box['class_id']} {(x1+x2)/(2*w):.6f} {(y1+y2)/(2*h):.6f} {(x2-x1)/w:.6f} {(y2-y1)/h:.6f}")
            frame = cv2.resize(image, (960, round(h * 960 / w)), interpolation=cv2.INTER_AREA)
            ok, jpeg = cv2.imencode(".jpg", frame)
            if not ok:
                continue
            (images / (key + ".jpg")).write_bytes(jpeg.tobytes())
            (labels / (key + ".txt")).write_text("\n".join(rows) + "\n", encoding="utf-8")
            index.append({"image": str(source), "split": split, "cards": len(rows), "label_source": "teacher"})
            counts[split] += 1
        print(game.name, counts, flush=True)
    if not all(counts.values()):
        raise RuntimeError("both splits must contain labeled images")
    (output / "data.yaml").write_text(json.dumps({"path": output.as_posix(), "train": "images/train",
        "val": "images/val", "names": names}, ensure_ascii=False), encoding="utf-8")
    (output / "provenance.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
