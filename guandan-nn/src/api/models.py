from __future__ import annotations

from pydantic import BaseModel, Field


class CardModel(BaseModel):
    id: str
    uid: str = ""
    rank: str
    suit: str


class PlayModel(BaseModel):
    type: str
    rank: str | None = None
    cards: list[CardModel] = Field(default_factory=list)


class LegalActionModel(BaseModel):
    index: int
    type: str
    rank: str | None = None
    cards: list[CardModel] = Field(default_factory=list)


class PlayerModel(BaseModel):
    id: str
    name: str
    hand: list[CardModel] = Field(default_factory=list)
    cards_count: int = 0
    is_human: bool = False
    is_turn: bool = False
    level: str = "2"
    score: int = 0


class ThinkingActionModel(BaseModel):
    play: str
    prob: float
    regret: float = 0.0
    cards: list[str] = Field(default_factory=list)
    expected_score: float | None = None
    action_index: int | None = None
    result_counts: list[int] = Field(default_factory=list)


class ThinkingModel(BaseModel):
    player_idx: int
    chosen_play: str
    top_actions: list[ThinkingActionModel] = Field(default_factory=list)


class ArrangeGroupModel(BaseModel):
    type: str
    type_cn: str = ""
    rank: str | None = None
    label: str = ""
    cards: list[CardModel] = Field(default_factory=list)


class ArrangeModel(BaseModel):
    groups: list[ArrangeGroupModel] = Field(default_factory=list)
    order: list[str] = Field(default_factory=list)
    hand_count: int = 0


class GameStateModel(BaseModel):
    game_id: str
    is_over: bool = False
    winner: int = -1
    current_player: int = -1
    phase: str = "play"
    level: str = "2"
    round: int = 1
    players: list[PlayerModel] = Field(default_factory=list)
    legal_actions: list[LegalActionModel] = Field(default_factory=list)
    last_play: PlayModel | None = None
    last_play_player: int = -1
    played_by_seat: list[PlayModel | None] = Field(default_factory=list)
    finish_order: list[int] = Field(default_factory=list)
    scores: list[int] = Field(default_factory=list)
    played_counts: dict[str, int] = Field(default_factory=dict)
    thinking: ThinkingModel | None = None
    message: str = ""


class GameStartRequest(BaseModel):
    model_name: str | None = None
    recommendation_model: str | None = None


class ModelChangeRequest(BaseModel):
    model_name: str


class ActionRequest(BaseModel):
    card_ids: list[str] = Field(default_factory=list)
    action_index: int | None = None
