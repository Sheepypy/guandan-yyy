"""DanKS 掼蛋引擎与 HTTP DTO 之间的会话适配层。"""

from __future__ import annotations

import threading
import uuid
from collections import Counter

from ..guandan.engine.table import Table
from ..guandan.engine.types import Card
from .ai import AiPolicy
from .arrange import TYPE_CN, arrange_hand
from .model_policy import MODEL_NAME, model_rank
from .rank_rollout import RANK_SCORE_MODEL, recommend
from .models import (
    ArrangeGroupModel,
    ArrangeModel,
    CardModel,
    GameStateModel,
    LegalActionModel,
    PlayModel,
    PlayerModel,
    ThinkingActionModel,
    ThinkingModel,
)

SEAT_NAMES = ("你", "下家 Bot", "对家 Bot", "上家 Bot")


def _action_cards(action) -> list[str]:
    cards = action[2] if len(action) > 2 else None
    return list(cards) if isinstance(cards, list) else []


def _card_models(labels, prefix: str) -> list[CardModel]:
    used: Counter[str] = Counter()
    models = []
    for label in labels:
        index = used[label]
        used[label] += 1
        models.append(CardModel(
            id=label,
            uid=f"{prefix}-{label}-{index}",
            suit=label[0],
            rank=label[1],
        ))
    return models


def _play_model(action, prefix: str) -> PlayModel | None:
    if not action or action[0] is None:
        return None
    if action[0] == "PASS":
        return PlayModel(type="PASS", rank=None, cards=[])
    if not _action_cards(action):
        return None
    return PlayModel(
        type=action[0],
        rank=action[1],
        cards=_card_models(_action_cards(action), prefix),
    )


