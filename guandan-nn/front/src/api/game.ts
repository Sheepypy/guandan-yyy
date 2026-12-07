import axios from 'axios';

const API_BASE_URL = '/api';

export interface CardModel {
  id: string;
  uid: string;
  rank: string;
  suit: string;
}

export interface PlayModel {
  type: string;
  rank: string | null;
  cards: CardModel[];
}

export interface LegalActionModel extends PlayModel {
  index: number;
}

export interface ThinkingActionModel {
  play: string;
  prob: number;
  regret: number;
  cards: string[];
  expected_score?: number | null;
  action_index?: number | null;
  result_counts?: number[];
}

export interface ThinkingModel {
  player_idx: number;
  chosen_play: string;
  top_actions: ThinkingActionModel[];
}

export interface ArrangeGroupModel {
  type: string;
  type_cn: string;
  rank: string | null;
  label: string;
  cards: CardModel[];
}

export interface ArrangeModel {
  groups: ArrangeGroupModel[];
  order: string[];
  hand_count: number;
}

export interface PlayerModel {
  id: string;
  name: string;
  hand: CardModel[];
  cards_count: number;
  is_human: boolean;
  is_turn: boolean;
  level: string;
  score: number;
}

export interface GameStateModel {
  game_id: string;
  is_over: boolean;
  winner: number;
  current_player: number;
  phase: string;
  level: string;
  round: number;
  players: PlayerModel[];
  legal_actions: LegalActionModel[];
  last_play: PlayModel | null;
  last_play_player: number;
  played_by_seat: (PlayModel | null)[];
  finish_order: number[];
  scores: number[];
  played_counts: Record<string, number>;
  thinking: ThinkingModel | null;
  message: string;
}

export const gameApi = {
  async getModels(): Promise<string[]> {
    const response = await axios.get<string[]>(`${API_BASE_URL}/models`);
    return response.data;
  },

  async getRecommendationModels(): Promise<string[]> {
    const response = await axios.get<string[]>(`${API_BASE_URL}/recommendation-models`);
    return response.data;
  },

  async startGame(modelName?: string, recommendationModel?: string): Promise<GameStateModel> {
    const response = await axios.post<GameStateModel>(`${API_BASE_URL}/game/start`, {
      model_name: modelName ?? null,
      recommendation_model: recommendationModel,
    });
    return response.data;
  },

  async getState(gameId: string): Promise<GameStateModel> {
    const response = await axios.get<GameStateModel>(`${API_BASE_URL}/game/${gameId}/state`);
    return response.data;
  },

  async changeModel(gameId: string, modelName: string): Promise<void> {
    await axios.post(`${API_BASE_URL}/game/${gameId}/model`, { model_name: modelName });
  },

  async playerAction(gameId: string, cardIds: string[], actionIndex?: number): Promise<GameStateModel> {
    const response = await axios.post<GameStateModel>(`${API_BASE_URL}/game/${gameId}/action`, {
      card_ids: cardIds,
      action_index: actionIndex,
    });
    return response.data;
  },

  async triggerAi(gameId: string): Promise<GameStateModel> {
    const response = await axios.post<GameStateModel>(`${API_BASE_URL}/game/${gameId}/ai`);
    return response.data;
  },

  async suggest(gameId: string, rankScores = false): Promise<ThinkingModel> {
    const response = await axios.get<ThinkingModel>(`${API_BASE_URL}/game/${gameId}/suggest`, {
      params: rankScores ? { rank_scores: true } : undefined,
    });
    return response.data;
  },

  async arrange(gameId: string): Promise<ArrangeModel> {
    const response = await axios.get<ArrangeModel>(`${API_BASE_URL}/game/${gameId}/arrange`);
    return response.data;
  },
};
