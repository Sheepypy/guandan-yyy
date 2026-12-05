"""Local Android bridge for screen recognition and public-history scoring."""

import ast
import importlib.util
import os
from collections import Counter
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..guandan.engine.table import Table
from ..guandan.engine.types import Card, DIGITAL
from .ai import AiPolicy
from .model_policy import MODEL_NAME
from .rank_rollout import recommend

router = APIRouter(tags=["mobile"])
DETECTOR = Path(os.getenv("CARD_DETECTOR_DIR", Path(__file__).resolve().parents[3] / "guandan-yolov8"))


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


@router.get("/health")
def health():
    return {"ok": True, "detector": DETECTOR.is_dir()}


@router.post("/recognize")
def recognize(request: Request, frame: bytes = __import__("fastapi").Body(media_type="image/jpeg")):
    if request.headers.get("content-type") != "image/jpeg" or not 0 < len(frame) <= 4_000_000:
        raise HTTPException(400, "截图格式或大小不支持")
    try:
        module, session, names = detector()
    except Exception as error:  # noqa: BLE001 - surfaced to the phone as-is
        raise HTTPException(503, f"识别模型不可用：{error}") from error
    image = module.cv2.imdecode(module.np.frombuffer(frame, dtype=module.np.uint8), module.cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(422, "无法解码截图")
    if float(image.std()) < 3:
        raise HTTPException(422, "截图为空或画面受保护（可能开启了安全截屏）")
    tensor, ratio, padding = module.preprocess(image)
    raw = session.run(None, {session.get_inputs()[0].name: tensor})[0]
    detections = module.decode(raw, image.shape, ratio, padding, confidence=.4)
    hand, table = [], []
    height = image.shape[0]
    for item in sorted(detections, key=lambda item: item["xyxy"][0]):
        label = card_id(names[item["class_id"]])
        if label not in DIGITAL:
            continue
        target = hand if item["xyxy"][1] >= height * .66 else table
        target.append(label)
    return {"hand": hand, "table": table, "width": int(image.shape[1]), "height": int(height)}


class Action(BaseModel):
    seat: int = Field(ge=0, le=3)
    cards: list[str] = Field(max_length=10)


class Position(BaseModel):
    level: str
    first: int = Field(ge=0, le=3)
    initial_hand: list[str] = Field(min_length=1, max_length=27)
    history: list[Action] = Field(max_length=431)
    observed_counts: list[int | None] = Field(default_factory=lambda: [None] * 3, min_length=3, max_length=3)


def replay(position: Position):
    rank = position.level
    if rank not in Card.RANKS[2:]:
        raise ValueError("级牌应为 2–A，10 写作 T")
    hands = [list(position.initial_hand), [], [], []]
    mine = Counter(hands[0])
    for action in position.history:
        if action.seat == 0:
            cards = Counter(action.cards)
            if cards - mine:
                raise ValueError("公开记录中，你打出了手里没有的牌")
            mine.subtract(cards)
        else:
            hands[action.seat].extend(action.cards)
    deck = Counter({card: 2 for card in DIGITAL})
    known = Counter(card for hand in hands for card in hand)
    if known - deck:
        raise ValueError("牌面超出两副牌库存")
    if any(len(hand) > 27 for hand in hands):
        raise ValueError("某座位超过 27 张牌")
    pool = iter(sorted((deck - known).elements()))
    for hand in hands[1:]:
        hand.extend(next(pool) for _ in range(27 - len(hand)))
    hands[0].extend(next(pool) for _ in range(27 - len(hands[0])))
    if list(pool):
        raise ValueError("剩余未知牌数与四家手数不一致")

    table = Table(deck_data=list(reversed([card for hand in hands for card in hand])), first_player=position.first)
    # Must precede start(): deal() counts wild-card hearts using the trump rank.
    table.set_rank(Card.RANKS.index(rank), position.first)
    table.state.update_order("2", rank)
    for seat in range(4):
        table.add_player(str(seat), seat)
    table.start()
    table.state.update_order("2", rank)
    played = Counter()
    history = []
    for step, action in enumerate(position.history, start=1):
        if table.state.current_pos != action.seat:
            raise ValueError(f"第 {step} 条记录座位顺序不符，应轮到 {table.state.current_pos}")
        actions = table.legal_moves.action_list
        wanted = Counter(action.cards)
        index = next((i for i, row in enumerate(actions)
                      if (Counter(row[2]) if isinstance(row[2], list) else Counter()) == wanted), None)
        if index is None:
            raise ValueError(f"第 {step} 条记录不是合法出牌")
        kind, main_rank, _ = actions[index]
        messages = table.loop({"actIndex": index})
        if any(msg.body.get("stage") == "episodeOver" for msg in messages):
            raise ValueError("这副牌已结束")
        played.update(action.cards)
        history.append(dict(pos=action.seat, kind=kind, rank=main_rank, cards=action.cards))
    if table.state.current_pos != 0:
        raise ValueError("局面还没轮到你，先补齐公开出牌记录")
    counts = [len(player.hand_cards) for player in table.players]
    for seat, observed in enumerate(position.observed_counts, start=1):
        if observed is not None and (not 0 <= observed < 10 or counts[seat] != observed):
            raise ValueError(f"{seat} 号座实见剩牌数与记录不符（推算 {counts[seat]}）")
    ctx = dict(
        seat=0, stage="play", hand=table.players[0].hand2json(), public_counts=counts,
        public_history=history, current_rank=rank, greater_pos=table.state.greater_pos,
        greater_action=table.state.greater_action.to_json(), opponent_min_count=min(counts[1:]),
    )
    return table, ctx, played


@router.post("/score")
def score(position: Position):
    try:
        table, ctx, played = replay(position)
        result = recommend(table, ctx, played, table.legal_moves.action_list, AiPolicy(MODEL_NAME))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    rows = []
    for row in result.top_actions[:3]:
        rows.append({
            "play": row.play,
            "cards": row.cards or [],
            "expected_score": row.expected_score,
            "result_counts": row.result_counts,
            "win_probability": row.prob,
        })
    return {"counts": ctx["public_counts"], "recommendations": rows}
