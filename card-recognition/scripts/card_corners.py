"""Locate the visible upper-left corners of stacked hand cards."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


def hand_corners(image: np.ndarray, bottom_anchor: tuple[float, float],
                 column_step: float, row_step: float) -> list[tuple[int, int]]:
    """Walk the hand grid, validating each corner against its local card edge.

    Anchor and spacing are in source pixels. Calibrate them for the game layout
    before calling. A corner's location, rather than its label, identifies the card.
    """
    if min(column_step, row_step) < 12:
        raise ValueError("Invalid hand grid spacing")
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY).astype(np.float32)
    height, width = gray.shape
    white = image.min(axis=2) > 145
    x0, y0 = bottom_anchor
    radius = max(1, round(column_step * .035))

    def corner(px, py):
        best = None
        score = 39.
        for y in range(round(py) - radius, round(py) + radius + 1):
            for x in range(round(px) - radius, round(px) + radius + 1):
                left, right = x + round(column_step * .05), x + round(column_step * .27)
                top, bottom = y + round(column_step * .035), y + round(column_step * .105)
                if not (0 <= left < right <= width and y - 2 * radius >= 0 and bottom <= height):
                    continue
                inside = gray[top:bottom, left:right]
                above = gray[y - 2 * radius:y - 1, left:right]
                contrast = float(inside.mean() - above.mean())
                if contrast <= score:
                    continue
                # Only check paper and the median for a potential new best corner.
                paper = white[top:bottom, x + round(column_step * .28):x + round(column_step * .58)]
                if paper.size and paper.mean() >= .55 and np.median(inside) >= 175:
                    score, best = contrast, (x, y)
        return best

    found = []
    # The hand occupies contiguous columns, each stacked upward from the baseline.
    for direction in (0, -1, 1):
        index = direction
        while 0 <= x0 + index * column_step < width:
            x = x0 + index * column_step
            base = corner(x, y0)
            if base is None:
                break
            found.append(base)
            for depth in range(1, 8):
                candidate = corner(x, y0 - depth * row_step)
                if candidate is None:
                    break
                found.append(candidate)
            if direction == 0:
                break
            index += direction
    return sorted(found)

@dataclass(frozen=True)
class HandGrid:
    anchor: tuple[float, float]
    column_step: float
    row_step: float | None


def _lattice(values, step):
    centers = np.asarray(sorted(set(values)), dtype=np.float64)
    if len(centers) < 2:
        return float(centers[0]), step
    index = np.rint((centers - centers[0]) / step)
    pitch, origin = np.polyfit(index, centers, 1)
    if not .88 * step <= pitch <= 1.12 * step:
        return float(centers[0]), step
    return float(origin), float(pitch)


def calibrate_hand_grid(boxes, width: int, height: int) -> HandGrid | None:
    """Estimate grid spacing from geometry-only detector proposals on this frame."""
    bottom = [box for box in boxes if .63 * height < box[1] < .8 * height
              and .83 * height < box[3] < .94 * height
              and .03 * width < box[2] - box[0] < .10 * width]
    if len(bottom) < 3:
        return None
    base_y = float(np.median([box[1] for box in bottom]))
    bottom = [box for box in bottom if abs(box[1] - base_y) < height * .013]
    if len(bottom) < 3:
        return None
    xs = sorted(box[0] for box in bottom)
    typical_width = float(np.median([box[2] - box[0] for box in bottom]))
    dxs = [b - a for a, b in zip(xs, xs[1:]) if typical_width * .72 < b - a < typical_width * 1.2]
    if len(dxs) < 2:
        return None
    base_x, dx = _lattice(xs, float(np.median(dxs)))

    ys = [box[1] for box in boxes if .36 * height < box[1] < base_y
          and .55 * dx < box[2] - box[0] < 1.35 * dx
          and abs((box[0] - base_x) / dx - round((box[0] - base_x) / dx)) < .12]
    offsets = sorted(base_y - y for y in ys if base_y - y > .045 * height)
    if not offsets:
        return HandGrid((base_x, base_y), dx, None)
    first = [offset for offset in offsets if .045 * height <= offset <= .10 * height]
    if not first:
        return HandGrid((base_x, base_y), dx, None)
    dy = float(np.median(first))
    inliers = [(round(offset / dy), offset) for offset in offsets
               if abs(offset / dy - round(offset / dy)) < .20]
    if inliers:
        dy = sum(index * offset for index, offset in inliers) / sum(index * index for index, _ in inliers)
    return HandGrid((base_x, base_y), dx, dy)


def locate_hand(image_rgb: np.ndarray, boxes, opening_grid=None) -> tuple[HandGrid | None, list[tuple[int, int]]]:
    height, width = image_rgb.shape[:2]
    grid = calibrate_hand_grid(boxes, width, height)
    if opening_grid:
        baseline = opening_grid["baseline"] * height
        column_step = opening_grid["column_step"] * width
        row_ratio = opening_grid["row_step"]
        row_step = row_ratio * height if row_ratio else None
        # The whole hand recenters as columns disappear. Reuse its spacing,
        # but anchor it to a card on the current frame's bottom row.
        candidates = [(box[0], box[1]) for box in boxes if abs(box[1] - baseline) < .018 * height
                      and .83 * height < box[3] < .94 * height
                      and .03 * width < box[2] - box[0] < .10 * width]
        if grid is not None:
            row_step = row_step or grid.row_step
            anchors = [grid.anchor]
        else:
            # One representative bottom card is enough to walk the hand in
            # both directions. Keep one backup for an imprecise detector box.
            candidates.sort(key=lambda point: abs(point[0] - width / 2))
            anchors = candidates[:2]
        for anchor in anchors:
            corners = hand_corners(image_rgb, anchor, column_step, row_step or height)
            if corners:
                return HandGrid(anchor, column_step, row_step), corners
    if grid is None:
        return None, []
    if grid.row_step is None:
        # A flat hand has no observable vertical pitch. Scan the baseline only.
        return grid, hand_corners(image_rgb, grid.anchor, grid.column_step, height)
    return grid, hand_corners(image_rgb, grid.anchor, grid.column_step, grid.row_step)
