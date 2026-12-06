<script setup lang="ts">
import { computed } from 'vue';
import type { Card, Player } from '../types';
import CardView from './Card.vue';
import BotAvatar from './BotAvatar.vue';

interface AvatarConfig {
  name: string;
  src: string;
  poster?: string;
  fallback: string;
}

const props = defineProps<{
  player?: Player;
  avatar: AvatarConfig;
  label: string;
  played: Card[] | null;
  level: string;
  compact?: boolean;
  mirror?: boolean;
  center?: boolean;
  mood?: 'neutral' | 'smile' | 'sad' | 'angry' | 'shy';
  /** 炸弹等震动事件计数，传进去播一次受惊动作 */
  startle?: number;
}>();

const count = computed(() => props.player?.cardsCount ?? 0);
const backWidth = computed(() => (props.compact ? 26 : props.center ? 34 : 42));
const backHeight = computed(() => (props.compact ? 36 : props.center ? 48 : 58));
const backStep = computed(() => (props.compact ? 5 : 7));
const avatarHeight = computed(() => (props.compact ? 74 : props.center ? 130 : 170));

/**
 * 牌背堆叠高度上限。
 * 27 张按 7px 逐张叠会撑到 240px，把 600px 高的桌面视口挤爆，
 * 导致底部手牌被裁掉；这里只画放得下的张数，视觉上仍是一整叠。
 */
const maxStackHeight = computed(() => (props.compact ? 76 : 132));
const stackHeight = computed(() =>
  Math.min(backHeight.value + Math.max(0, count.value - 1) * backStep.value, maxStackHeight.value),
);
const backCards = computed(() => {
  const fit = Math.floor((stackHeight.value - backHeight.value) / backStep.value) + 1;
  return Array.from({ length: Math.max(1, Math.min(count.value, fit)) }, (_, i) => i + 1);
});
</script>

<template>
  <div class="relative flex flex-col items-center shrink-0" :style="{ maxWidth: compact ? '110px' : '200px' }">
    <div class="flex items-start" :class="[compact ? 'gap-1' : 'gap-2', mirror ? 'flex-row-reverse' : '']">
      <div class="flex flex-col items-center shrink-0">
        <BotAvatar
          :name="avatar.name"
          :src="avatar.src"
          :poster="avatar.poster"
          :fallback="avatar.fallback"
          :height="avatarHeight"
          :is-turn="!!player?.isTurn"
          :mood="mood"
          :startle="startle"
        />
        <div
          class="rounded-full bg-black/45 text-white font-bold whitespace-nowrap"
          :class="compact ? 'px-2 text-[11px] leading-4' : 'px-3 text-sm leading-6'"
        >
          {{ label }}
        </div>
        <div
          v-if="player?.isTurn"
          class="text-yellow-300 font-bold animate-pulse whitespace-nowrap"
          :class="compact ? 'text-[11px]' : 'text-xs'"
        >
          思考中…
        </div>
      </div>

      <div class="flex flex-col items-center">
        <div class="relative" :style="{ width: `${backWidth}px`, height: `${stackHeight}px` }">
          <div
            v-for="i in backCards"
            :key="i"
            class="absolute left-0 rounded-[3px] border border-white/75 bg-gradient-to-br from-[#33639f] to-[#17335f] shadow"
            :style="{
              top: `${(i - 1) * backStep}px`,
              width: `${backWidth}px`,
              height: `${backHeight}px`,
            }"
          >
            <div
              class="absolute inset-[2px] rounded-[2px] border border-white/30"
              style="background-image: repeating-linear-gradient(45deg, rgba(255,255,255,0.2) 0 2px, transparent 2px 6px);"
            ></div>
          </div>
        </div>
        <div class="text-white/85 whitespace-nowrap" :class="compact ? 'text-[11px]' : 'text-xs'">
          剩 {{ count }} 张 · {{ player?.level ?? '2' }}
        </div>
      </div>
    </div>

    <!-- 手机横屏空间不够，各家出牌统一由桌面中央显示；此处只在宽屏保留 -->
    <div
      v-if="played?.length && !compact"
      class="absolute top-full left-1/2 -translate-x-1/2 mt-1 flex flex-wrap justify-center gap-0.5 w-max max-w-[60vw] pointer-events-none"
    >
      <CardView
        v-for="card in played"
        :key="card.uid"
        :card="card"
        size="played"
        :level="level"
      />
    </div>
  </div>
</template>
