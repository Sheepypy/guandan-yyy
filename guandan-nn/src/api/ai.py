"""规则版掼蛋 AI：不依赖训练权重，只从合法动作里按启发式打分。"""

from __future__ import annotations

from collections import Counter

from .model_policy import MODEL_NAME, get_model_policy
from .models import ThinkingActionModel, ThinkingModel

BOMB_TYPES = {"Bomb", "StraightFlush", "FourKings"}
RANK_VALUE = {
    "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9,
    "T": 10, "J": 11, "Q": 12, "K": 13, "A": 14, "B": 16, "R": 17,
}
TYPE_CN = {
    "PASS": "过",
    "Single": "单张",
    "Pair": "对子",
    "Trips": "三张",
    "ThreeWithTwo": "三带二",
    "TwoTrips": "钢板",
    "ThreePair": "三连对",
    "Straight": "顺子",
    "StraightFlush": "同花顺",
    "Bomb": "炸弹",
    "FourKings": "王炸",
    "tribute": "进贡",
    "back": "还贡",
}


def label_action(action: list) -> str:
    action_type, rank, cards = action
    name = TYPE_CN.get(action_type, action_type)
    if action_type == "PASS" or not cards:
        return name
    return f"{name} {rank or ''} ({len(cards)}张)"


def rank_value(rank: str | None, current_rank: str) -> int:
    if not rank:
        return 0
    if rank == current_rank:
        return 15
    return RANK_VALUE.get(rank, 0)


class AiPolicy:
    def __init__(self, model_name: str | None = None):
        self.name = model_name or MODEL_NAME
        self.model = get_model_policy() if self.name == MODEL_NAME else None

    def _use_model(self, ctx: dict) -> bool:
        return self.model is not None and ctx.get("stage", "play") not in ("tribute", "back")

    def _model_candidates(self, actions: list[list], ctx: dict) -> tuple[list[list], list[int]]:
        """把完整合法动作交给模型内置的结构化 ranker，由它自己选 TopN。

        以前先用启发式打分截断到前 100 个候选，但那套打分按张数加权，
        单张、小对子很容易被裁掉，模型只能在剩下的偏大牌型里挑。
        """
        return list(actions), list(range(len(actions)))

    def rank_actions(self, actions: list[list], ctx: dict) -> list[tuple[int, float, str, list[str]]]:
        stage = ctx.get("stage", "play")
        if stage in ("tribute", "back"):
            return self._rank_special(actions, stage)
        return self._rank_play(actions, ctx)

    def _rank_special(self, actions: list[list], stage: str):
        scored = []
        for index, action in enumerate(actions):
            cards = action[2] or []
            value = rank_value(cards[0][1] if cards else None, "2")
            score = value if stage == "tribute" else -value
            scored.append((index, float(score), label_action(action), list(cards)))
        scored.sort(key=lambda row: row[1], reverse=True)
        return scored

    def _rank_play(self, actions: list[list], ctx: dict):
        greater = ctx.get("greater_action") or []
        leading = not greater or greater[0] in (None, "PASS")
        hand = Counter(ctx.get("hand") or [])
        hand_size = max(1, len(ctx.get("hand") or []))
        partner_leads = ctx.get("greater_pos", -1) == (ctx.get("seat", -1) + 2) % 4
        current_rank = ctx.get("current_rank", "2")
        urgency = ctx.get("opponent_min_count", 4) <= 1

        scored = []
        for index, action in enumerate(actions):
            action_type, rank, cards = action
            cards = list(cards or [])
            count = len(cards)
            if action_type == "PASS":
                score = 24.0 if partner_leads else (8.0 if leading else -6.0)
                scored.append((index, score, label_action(action), cards))
                continue

            value = rank_value(rank, current_rank)
            bomb = action_type in BOMB_TYPES
            score = count * 4.0 - value * 0.7
            if bomb:
                score -= 45.0 if not leading else 28.0
                if hand_size <= 5:
                    score += 18.0
            if urgency and value >= 14:
                score += 10.0
            # 拆四张同点数的牌会毁掉炸弹；进贡/还贡阶段不参与这里
            for card_rank, n in Counter(c[1] for c in cards).items():
                if 0 < n < 4 and hand[card_rank] == 4 and card_rank != current_rank:
                    score -= 9.0
            if partner_leads:
                score -= 20.0
            if action_type == "ThreeWithTwo":
                score += 2.0
            scored.append((index, score, label_action(action), cards))

        scored.sort(key=lambda row: row[1], reverse=True)
        return scored

    def choose(self, actions: list[list], ctx: dict) -> tuple[int, ThinkingModel]:
        if self._use_model(ctx):
            try:
                subset, indices = self._model_candidates(actions, ctx)
                local_index, thinking = self.model.choose(subset, ctx)
                if 0 <= local_index < len(indices):
                    return indices[local_index], thinking
                raise RuntimeError("模型候选下标越界")
            except Exception as exc:
                print(f"[AI] 模型推理失败（阶段={ctx.get('stage')}），回退规则策略：{exc}")
        scored = self.rank_actions(actions, ctx)
        if not scored:
            return 0, ThinkingModel(player_idx=ctx.get("seat", 0), chosen_play="无可用动作")

        best = scored[0]
        top = scored[:5]
        total = sum(max(0.0, s) + 1.0 for _, s, _, _ in top)
        thinking_actions = [
            ThinkingActionModel(
                play=play,
                prob=round((max(0.0, score) + 1.0) / total, 4),
                regret=0.0,
                cards=cards,
            )
            for _, score, play, cards in top
        ]
        return best[0], ThinkingModel(
            player_idx=ctx.get("seat", 0),
            chosen_play=best[2],
            top_actions=thinking_actions,
        )

    def suggestions(self, actions: list[list], ctx: dict) -> ThinkingModel:
        if self._use_model(ctx):
            try:
                subset, _ = self._model_candidates(actions, ctx)
                return self.model.suggestions(subset, ctx)
            except Exception as exc:
                print(f"[AI] 模型推荐失败（阶段={ctx.get('stage')}），回退规则策略：{exc}")
        scored = self.rank_actions(actions, ctx)
        scored = [row for row in scored if row[3]]
        top = scored[:6]
        total = sum(max(0.0, s) + 1.0 for _, s, _, _ in top) or 1.0
        return ThinkingModel(
            player_idx=ctx.get("seat", 0),
            chosen_play=top[0][2] if top else "无可用出牌",
            top_actions=[
                ThinkingActionModel(
                    play=play,
                    action_index=index,
                    prob=round((max(0.0, score) + 1.0) / total, 4),
                    cards=cards,
                )
                for index, score, play, cards in top
            ],
        )
