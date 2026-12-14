"""Run the mobile recognizer over one game folder without changing its images."""

import argparse
import json
from pathlib import Path

from starlette.requests import Request

from src.api.card_tracking import summarize_game
from src.api.mobile_assist import detector, recognize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    images = sorted(args.game.glob("*.png"))
    openings = [image for image in images if image.stem == "opening" or image.stem.endswith("_opening")]
    if len(openings) != 1:
        parser.error(f"expected one opening image, found {len(openings)}")
    module, _, _ = detector()
    request = Request({"type": "http", "headers": [(b"content-type", b"image/jpeg")]})
    records = []
    for turn, path in enumerate([openings[0], *(image for image in images if image != openings[0])]):
        row = {"turn": turn, "path": str(path.resolve())}
        try:
            image = module.cv2.imdecode(module.np.fromfile(str(path), dtype=module.np.uint8), module.cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("截图无法解码")
            ok, jpeg = module.cv2.imencode(".jpg", image)
            if not ok:
                raise ValueError("截图无法编码")
            row["recognition"] = recognize(request, jpeg.tobytes())
        except Exception as error:
            row["error"] = getattr(error, "detail", str(error))
        records.append(row)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump({"records": records, "tracking": summarize_game(records)}, output, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
