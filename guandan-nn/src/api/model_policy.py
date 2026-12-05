"""DanKS V3 Top10 权重推理适配器。

权重：`models/top10_selector_v3_online.pt`（kind=top10_online，
model_type=top10_selector_v12_calibrated_tactics1）。
推理沿用 DanKSPro.ProPolicy，动作 id 始终使用调用方合法动作下标。
"""

from __future__ import annotations

import math
import os
import threading
from pathlib import Path

from .models import ThinkingActionModel, ThinkingModel

MODEL_NAME = "danks-v3-top10"
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CHECKPOINT = ROOT / "models" / "top10_selector_v3_online.pt"

JOKER_RANKS = {"B": "BJ", "SB": "BJ", "R": "RJ", "HR": "RJ"}

RANK_POWER = {
    "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9,
    "T": 10, "J": 11, "Q": 12, "K": 13, "A": 14, "B": 16, "R": 17,
}
SUPER_TYPES = {"Bomb", "StraightFlush", "FourKings"}


def _rank_power(rank, current_rank) -> int:
    """牌力：级牌按 15 计，大小王在 16/17。"""
    if not rank:
        return 0
    text = str(rank).upper().replace("10", "T")
    if text == str(current_rank).upper().replace("10", "T"):
        return 15
    return RANK_POWER.get(text, 0)



