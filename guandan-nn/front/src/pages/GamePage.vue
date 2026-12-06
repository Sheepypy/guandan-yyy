<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { useGameStore } from '../store/game';
import Hand from '../components/Hand.vue';
import RankCounter from '../components/RankCounter.vue';
import Seat from '../components/Seat.vue';
import CardView from '../components/Card.vue';
import botOne from '../assets/bots/bot1.webp';
import botTwo from '../assets/bots/bot2.webp';
import type { Card as CardType } from '../types';
import { useStage } from '../composables/useStage';
import { sfx } from '../lib/sfx';

const route = useRoute();
const store = useGameStore();
const { compact } = useStage();

const muted = ref(sfx.muted);
const toggleMute = () => {
  sfx.toggleMute();
  muted.value = sfx.muted;
};

const shaking = ref(false);
watch(
  () => store.shakeAt,
  () => {
    shaking.value = false;
    requestAnimationFrame(() => {
      shaking.value = true;
      window.setTimeout(() => (shaking.value = false), 480);
    });
  },
);

// 三家对手用 LivLiv 骨骼角色（资源在 public/chars，许可见同目录 LICENSE.md）
const CHARACTERS = {
  max: { name: 'Max', src: '/chars/max.livliv', poster: '/chars/max.cover.webp' },
  stella: { name: 'Stella', src: '/chars/stella.livliv', poster: '/chars/stella.cover.webp' },
  kujiraq: { name: 'Kujira Q', src: '/chars/kujiraq.livliv', poster: '/chars/kujiraq.cover.webp' },
} as const;

const AVATAR = {
  next: { ...CHARACTERS.max, fallback: botOne },
  partner: { ...CHARACTERS.stella, fallback: botTwo },
  previous: { ...CHARACTERS.kujiraq, fallback: botOne },
};

/** 结算时赢家笑、其他人沮丧 */
const moodFor = (seat: number): 'neutral' | 'smile' | 'sad' => {
  if (store.status !== 'settlement' || store.winnerId === null) return 'neutral';
  return store.winnerId === seat ? 'smile' : 'sad';
};

const playerName = (seat: number) => store.players[seat]?.name ?? `玩家 ${seat}`;
const finishText = computed(() =>
  store.finishOrder.map((seat, index) => `${index + 1}. ${playerName(seat)}`).join('  '),
);

const trickText = computed(() => {
  const play = store.lastPlayedCards.length ? '桌上有牌' : '新一轮领出';
  return `${play} · ${store.message}`;
});

onMounted(() => {
  store.initGame(route.query.model as string | undefined);
});

const handlePlay = (cards: CardType[]) => {
  if (store.humanPlayer) store.playCards(store.humanPlayer.id, cards);
};
</script>

