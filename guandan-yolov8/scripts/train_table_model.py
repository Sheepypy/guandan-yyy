"""Train a compact card detector from scratch on the prepared table dataset."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import torch
from torch import nn
from torch.utils.data import Dataset, DataLoader

from infer_onnx import preprocess

STRIDE = 8


def block(cin, cout, stride=1):
    return nn.Sequential(nn.Conv2d(cin, cout, 3, stride, 1, bias=False),
                         nn.BatchNorm2d(cout), nn.SiLU())


class TableDetector(nn.Module):
    def __init__(self, classes):
        super().__init__()
        self.layers = nn.Sequential(block(3, 16, 2), block(16, 24, 2), block(24, 48, 2),
                                    block(48, 64), block(64, 64), block(64, 64),
                                    nn.Conv2d(64, 5 + classes, 1))

    def forward(self, image):
        return self.layers(image)


class Captures(Dataset):
    def __init__(self, root, split, size):
        self.images = sorted((root / "images" / split).glob("*.jpg"))
        self.size = size
        if not self.images:
            raise ValueError(f"No images in {split}")

    def __len__(self):
        return len(self.images)

    def __getitem__(self, index):
        path = self.images[index]
        image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        tensor, scale, (left, top) = preprocess(image, self.size)
        height, width = image.shape[:2]
        grid = self.size // STRIDE
        boxes = np.zeros((4, grid, grid), dtype=np.float32)
        labels = np.full((grid, grid), -1, dtype=np.int64)
        for row in (path.parents[2] / "labels" / path.parent.name / path.with_suffix(".txt").name).read_text().splitlines():
            label, x, y, w, h = map(float, row.split())
            gx = (x * width * scale + left) / STRIDE
            gy = (y * height * scale + top) / STRIDE
            col, line = int(gx), int(gy)
            if 0 <= col < grid and 0 <= line < grid and labels[line, col] < 0:
                labels[line, col] = int(label)
                boxes[:, line, col] = gx - col, gy - line, np.log(w * width * scale / STRIDE), np.log(h * height * scale / STRIDE)
        return tensor[0], boxes, labels


def run_epoch(model, loader, optimizer=None):
    model.train(optimizer is not None)
    loss_total = correct = positives = 0
    for images, boxes, labels in loader:
        out = model(images)
        mask = labels >= 0
        locations = out[:, 1:5].permute(0, 2, 3, 1)[mask]
        classes = out[:, 5:].permute(0, 2, 3, 1)[mask]
        if not mask.any():
            continue
        targets = boxes.permute(0, 2, 3, 1)[mask]
        objectness = nn.functional.binary_cross_entropy_with_logits(out[:, 0], mask.float(), reduction="none")
        loss = (objectness[mask].mean() + objectness[~mask].mean()
                + nn.functional.smooth_l1_loss(locations, targets)
                + nn.functional.cross_entropy(classes, labels[mask]))
        if optimizer is not None:
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
        loss_total += loss.item()
        correct += (classes.argmax(1) == labels[mask]).sum().item()
        positives += mask.sum().item()
    return {"loss": round(loss_total / len(loader), 4), "class_accuracy_on_labeled_cells": round(correct / max(positives, 1), 4)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--size", type=int, default=320)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    torch.set_num_threads(4)
    torch.manual_seed(42)
    names = json.loads((args.dataset / "data.yaml").read_text(encoding="utf-8"))["names"]
    train = DataLoader(Captures(args.dataset, "train", args.size), batch_size=12, shuffle=True)
    val = DataLoader(Captures(args.dataset, "val", args.size), batch_size=12)
    model = TableDetector(len(names))
    optimizer = torch.optim.AdamW(model.parameters(), lr=.002)
    metrics = []
    best = float("inf")
    for epoch in range(args.epochs):
        training = run_epoch(model, train, optimizer)
        with torch.no_grad():
            validation = run_epoch(model, val)
        row = {"epoch": epoch + 1, "train": training, "pseudo_validation": validation}
        metrics.append(row)
        print(json.dumps(row), flush=True)
        (args.output / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
        if validation["loss"] < best:
            best = validation["loss"]
            torch.jit.script(model.eval()).save(str(args.output / "table-detector.pt"))
            (args.output / "model.json").write_text(json.dumps(
                {"names": names, "input_size": args.size, "stride": STRIDE, "best_epoch": epoch + 1},
                ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
