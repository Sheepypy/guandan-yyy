export interface Card {
  /** 牌面标签，如 S3 / HR，后端按它匹配合法动作 */
  id: string;
  /** 前端唯一标识（两副牌会有同牌面的重复牌） */
  uid: string;
  rank: string;
  suit: string;
  /** 智能插牌后的组号，-1 或未设置表示没分组；只用于前端展示 */
  group?: number;
}

export interface Player {
  id: string;
  name: string;
  hand: Card[];
  isHuman: boolean;
  score: number;
  cardsCount: number;
  isTurn: boolean;
  level: string;
}

export type GameStatus = 'lobby' | 'playing' | 'settlement';

export interface LegalAction {
  index: number;
  type: string;
  rank: string | null;
  cards: Card[];
}

export interface ThinkingAction {
  play: string;
  prob: number;
  regret: number;
  cards: string[];
}

export interface Thinking {
  player_idx: number;
  top_actions: ThinkingAction[];
  chosen_play: string;
}

export interface GameState {
  status: GameStatus;
  players: Player[];
  currentPlayerIndex: number;
  lastPlayedCards: Card[];
  lastPlayedCardsByPlayer: (Card[] | null)[];
  lastPlayerIndex: number | null;
  level: string;
  phase: string;
  round: number;
  message: string;
  legalActions: LegalAction[];
  finishOrder: number[];
  winnerId: number | null;
  thinking?: Thinking;
}
