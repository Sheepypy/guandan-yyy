"""Inspect the new detector on screenshots outside its training set."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import torch

from infer_onnx import preprocess


def predict(model, settings, image, threshold):
    tensor, ratio, (left, top) = preprocess(image, settings["input_size"])
    stride = settings["stride"]
    with torch.inference_mode():
        out = model(torch.from_numpy(tensor))[0]
        score, label = out[5:].softmax(0).max(0)
        score *= out[0].sigmoid()
    positions = torch.nonzero(score >= threshold).tolist()
    boxes, scores, labels = [], [], []
    for row, col in positions:
        dx, dy, log_w, log_h = out[1:5, row, col].tolist()
        w, h = np.exp(np.clip([log_w, log_h], -3, 5)) * stride / ratio
        cx, cy = ((col + dx) * stride - left) / ratio, ((row + dy) * stride - top) / ratio
        boxes.append([float(cx-w/2), float(cy-h/2), float(w), float(h)])
        scores.append(float(score[row, col]))
        labels.append(int(label[row, col]))
    return [
        {"label": settings["names"][str(labels[i])], "confidence": round(scores[i], 4), "xywh": boxes[i]}
        for i in np.asarray(cv2.dnn.NMSBoxes(boxes, scores, threshold, .45)).reshape(-1)
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_dir", type=Path)
    parser.add_argument("images", type=Path, nargs="+")
    parser.add_argument("--confidence", type=float, default=.4)
    args = parser.parse_args()
    torch.set_num_threads(4)
    settings = json.loads((args.model_dir / "model.json").read_text(encoding="utf-8"))
    model = torch.jit.load(str(args.model_dir / "table-detector.pt"), map_location="cpu").eval()
    for path in args.images:
        image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"Could not decode {path}")
        boxes = predict(model, settings, image, args.confidence)
        print(json.dumps({"image": str(path), "detections": boxes}, ensure_ascii=True))


if __name__ == "__main__":
    main()
