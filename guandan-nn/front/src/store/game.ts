import { defineStore } from 'pinia';
import type { GameState, Player, Card, LegalAction, GameStatus, Thinking } from '../types';
import {
  gameApi,
  type GameStateModel,
  type CardModel,
  type ThinkingActionModel,
} from '../api/game';
import { sfx, type Voice } from '../lib/sfx';

/** 三家对手中只有下家 Max 是男声（seat 1），其余包括自己都用女声。 */
const SEAT_VOICE: Voice[] = ['female', 'male', 'female', 'female'];

/** 插牌后的一个位置：牌面标签 + 所属组号（-1 表示不在任何组里）。 */
export interface ArrangeSlot {
  label: string;
  group: number;
}

const RANKS = ['2', '3', '4', '5', '6', '7', '8', '9', 'T', 'J', 'Q', 'K', 'A', 'B', 'R'];
const BOMB_TYPES = new Set(['Bomb', 'StraightFlush', 'FourKings']);

function totalByRank(rank: string): number {
  return rank === 'B' || rank === 'R' ? 2 : 8;
}

function mapCard(card: CardModel): Card {
  return { id: card.id, uid: card.uid || card.id, rank: card.rank, suit: card.suit };
}

/** 后端推荐给的是牌面标签，两副牌要映射回自己手里的具体那一张。 */
function labelsToUids(labels: string[], hand: Card[]): string[] {
  const buckets = new Map<string, Card[]>();
  for (const card of hand) {
    const list = buckets.get(card.id) ?? [];
    list.push(card);
    buckets.set(card.id, list);
  }
  return labels.map((label) => buckets.get(label)?.shift()?.uid ?? label);
}