def model_rank(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip().upper().replace("10", "T")
    return JOKER_RANKS.get(text, text)


def action_cards(action) -> list[str]:
    cards = action[2] if len(action) > 2 else None
    return list(cards) if isinstance(cards, list) else []


def action_label(action) -> str:
    kind, rank, cards = action[0], action[1], action_cards(action)
    if kind == "PASS" or not cards:
        return "过"
    names = {
        "Single": "单张", "Pair": "对子", "Trips": "三张",
        "ThreeWithTwo": "三带二", "TwoTrips": "钢板", "ThreePair": "三连对",
        "Straight": "顺子", "StraightFlush": "同花顺",
        "Bomb": "炸弹", "FourKings": "王炸",
    }
    return f"{names.get(kind, kind)} {rank or ''} ({len(cards)}张)"


_shared_policy: DanksModelPolicy | None = None
_shared_lock = threading.Lock()


def get_model_policy() -> "DanksModelPolicy":
    """所有会话共享一个 ProPolicy，避免每开一局都重新加载权重。"""
    global _shared_policy
    if _shared_policy is None:
        with _shared_lock:
            if _shared_policy is None:
                _shared_policy = DanksModelPolicy()
    return _shared_policy


class DanksModelPolicy:
    """线程安全的 ProPolicy 包装；模型只在首次推理时加载。"""

    def __init__(self, checkpoint: str | Path | None = None):
        self.checkpoint = Path(checkpoint or os.getenv("DANKS_CHECKPOINT") or DEFAULT_CHECKPOINT)
        self.device = os.getenv("DANKS_DEVICE", "cpu")
        self._policy = None
        self._lock = threading.Lock()

    def _load(self):
        if self._policy is not None:
            return self._policy
        if not self.checkpoint.is_file():
            raise RuntimeError(f"掼蛋模型权重不存在：{self.checkpoint}")
        import torch
        from DanKSPro import ProPolicy

        torch.set_num_threads(max(1, int(os.getenv("DANKS_TORCH_THREADS", "1"))))
        payload = torch.load(self.checkpoint, map_location="cpu", weights_only=True)
        if payload.get("kind") != "top10_online":
            raise RuntimeError(f"权重类型不匹配：{payload.get('kind')!r}")
        self._policy = ProPolicy.from_checkpoints(
            self.checkpoint, device=self.device, trusted=False
        )
        return self._policy

    def warmup(self):
        """服务启动时加载权重，首次请求不必等十几秒。"""
        with self._lock:
            self._load()

    def _prepare(self, actions: list[list], ctx: dict):
        from DanKSPro.adapter import public_context, wire_actions

        normalized = wire_actions(actions)
        history = []
        for event in ctx.get("public_history") or []:
            if "curAction" in event:
                action = event["curAction"]
                pos = event.get("curPos", event.get("pos", -1))
                kind, rank, cards = action[0], action[1], action_cards(action)
            else:
                pos = event.get("pos", -1)
                kind, rank, cards = event.get("kind"), event.get("rank"), event.get("cards") or []
            history.append(dict(
                pos=int(pos),
                kind="PASS" if str(kind).upper() == "PASS" else kind,
                rank=model_rank(rank),
                cards=list(cards),
            ))

        observation = dict(
            seat=int(ctx.get("seat", 0)),
            public_counts=list(ctx.get("public_counts") or [27, 27, 27, 27]),
            rank=model_rank(ctx.get("current_rank", "2")) or "2",
            greater_pos=int(ctx.get("greater_pos", -1)),
            greater_action=ctx.get("greater_action") or None,
        )
        context, events = public_context(observation, history, normalized)
        return normalized, context, events

    def _decide(self, actions: list[list], ctx: dict, include_pass: bool):
        if not actions:
            raise ValueError("没有合法动作")
        from DanKSPro.adapter import policy_cards

        with self._lock:
            policy = self._load()
            normalized, context, events = self._prepare(actions, ctx)
            chosen, record = policy.act(
                policy_cards(list(ctx.get("hand") or [])),
                context,
                normalized,
                history=events,
                enhanced=False,
            )
        chosen = int(chosen)
        ids = [int(action.index) for action in normalized]
        if chosen not in ids or chosen >= len(actions):
            raise RuntimeError("模型返回了非法动作下标")
        chosen = self._prefer_lower_lead(chosen, actions, record, ctx)
        return chosen, self._thinking(record, actions, chosen, ctx, include_pass)

    def _prefer_lower_lead(self, chosen: int, actions: list[list], record, ctx: dict) -> int:
        """领出时同牌型优先出牌力低的，避免模型甩大牌把控制权浪费掉。

        只在没人压牌（自己掌握牌权）时生效，且只在模型评估过的候选里换；
        跟牌必须压过对手，同型更低的牌本来就不合法，因此不动。
        """
        if ctx.get("greater_action"):
            return chosen
        kind = actions[chosen][0]
        if kind == "PASS" or kind in SUPER_TYPES:
            return chosen
        size = len(action_cards(actions[chosen]))
        if size <= 0:
            return chosen
        current_rank = ctx.get("current_rank", "2")
        best, best_power = chosen, _rank_power(actions[chosen][1], current_rank)
        # 这两个字段可能是 numpy 数组，不能用 `or []`：多元素数组求布尔值会抛
        # "truth value of an array is ambiguous"，导致每次推理都失败回退规则。
        slots = record.get("ordered_candidate_indices")
        mask = record.get("mask")
        slots = list(slots) if slots is not None else []
        mask = list(mask) if mask is not None else []
        for i in range(min(len(slots), len(mask))):
            if mask[i] <= 0:
                continue
            index = int(slots[i])
            if not 0 <= index < len(actions):
                continue
            other_kind, other_rank = actions[index][0], actions[index][1]
            if other_kind != kind or len(action_cards(actions[index])) != size:
                continue
            power = _rank_power(other_rank, current_rank)
            if power < best_power:
                best, best_power = index, power
        return best

    def _thinking(self, record, actions, chosen, ctx, include_pass) -> ThinkingModel:
        raw_logits = record.get("experience_logits")
        raw_slots = record.get("ordered_candidate_indices")
        raw_mask = record.get("mask")
        logits = list(raw_logits) if raw_logits is not None else []
        slots = list(raw_slots) if raw_slots is not None else []
        mask = list(raw_mask) if raw_mask is not None else []
        valid = [(int(slots[i]), float(logits[i])) for i in range(min(len(slots), len(logits)))
                 if i < len(mask) and mask[i] > 0 and 0 <= int(slots[i]) < len(actions)]
        if not valid:
            valid = [(chosen, 0.0)]
        valid.sort(key=lambda row: row[1], reverse=True)
        if not include_pass:
            valid = [row for row in valid if actions[row[0]][0] != "PASS"] or valid
        peak = max(score for _, score in valid)
        weights = {index: math.exp(score - peak) for index, score in valid}
        # chosen 是最终决定（含牌理修正），推荐列表第一条必须跟它一致，
        # 否则前端从 top_actions[0] 取出的还是模型原始偏好。
        rest = sorted(((i, w) for i, w in weights.items() if i != chosen),
                      key=lambda kv: kv[1], reverse=True)
        scored = [(chosen, weights.get(chosen, 1.0))] + rest
        scored = scored[:6]
        total = sum(weight for _, weight in scored) or 1.0
        top = [
            ThinkingActionModel(
                play=action_label(actions[index]),
                action_index=index,
                prob=round(weight / total, 4),
                regret=0.0,
                cards=action_cards(actions[index]),
            )
            for index, weight in scored
        ]
        return ThinkingModel(
            player_idx=int(ctx.get("seat", 0)),
            top_actions=top,
            chosen_play=action_label(actions[chosen]),
        )

    def choose(self, actions: list[list], ctx: dict) -> tuple[int, ThinkingModel]:
        return self._decide(actions, ctx, include_pass=True)

    def suggestions(self, actions: list[list], ctx: dict) -> ThinkingModel:
        return self._decide(actions, ctx, include_pass=False)[1]