<template>
  <div
    class="bg-green-800 flex flex-col overflow-hidden relative"
    :class="[compact ? 'px-2 py-1' : 'p-3', shaking ? 'table-shake' : '']"
    :style="{ height: 'var(--app-h, 100dvh)' }"
  >
    <!-- 顶部：级牌、局数、记牌器。文字与记牌器并排，省下一行高度 -->
    <div class="shrink-0 z-20 flex items-center justify-between gap-2" :class="compact ? 'gap-1' : 'gap-3'">
      <div class="flex items-center gap-2 text-white min-w-0">
        <span class="rounded-full bg-amber-500 text-black font-black px-3 py-0.5 shrink-0" :class="compact ? 'text-xs' : 'text-sm'">
          {{ store.level }} 级
        </span>
        <span class="font-bold shrink-0" :class="compact ? 'text-xs' : 'text-base'">第 {{ store.round }} 局</span>
        <span class="text-white/80 truncate" :class="compact ? 'text-[11px]' : 'text-sm'">{{ trickText }}</span>
      </div>
      <RankCounter
        :counts="store.remainingByRank"
        :level="store.level"
        :compact="compact"
      />
    </div>

    <!-- 三家对手 -->
    <div
      class="flex justify-between items-start shrink-0 z-10"
      :class="compact ? 'mt-1 px-1' : 'mt-2 px-4'"
    >
      <Seat
        :player="store.opponent1"
        label="下家"
        :avatar="AVATAR.next"
        :played="store.lastPlayedCardsByPlayer[1]"
        :level="store.level"
        :compact="compact"
        :mood="moodFor(1)"
        :startle="store.shakeAt"
      />
      <Seat
        :player="store.opponent2"
        label="对家"
        :avatar="AVATAR.partner"
        :played="store.lastPlayedCardsByPlayer[2]"
        :level="store.level"
        :compact="compact"
        :mood="moodFor(2)"
        :startle="store.shakeAt"
        center
      />
      <Seat
        :player="store.opponent3"
        label="上家"
        :avatar="AVATAR.previous"
        :played="store.lastPlayedCardsByPlayer[3]"
        :level="store.level"
        :compact="compact"
        :mood="moodFor(3)"
        :startle="store.shakeAt"
        mirror
      />
    </div>

    <!-- 中央提示与 AI 决策面板 -->
    <div class="flex-1 flex flex-col items-center justify-center min-h-0 relative overflow-hidden">
      <!-- 桌面当前这一手牌：手机横屏只显示这一份，各家不再各占一行 -->
      <div v-if="store.lastPlayedCards.length" class="flex flex-wrap justify-center gap-0.5 max-w-[80%] pointer-events-none">
        <CardView
          v-for="card in store.lastPlayedCards"
          :key="card.uid"
          :card="card"
          size="played"
          :level="store.level"
        />
      </div>
      <div
        v-if="!store.lastPlayedCards.length && !store.isHumanTurn"
        class="text-white/45 font-bold border-2 border-white/15 rounded-lg pointer-events-none"
        :class="compact ? 'text-xs px-3 py-1' : 'text-lg px-5 py-3'"
      >
        {{ store.message || '等待出牌…' }}
      </div>

      <div
        v-if="store.thinking && !compact"
        class="absolute right-0 top-0 w-60 bg-black/45 backdrop-blur-md text-white rounded-xl p-3 border border-white/15"
      >
        <div class="text-xs text-white/60 mb-2">
          AI 决策参考 · 座位 {{ store.thinking.player_idx }}
        </div>
        <div
          v-for="action in store.thinking.top_actions.slice(0, 3)"
          :key="action.play"
          class="text-xs mb-1.5 flex justify-between gap-2"
          :class="action.play === store.thinking.chosen_play ? 'text-amber-300 font-bold' : 'text-white/70'"
        >
          <span class="truncate">{{ action.play }}</span>
          <span>{{ (action.prob * 100).toFixed(0) }}%</span>
        </div>
      </div>
    </div>

    <!-- 自己 -->
    <div class="relative shrink-0 z-30 flex flex-col items-center">
      <div
        v-if="store.isHumanTurn && !compact"
        class="text-yellow-300 font-bold animate-bounce mb-1"
        :class="compact ? 'text-xs' : 'text-base'"
      >
        {{ store.message || '轮到你出牌' }}
      </div>
      <!-- 自己上轮出的牌：手机端由桌面中央统一显示，宽屏才浮在手牌上方 -->
      <div
        v-if="store.lastPlayedCardsByPlayer[0]?.length && !compact"
        class="absolute bottom-full left-0 right-0 mb-1 flex flex-wrap justify-center gap-0.5 max-w-full pointer-events-none"
      >
        <CardView
          v-for="card in store.lastPlayedCardsByPlayer[0]!"
          :key="card.uid"
          :card="card"
          size="played"
          :level="store.level"
        />
      </div>
      <Hand
        v-if="store.humanPlayer"
        :cards="store.orderedHand"
        :isHuman="true"
        :isTurn="store.isHumanTurn"
        :pick-ids="store.suggestedUids"
        :suggest-count="store.suggestIndex + 1"
        :suggest-total="store.suggestions.length"
        :level="store.level"
        :can-pass="store.canPass"
        :action-label="store.actionLabel"
        @play="handlePlay"
        @pass="store.passTurn()"
        @suggest="store.cycleSuggestion()"
        @arrange="store.arrangeHand()"
      />
    </div>

    <!-- 右下角操作 -->
    <div class="absolute z-40 flex items-center" :class="compact ? 'right-1.5 bottom-1.5 gap-1' : 'right-4 bottom-4 gap-2'">
      <button
        @click="toggleMute"
        class="rounded-full bg-black/50 text-white border border-white/30 shadow-lg"
        :class="compact ? 'w-7 h-7 text-xs' : 'w-9 h-9 text-sm'"
        :title="muted ? '打开音效' : '关闭音效'"
      >
        {{ muted ? '静音' : '音效' }}
      </button>
      <button
        @click="store.toggleAutoPlay()"
        class="rounded-full font-bold shadow-lg"
        :class="[
          compact ? 'px-2 py-1 text-[10px]' : 'px-3 py-1.5 text-xs',
          store.isAutoPlay ? 'bg-red-500 text-white' : 'bg-blue-500 text-white',
        ]"
      >
        {{ store.isAutoPlay ? '取消托管' : '托管' }}
      </button>
    </div>

    <!-- 结算 -->
    <div v-if="store.status === 'settlement'" class="fixed inset-0 bg-black/75 flex items-center justify-center z-50">
      <div class="bg-white rounded-xl shadow-2xl text-center" :class="compact ? 'p-4' : 'p-8'">
        <h2 class="font-bold text-2xl mb-2" :class="store.winnerId === 0 ? 'text-green-600' : 'text-red-600'">
          {{ store.winnerId === 0 ? '你赢了！' : '本场结束' }}
        </h2>
        <p class="mb-2 text-sm text-gray-600">名次：{{ finishText }}</p>
        <p class="mb-5 text-sm text-gray-500">
          级牌：{{ store.players.map((p) => `${p.name} ${p.level}`).join(' · ') }}
        </p>
        <button
          @click="store.initGame()"
          class="bg-blue-600 text-white rounded-full font-bold hover:bg-blue-700 px-6 py-2"
        >
          再来一局
        </button>
      </div>
    </div>
  </div>
</template>