export const useGameStore = defineStore('game', {
  state: (): GameState & {
    gameId: string | null;
    isAutoPlay: boolean;
    suggestions: ThinkingActionModel[];
    suggestIndex: number;
    suggestedUids: string[];
    suggesting: boolean;
    stateToken: number;
    hasSynced: boolean;
    shakeAt: number;
    playedCounts: Record<string, number>;
    legalActions: LegalAction[];
    /** 插牌后的手牌顺序，按牌面标签记录，出牌后只删不改 */
    arrangeSlots: ArrangeSlot[];
    arrangeSeq: number;
    arrangeEnabled: boolean;
  } => ({
    gameId: null,
    isAutoPlay: false,
    status: 'lobby',
    players: [],
    currentPlayerIndex: -1,
    lastPlayedCards: [],
    lastPlayedCardsByPlayer: [null, null, null, null],
    lastPlayerIndex: null,
    level: '2',
    phase: 'play',
    round: 1,
    message: '',
    legalActions: [],
    finishOrder: [],
    winnerId: null,
    thinking: undefined,
    suggestions: [],
    suggestIndex: -1,
    suggestedUids: [],
    suggesting: false,
    stateToken: 0,
    hasSynced: false,
    shakeAt: 0,
    playedCounts: {},
    arrangeSlots: [],
    arrangeSeq: 0,
    arrangeEnabled: false,
  }),

  getters: {
    currentPlayer: (state) => state.players[state.currentPlayerIndex],
    humanPlayer: (state) => state.players.find((p) => p.isHuman),
    /**
     * 插牌后的手牌顺序。顺序按「牌面标签」记，不按 uid：后端 uid 是按当前
     * 手牌重新编号的，出掉一张同名牌后旧 uid 会失效，手牌顺序就会乱跳。
     */
    orderedHand: (state) => {
      const hand = state.players.find((p) => p.isHuman)?.hand ?? [];
      if (!state.arrangeSlots.length) return hand;
      const buckets = new Map<string, Card[]>();
      for (const card of hand) {
        const list = buckets.get(card.id) ?? [];
        list.push(card);
        buckets.set(card.id, list);
      }
      const out: Card[] = [];
      const used = new Set<Card>();
      for (const slot of state.arrangeSlots) {
        const card = buckets.get(slot.label)?.shift();
        if (!card) continue;
        used.add(card);
        out.push({ ...card, group: slot.group });
      }
      // 没进插牌序列的牌（比如进贡刚收到的）放最后
      for (const card of hand) if (!used.has(card)) out.push({ ...card, group: -1 });
      return out;
    },
    opponent1: (state) => state.players[1],
    opponent2: (state) => state.players[2],
    opponent3: (state) => state.players[3],
    /** 记牌器：两副牌总量 - 自己手牌 - 已经打出的牌 */
    remainingByRank: (state) => {
      const counts: Record<string, number> = {};
      for (const rank of RANKS) counts[rank] = totalByRank(rank);
      const human = state.players.find((p) => p.isHuman);
      for (const card of human?.hand ?? []) {
        counts[card.rank] = (counts[card.rank] ?? 0) - 1;
      }
      for (const [card, count] of Object.entries(state.playedCounts)) {
        const rank = /^[SHCD]/.test(card) ? card.slice(1) : card;
        counts[rank] = (counts[rank] ?? 0) - count;
      }
      for (const rank of RANKS) counts[rank] = Math.max(0, counts[rank] ?? 0);
      return counts;
    },
    canPass: (state) => state.legalActions.some((a) => a.type === 'PASS'),
    isHumanTurn: (state) => state.currentPlayerIndex === 0 && state.status === 'playing',
    actionLabel: (state) => {
      if (state.phase === 'tribute') return '进贡';
      if (state.phase === 'back') return '还贡';
      return '出牌';
    },
  },

  actions: {
    async initGame(modelName?: string, recommendationModel?: string) {
      try {
        this.arrangeEnabled = false;
        this.arrangeSlots = [];
        this.arrangeSeq++;
        const state = await gameApi.startGame(modelName, recommendationModel);
        this.gameId = state.game_id;
        this.hasSynced = false;
        this.syncState(state);
        sfx.clip('deal');
        if (this.currentPlayerIndex !== 0) this.processAiTurn();
      } catch (error) {
        console.error('启动掼蛋对局失败', error);
      }
    },

    syncState(backend: GameStateModel) {
      const previous = {
        playSig: this.lastPlayedCards.map((card) => card.uid).join(','),
        current: this.currentPlayerIndex,
        status: this.status,
        playType: backend.last_play?.type ?? '',
        playRank: backend.last_play?.rank ?? null,
      };
      const first = !this.hasSynced;

      this.stateToken++;
      this.suggestions = [];
      this.suggestIndex = -1;
      this.suggestedUids = [];

      this.status = backend.is_over ? 'settlement' : 'playing';
      this.currentPlayerIndex = backend.current_player;
      this.lastPlayerIndex = backend.last_play_player >= 0 ? backend.last_play_player : null;
      this.level = backend.level;
      this.phase = backend.phase;
      this.round = backend.round;
      this.message = backend.message;
      this.finishOrder = backend.finish_order;
      this.winnerId = backend.winner >= 0 ? backend.winner : null;
      this.thinking = backend.thinking ?? undefined;
      this.playedCounts = backend.played_counts ?? {};
      this.legalActions = backend.legal_actions.map((action) => ({
        index: action.index,
        type: action.type,
        rank: action.rank,
        cards: action.cards.map(mapCard),
      }));

      this.lastPlayedCards = backend.last_play ? backend.last_play.cards.map(mapCard) : [];
      this.lastPlayedCardsByPlayer = [null, null, null, null];
      for (let seat = 0; seat < 4; seat++) {
        const play = backend.played_by_seat?.[seat];
        if (play) this.lastPlayedCardsByPlayer[seat] = play.cards.map(mapCard);
      }

      this.players = backend.players.map((player, index) => ({
        id: player.id,
        name: player.name,
        hand: player.hand.map(mapCard),
        cardsCount: player.cards_count,
        isHuman: player.is_human || index === 0,
        isTurn: player.is_turn,
        level: player.level,
        score: player.score,
      }));

      if (!backend.is_over && this.currentPlayerIndex === 0) {
        if (this.legalActions.length === 1 && this.legalActions[0].type === 'PASS') {
          window.setTimeout(() => this.passTurn(), 900);
        } else if (this.isAutoPlay) {
          const token = this.stateToken;
          window.setTimeout(() => {
            if (token !== this.stateToken || !this.isAutoPlay || this.currentPlayerIndex !== 0) return;
            this.triggerAi();
          }, 1200);
        }
      }

      // 手牌变了只修剪插牌序列，绝不重新分组：重新分组会按新牌重算覆盖，
      // 托管连出几手时整排牌就会来回跳。
      if (this.arrangeEnabled) this.pruneArrange();
      else this.arrangeSlots = [];

      // 本局打完手牌清空后序列会归零，新一局发完牌时补一次分组
      if (this.arrangeEnabled && !this.arrangeSlots.length && this.isHumanTurn && !backend.is_over) {
        this.arrangeHand(true);
      }

      this.playEventSounds(previous, first);
    },

    playEventSounds(
      previous: { playSig: string; current: number; status: GameStatus; playType: string; playRank: string | null },
      first: boolean,
    ) {
      this.hasSynced = true;
      if (first) return;

      const signature = this.lastPlayedCards.map((card) => card.uid).join(',');
      if (signature && signature !== previous.playSig) {
        const bomb = BOMB_TYPES.has(previous.playType);
        // 报牌音色跟着出牌的人走：Max（下家）男声，其余女声
        const voice = SEAT_VOICE[this.lastPlayerIndex ?? 0] ?? 'female';
        sfx.clip(bomb ? 'bomb' : 'play', { gain: 0.85 });
        // 「啪」+ 报牌：炸弹/王炸的音效长，语音压在后面一点
        sfx.reportPlay(previous.playType, previous.playRank, {
          gain: 0.95,
          delay: bomb ? 0.45 : 0.16,
          voice,
        });
        if (bomb) this.shakeAt++;
      } else if (signature && signature === previous.playSig && this.currentPlayerIndex !== previous.current) {
        // 过牌的人是上一轮轮到的那位（previous.current）
        sfx.clip(this.currentPlayerIndex === 0 ? 'pass_guo' : 'pass_buyao', {
          voice: SEAT_VOICE[previous.current] ?? 'female',
        });
      }

      if (this.currentPlayerIndex === 0 && previous.current !== 0 && this.status === 'playing') {
        sfx.clip('turn');
      }
      if (this.status === 'settlement' && previous.status !== 'settlement') {
        window.setTimeout(() => sfx.clip(this.winnerId === 0 ? 'win' : 'lose'), 240);
      }
    },

    toggleAutoPlay() {
      sfx.play('toggle');
      this.isAutoPlay = !this.isAutoPlay;
      if (this.isAutoPlay && this.currentPlayerIndex === 0 && !this.winnerId) {
        window.setTimeout(() => {
          if (this.isAutoPlay && this.currentPlayerIndex === 0) this.triggerAi();
        }, 1000);
      }
    },

    async arrangeHand(silent = false) {
      if (!this.gameId || this.winnerId !== null || !this.isHumanTurn) return;
      const seq = ++this.arrangeSeq;
      try {
        const result = await gameApi.arrange(this.gameId);
        // 连点或期间已经出了牌，只认最后一次请求
        if (seq !== this.arrangeSeq) return;
        this.arrangeSlots = result.groups.flatMap((group, index) =>
          group.cards.map((card) => ({ label: card.id, group: index })),
        );
        this.arrangeEnabled = true;
        this.pruneArrange();
        // 插牌后原来的推荐是按旧手牌算的，清掉让下一次重新取
        this.suggestions = [];
        this.suggestIndex = -1;
        this.suggestedUids = [];
        if (!silent) sfx.play('suggest');
      } catch (error) {
        console.error('智能插牌失败', error);
      }
    },

    /**
     * 把插牌序列对齐到当前手牌：出掉的牌删掉，多出来的牌补到末尾，
     * 剩下的相对顺序一张都不动。这是「托管连出几手顺序不乱跳」的关键。
     */
    pruneArrange() {
      const hand = this.humanPlayer?.hand ?? [];
      if (!hand.length || !this.arrangeSlots.length) {
        this.arrangeSlots = [];
        return;
      }
      const remaining = new Map<string, number>();
      for (const card of hand) remaining.set(card.id, (remaining.get(card.id) ?? 0) + 1);
      const kept: ArrangeSlot[] = [];
      for (const slot of this.arrangeSlots) {
        const left = remaining.get(slot.label) ?? 0;
        if (left <= 0) continue;
        remaining.set(slot.label, left - 1);
        kept.push(slot);
      }
      const tail: ArrangeSlot[] = [];
      for (const card of hand) {
        const left = remaining.get(card.id) ?? 0;
        if (left <= 0) continue;
        remaining.set(card.id, left - 1);
        tail.push({ label: card.id, group: -1 });
      }
      this.arrangeSlots = [...kept, ...tail];
    },

    async cycleSuggestion(rankScores = false) {
      if (!this.gameId || this.winnerId !== null || !this.isHumanTurn || this.suggesting) return;
      if (this.suggestions.length === 0) {
        this.suggesting = true;
        const token = this.stateToken;
        try {
          const result = await gameApi.suggest(this.gameId, rankScores);
          if (token !== this.stateToken) return;
          this.suggestions = (result.top_actions ?? []).filter((action) =>
            action.cards.length > 0 || (rankScores && action.expected_score != null),
          );
        } catch (error) {
          console.error('推荐出牌失败', error);
          return;
        } finally {
          this.suggesting = false;
        }
      }
      if (this.suggestions.length) {
        this.selectSuggestion((this.suggestIndex + 1) % this.suggestions.length);
      }
    },

    selectSuggestion(index: number) {
      const suggestion = this.suggestions[index];
      if (!this.isHumanTurn || !suggestion) return;
      this.suggestIndex = index;
      const hand = this.humanPlayer?.hand ?? [];
      this.suggestedUids = labelsToUids(suggestion.cards, hand);
    },

    async playCards(_playerId: string, cards: Card[], actionIndex?: number) {
      if (!this.gameId) return;
      try {
        const state = await gameApi.playerAction(this.gameId, cards.map((card) => card.id), actionIndex);
        this.syncState(state);
        if (this.currentPlayerIndex !== 0 && !this.winnerId) this.processAiTurn();
      } catch (error) {
        console.error('出牌失败', error);
        alert('这手牌不合法，请按推荐出牌或重新选牌');
      }
    },

    async passTurn() {
      if (!this.gameId) return;
      try {
        const state = await gameApi.playerAction(this.gameId, []);
        this.syncState(state);
        if (this.currentPlayerIndex !== 0 && !this.winnerId) this.processAiTurn();
      } catch (error) {
        console.error('过牌失败', error);
      }
    },

    async triggerAi() {
      if (!this.gameId || this.winnerId !== null) return;
      try {
        const state = await gameApi.triggerAi(this.gameId);
        this.syncState(state);
        if (this.currentPlayerIndex !== 0 && !this.winnerId) this.processAiTurn();
      } catch (error) {
        console.error('托管出牌失败', error);
      }
    },

    async processAiTurn() {
      if (!this.gameId || this.winnerId !== null) return;
      window.setTimeout(async () => {
        try {
          const state = await gameApi.triggerAi(this.gameId!);
          this.syncState(state);
          if (this.currentPlayerIndex !== 0 && !this.winnerId) this.processAiTurn();
        } catch (error) {
          console.error('AI 出牌失败', error);
        }
      }, 700);
    },
  },
});
