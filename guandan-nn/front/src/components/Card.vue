<script setup lang="ts">
import { computed } from 'vue';
import type { Card } from '../types';
import cardSprite from '../assets/cards-sprite.webp';

const props = defineProps<{
  card: Card;
  isSelected?: boolean;
  size?: 'small' | 'normal' | 'large' | 'played';
  isHidden?: boolean;
  /** 当前级牌，用于高亮（掼蛋：级牌红桃是逢人配） */
  level?: string;
}>();

const emit = defineEmits<{ (e: 'click'): void }>();

// 牌高由 CSS 变量控制（横屏时按舞台高度缩放），宽度由雪碧图比例推出
const sizeHeight = computed(() => {
  switch (props.size) {
    case 'small': return 'var(--card-h-small)';
    case 'played': return 'var(--card-h-played)';
    case 'large': return 'var(--card-h-large)';
    default: return 'var(--card-h-normal)';
  }
});

// 雪碧图为 13 列 × 5 行，单格 116×159 px，间距 2 px，外圈留白 2 px。
// 第 5 格是牌背，第 6 / 7 格是黑 / 红王，其余 52 格按点数排布。
const SPRITE_WIDTH = 1550;
const SPRITE_HEIGHT = 809;
const CELL_WIDTH = 116;
const CELL_HEIGHT = 159;
const STEP_X = 118;
const STEP_Y = 161;
const PAD_X = 2;
const PAD_Y = 2;
const BACK_CELL = 5;
const JOKER_CELL: Record<string, number> = { B: 6, R: 7 };

// 同点数四张牌的格子编号，顺序对应花色 ♠ / ♥ / ♣ / ♦。
// 注意雪碧图不是按点数顺序排放的，格子号是逐格量出来的，见 poker-game-fastrun-plus。
const CELL_BY_RANK: Record<number, readonly [number, number, number, number]> = {
  3:  [19, 34, 48, 33],
  4:  [18, 32, 47, 22],
  5:  [17, 31, 46, 11],
  6:  [16, 30, 45, 4],
  7:  [15, 29, 43, 3],
  8:  [14, 28, 42, 2],
  9:  [13, 27, 41, 1],
  10: [12, 26, 40, 54],
  11: [10, 25, 39, 53],
  12: [9, 24, 38, 52],
  13: [8, 23, 37, 51],
  14: [21, 36, 50, 55],
  15: [20, 35, 49, 44],
};

// 掼蛋后端 rank 是 "3"~"10"(T)/J/Q/K/A/2 加王 B/R，suit 是 S/H/C/D。
const RANK_VALUE: Record<string, number> = {
  '3': 3, '4': 4, '5': 5, '6': 6, '7': 7, '8': 8, '9': 9,
  T: 10, J: 11, Q: 12, K: 13, A: 14, '2': 15,
};
const SUIT_VARIANT: Record<string, number> = { S: 0, H: 1, C: 2, D: 3 };

const cell = computed(() => {
  if (props.isHidden) return BACK_CELL;
  const joker = JOKER_CELL[props.card.rank];
  if (joker) return joker;
  const rank = RANK_VALUE[props.card.rank] ?? 3;
  const variant = SUIT_VARIANT[props.card.suit] ?? 0;
  return CELL_BY_RANK[rank]?.[variant] ?? CELL_BY_RANK[3][0];
});

const spriteStyle = computed(() => {
  const index = cell.value - 1;
  const col = index % 13;
  const row = Math.floor(index / 13);
  const posX = (PAD_X + col * STEP_X) / (SPRITE_WIDTH - CELL_WIDTH) * 100;
  const posY = (PAD_Y + row * STEP_Y) / (SPRITE_HEIGHT - CELL_HEIGHT) * 100;
  return {
    backgroundImage: `url("${cardSprite}")`,
    backgroundSize: `${SPRITE_WIDTH / CELL_WIDTH * 100}% ${SPRITE_HEIGHT / CELL_HEIGHT * 100}%`,
    backgroundPosition: `${posX}% ${posY}%`,
  };
});

const isLevel = computed(() => !!props.level && props.card.rank === props.level);
const isWild = computed(() => isLevel.value && props.card.suit === 'H');

const handleClick = () => {
  if (!props.isHidden) emit('click');
};
</script>

<template>
  <div
    class="relative shrink-0 select-none transition-transform duration-200"
    :data-card-rank="isHidden ? '' : card.rank"
    :data-card-label="isHidden ? '' : card.id"
    :class="[
      isHidden ? '' : 'cursor-pointer hover:-translate-y-2',
      isSelected ? '-translate-y-6' : '',
    ]"
    :style="{ height: sizeHeight, aspectRatio: `${CELL_WIDTH} / ${CELL_HEIGHT}` }"
    @click="handleClick"
  >
    <div
      class="w-full h-full bg-no-repeat"
      :style="spriteStyle"
      role="img"
      :aria-label="isHidden ? '牌背' : `${card.suit}${card.rank}`"
      draggable="false"
    />

    <!-- 级牌 / 逢人配角标：雪碧图没有掼蛋标记，这里单独叠一层 -->
    <span
      v-if="!isHidden && (isWild || isLevel)"
      class="absolute right-0 top-0 rounded px-1 font-black leading-tight shadow"
      :class="[
        isWild ? 'bg-amber-400 text-white' : 'bg-amber-100 text-amber-700',
        size === 'played' ? 'text-[9px]' : 'text-[11px]',
      ]"
    >{{ isWild ? '配' : '级' }}</span>
  </div>
</template>
