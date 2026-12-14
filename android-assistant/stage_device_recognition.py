import ast
from pathlib import Path
from shutil import copyfile
import sys

repo, out, level_model = map(Path, sys.argv[1:])
scripts = repo / "card-recognition/scripts"
server = repo / "game-server/src"
python = out / "python"
assets = out / "assets"
python.mkdir(parents=True, exist_ok=True)
assets.mkdir(parents=True, exist_ok=True)

for name in ("card_corners", "card_display_mode", "card_glyphs",
             "hand_glyph_model", "played_card_corners"):
    copyfile(scripts / (name + ".py"), python / (name + ".py"))
for name in ("card_model.onnx", "opening-glyph-model-v3.npz"):
    copyfile(scripts.parent / "artifacts" / name, assets / name)
copyfile(level_model, assets / "level_rec.onnx")

for name in ("types", "python_rules"):
    target = python / "src/guandan/engine" / (name + ".py")
    target.parent.mkdir(parents=True, exist_ok=True)
    copyfile(server / "guandan/engine" / (name + ".py"), target)
tracker = python / "src/api/card_tracking.py"
tracker.parent.mkdir(parents=True, exist_ok=True)
copyfile(server / "api/card_tracking.py", tracker)
for package in ("src", "src/api", "src/guandan", "src/guandan/engine"):
    (python / package / "__init__.py").touch()

def funcs(path, names):
    source = path.read_text(encoding="utf-8")
    by_name = {node.name: ast.get_source_segment(source, node)
               for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}
    return "\n\n".join(by_name[name] for name in names)

(python / "card_geometry.py").write_text("import cv2\nimport numpy as np\n\n" + funcs(
    scripts / "infer_onnx.py", ("candidate_count", "preprocess", "decode")
), encoding="utf-8")
(python / "recognition_rules.py").write_text(
    "from collections import Counter\nfrom itertools import product\nfrom time import perf_counter\n"
    "from src.guandan.engine.types import DIGITAL\n"
    "from src.guandan.engine.python_rules import first_actions, straight_rank_sequences\n\n"
    + funcs(server / "api/mobile_assist.py", (
        "card_id", "hand_detections", "suppress_duplicate_cards", "has_level_badge",
        "detect_cards", "read_levels", "inspect_opening", "legal_occluded_cards",
        "recover_occluded_plays", "played_seat", "inspect_plays", "recognize_frame",
    )), encoding="utf-8")