class GuandanSession:
    """一局掼蛋：人类固定 0 号位，其余三家由规则 AI 托管。"""

    def __init__(self, model_name: str | None = None, recommendation_model: str | None = None):
        self.id = uuid.uuid4().hex
        self.model_name = model_name or MODEL_NAME
        self.policy = AiPolicy(self.model_name)
        self.recommendation_policy = AiPolicy(recommendation_model or self.model_name)
        self.table = Table(first_player=0)
        for seat, name in enumerate(SEAT_NAMES):
            self.table.add_player(name, seat)

        self.game_over = False
        self.finish_order: list[int] = []
        self.played_by_seat: list = [None, None, None, None]
        self.played_counts: Counter[str] = Counter()
        self.public_history: list[dict] = []
        self.last_act: dict | None = None
        self.thinking: ThinkingModel | None = None
        self.arrangement: list | None = None
        self.round = 1
        self.message = ""
        self._step_guard = 0

        self._consume(self.table.start())
        self._drain_transitions()
        self._advance_ai()

    # ---------- 引擎消息 ----------

    def _consume(self, messages) -> None:
        for message in messages:
            body = message.body
            kind = body.get("type")
            stage = body.get("stage")
            if kind == "act":
                self.last_act = body
                continue
            if stage == "beginning":
                self.played_counts = Counter()
                self.public_history = []
                self.played_by_seat = [None, None, None, None]
            elif stage == "play":
                # notify_play 会给四个座位各广播一次，只在行动者自己的那条消息里记录。
                seat = int(body.get("curPos", -1))
                if seat not in range(4) or message.seat != seat:
                    continue
                action = body.get("curAction")
                if action and action[0] not in (None, "PASS"):
                    cards = _action_cards(action)
                    self.played_by_seat[seat] = action
                    self.played_counts.update(cards)
                    self.public_history.append(dict(
                        pos=seat,
                        kind=str(action[0]),
                        rank=model_rank(action[1]),
                        cards=cards,
                    ))
                    self.message = f"{SEAT_NAMES[seat]} 出牌"
                elif action and action[0] == "PASS":
                    self.played_by_seat[seat] = action
                    self.public_history.append(dict(
                        pos=seat, kind="PASS", rank="PASS", cards=[],
                    ))
                    self.message = f"{SEAT_NAMES[seat]} 过牌"
            elif stage == "episodeOver":
                self.finish_order = list(body.get("order") or [])
                self.public_history = []
                self.round += 1
                self.message = "本局结束，正在结算进贡…"
            elif stage == "gameOver":
                self.game_over = True
                self.message = "比赛结束"
            elif stage == "tribute":
                self.message = "进贡完成"
            elif stage == "back":
                self.message = "还贡完成"

    def _drain_transitions(self) -> None:
        """进贡/洗牌等中间阶段没有 act 消息，继续推进直到有人行动或比赛结束。"""
        for _ in range(12):
            if self.game_over or self.last_act is not None:
                return
            handler = self.table.loop
            if handler.__name__ in ("enter_tribute_stage", "start_new_episode_back_2"):
                self._consume(handler())
            else:
                self._consume(handler({}))

    def _apply_index(self, index: int) -> None:
        # 领出新一轮时才清空上轮展示，让刚刚过牌的状态可见到下一手开始。
        if self._stage() == "play" and self.table.state.greater_action.type is None:
            self.played_by_seat = [None, None, None, None]
        self.last_act = None
        self.arrangement = None
        self._step_guard += 1
        if self._step_guard > 20000:
            raise RuntimeError("对局步数异常，已中止")
        self._consume(self.table.loop({"actIndex": index}))
        self._drain_transitions()

    # ---------- AI ----------

    def _context(self, seat: int) -> dict:
        state = self.table.state
        greater = state.greater_action.to_json() if state.greater_action.type else []
        hand = [str(card) for card in self.table.players[seat].hand_cards]
        opponents = [
            len(self.table.players[i].hand_cards)
            for i in range(4)
            if i != seat
        ]
        return {
            "seat": seat,
            "stage": self._stage(),
            "hand": hand,
            "greater_action": greater,
            "greater_pos": state.greater_pos,
            "current_rank": self.table.rank,
            "opponent_min_count": min(opponents) if opponents else 4,
            "public_counts": [len(player.hand_cards) for player in self.table.players],
            "public_history": self.public_history,
        }

    def _stage(self) -> str:
        if self.last_act:
            return str(self.last_act.get("stage", "play")).lower()
        if self.game_over:
            return "over"
        return "play"

    def _advance_ai(self) -> None:
        for _ in range(20):
            if self.game_over or self.last_act is None:
                return
            seat = self.table.state.current_pos
            if seat == 0:
                return
            actions = list(self.table.legal_moves.action_list)
            index, thinking = self.policy.choose(actions, self._context(seat))
            self.thinking = thinking
            self._apply_index(index)

    # ---------- 对外动作 ----------

    def _resolve_action_index(self, card_ids: list[str], action_index: int | None) -> int:
        if self.last_act is None:
            raise ValueError("当前没有待处理的动作")
        actions = list(self.last_act.get("actionList") or [])
        if action_index is not None:
            if not 0 <= action_index < len(actions):
                raise ValueError("动作序号越界")
            return action_index
        if not card_ids:
            for index, action in enumerate(actions):
                if action[0] == "PASS":
                    return index
            raise ValueError("当前不能过牌")
        wanted = Counter(card_ids)
        for index, action in enumerate(actions):
            if Counter(_action_cards(action)) == wanted:
                return index
        raise ValueError("所选牌型不合法，请选择推荐出牌或重新选牌")

    def human_action(self, card_ids: list[str], action_index: int | None = None) -> GameStateModel:
        if self.game_over:
            raise ValueError("比赛已结束，请重新开始")
        if self.table.state.current_pos != 0:
            raise ValueError("还没轮到你出牌")
        index = self._resolve_action_index(card_ids, action_index)
        self.thinking = None
        self._apply_index(index)
        self._advance_ai()
        return self.to_dto()

    def auto_play(self) -> GameStateModel:
        """托管：替 0 号位按规则 AI 出一步。"""
        if self.table.state.current_pos != 0 or self.last_act is None:
            raise ValueError("当前不是你的回合")
        actions = list(self.last_act.get("actionList") or [])
        index, thinking = self.policy.choose(actions, self._context(0))
        self.thinking = thinking
        result = self.human_action([], index)
        self.thinking = thinking
        return result

    def suggest(self, *, rank_scores: bool = False) -> ThinkingModel:
        if self.table.state.current_pos != 0 or self.last_act is None:
            raise ValueError("当前不是你的回合")
        if self._stage() == "play" and (rank_scores or self.recommendation_policy.name == RANK_SCORE_MODEL):
            actions = list(self.last_act.get("actionList") or [])
            candidate_policy = self.recommendation_policy
            if candidate_policy.name == RANK_SCORE_MODEL:
                candidate_policy = AiPolicy(MODEL_NAME)
            return recommend(self.table, self._context(0), self.played_counts, actions, candidate_policy)
        # 插过牌且自己掌握牌权时，直接按组好的牌型推荐；跟牌要压过对手，仍走模型。
        if self.arrangement and self.table.state.greater_action.type is None:
            arranged = self._arrangement_suggestion()
            if arranged is not None:
                return arranged
        actions = list(self.last_act.get("actionList") or [])
        return self.recommendation_policy.suggestions(actions, self._context(0))

    def arrange(self) -> ArrangeModel:
        """智能插牌：把手牌按手数最少的牌型分组，并给出重排后的顺序。"""
        if self.table.state.current_pos != 0 or self.last_act is None:
            raise ValueError("当前不是你的回合")
        hand = [str(card) for card in self.table.players[0].hand_cards]
        groups = arrange_hand(hand, self.table.rank)
        self.arrangement = groups
        models = _card_models([label for _, _, labels in groups for label in labels], "hand")
        cursor = 0
        out = []
        for kind, rank, labels in groups:
            cards = models[cursor:cursor + len(labels)]
            cursor += len(labels)
            name = TYPE_CN.get(kind, kind)
            out.append(ArrangeGroupModel(
                type=kind,
                type_cn=name,
                rank=rank,
                label=f"{name} {rank or ''} ({len(labels)}张)".strip(),
                cards=cards,
            ))
        return ArrangeModel(
            groups=out,
            order=[card.uid for card in models],
            hand_count=len(hand),
        )

    def _arrangement_suggestion(self) -> ThinkingModel | None:
        groups = self.arrangement or []
        if not groups:
            return None
        hand = sorted(str(card) for card in self.table.players[0].hand_cards)
        flat = sorted(label for _, _, labels in groups for label in labels)
        if flat != hand:
            self.arrangement = None
            return None
        rows = []
        total = 0.0
        for index, (kind, rank, labels) in enumerate(groups[:6]):
            weight = 1.0 / (index + 1)
            total += weight
            name = TYPE_CN.get(kind, kind)
            rows.append((weight, ThinkingActionModel(
                play=f"{name} {rank or ''} ({len(labels)}张)".strip(),
                prob=0.0,
                regret=0.0,
                cards=list(labels),
            )))
        for weight, item in rows:
            item.prob = round(weight / total, 4)
        return ThinkingModel(
            player_idx=0,
            chosen_play=rows[0][1].play,
            top_actions=[item for _, item in rows],
        )

    # ---------- DTO ----------

    def to_dto(self) -> GameStateModel:
        table = self.table
        seat = table.state.current_pos
        act_list = list(self.last_act.get("actionList") or []) if seat == 0 and self.last_act else []
        legal = [
            LegalActionModel(
                index=index,
                type=action[0],
                rank=action[1],
                cards=_card_models(_action_cards(action), f"a{index}"),
            )
            for index, action in enumerate(act_list)
        ]
        players = [
            PlayerModel(
                id="human" if i == 0 else f"ai-{i}",
                name=SEAT_NAMES[i],
                hand=_card_models([str(c) for c in table.players[i].hand_cards], "hand") if i == 0 else [],
                cards_count=len(table.players[i].hand_cards),
                is_human=i == 0,
                is_turn=i == seat,
                level=Card.RANKS[table.players[i].rank],
                score=table.players[i].victory,
            )
            for i in range(4)
        ]
        greater = table.state.greater_action.to_json() if table.state.greater_action.type else None
        stage = self._stage()
        hint = {
            "tribute": "进贡阶段：请选出要进贡的最大牌（红桃级牌不能进贡）",
            "back": "还贡阶段：请选出一张不大于 10 的牌",
        }.get(stage, self.message or ("轮到你出牌" if seat == 0 else "Bot 正在思考…"))

        return GameStateModel(
            game_id=self.id,
            is_over=self.game_over,
            winner=self.finish_order[0] if self.game_over and self.finish_order else -1,
            current_player=seat,
            phase=stage,
            level=table.rank,
            round=self.round,
            players=players,
            legal_actions=legal,
            last_play=_play_model(greater, "last"),
            last_play_player=table.state.greater_pos,
            played_by_seat=[
                _play_model(action, f"seat{seat}") if action is not None else None
                for seat, action in enumerate(self.played_by_seat)
            ],
            finish_order=list(self.finish_order),
            scores=[player.victory for player in table.players],
            played_counts=dict(self.played_counts),
            thinking=self.thinking,
            message=hint,
        )


class SessionManager:
    def __init__(self):
        self._sessions: dict[str, GuandanSession] = {}
        self._lock = threading.Lock()

    def create(self, model_name: str | None = None, recommendation_model: str | None = None) -> GuandanSession:
        session = GuandanSession(model_name, recommendation_model)
        with self._lock:
            self._sessions[session.id] = session
        return session

    def get(self, game_id: str) -> GuandanSession:
        with self._lock:
            session = self._sessions.get(game_id)
        if session is None:
            raise KeyError("对局不存在或已过期")
        return session
