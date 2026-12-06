<script setup lang="ts">
/**
 * 对手立绘：LivLiv Player 渲染的 2.5D 骨骼角色（呼吸 / 眨眼 / 视线跟随 / 头发摆动 / 口型）。
 *
 * 资源许可见 public/chars/LICENSE.md，**不属于本仓库 MIT**：
 *   - max / stella → LivLiv Featured Characters License（个人可商用，需署名）
 *   - kujiraq      → CC BY-NC-SA 4.0（禁止商业使用）
 *
 * 播放器是动态 import 的：不进主包，而且 WebGL2 不可用时直接退回静态图。
 */
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue';
import type { Player } from '@livliv-dev/player';
import { sfx } from '../lib/sfx';

const props = defineProps<{
  /** 角色名，只用于日志与 alt */
  name: string;
  /** .livliv 包地址，如 /chars/kujiraq.livliv */
  src: string;
  /** 加载中的模糊占位（角色的 cover.webp） */
  poster?: string;
  /** WebGL2 不可用 / 加载失败时的静态兜底图 */
  fallback: string;
  /** 立绘显示高度（px），宽度按模型比例推出来 */
  height: number;
  /** 轮到该玩家出牌 */
  isTurn?: boolean;
  /** 结算时的表情 */
  mood?: 'neutral' | 'smile' | 'sad' | 'surprised' | 'angry' | 'shy';
  /** 自增计数：炸弹震屏时传进来，播一次「惊」 */
  startle?: number;
}>();

const canvas = ref<HTMLCanvasElement | null>(null);
const player = shallowRef<Player | null>(null);
const ready = ref(false);
const failed = ref(false);
/** 模型宽高比（w / h），没加载出来前按立绘习惯值 */
const aspect = ref(0.673);

const MOOD_EXPR: Record<string, string | null> = {
  smile: 'smile',
  sad: 'sad',
  surprised: 'surprised',
  angry: 'angry',
  shy: 'shy',
  neutral: null,
};

let removeMouth: (() => void) | null = null;
let alive = true;

const applyMood = (mood: string | undefined) => {
  const p = player.value;
  if (!p || !ready.value) return;
  p.setExpression(MOOD_EXPR[mood ?? 'neutral'] ?? null);
};

onMounted(async () => {
  const el = canvas.value;
  if (!el) {
    failed.value = true;
    return;
  }

  let PlayerCtor: typeof Player;
  try {
    const lib = await import('@livliv-dev/player');
    PlayerCtor = lib.Player;
  } catch {
    failed.value = true;
    return;
  }
  if (!alive) return;
  if (!PlayerCtor.isSupported()) {
    failed.value = true;
    return;
  }

  let p: Player;
  try {
    p = new PlayerCtor(el, {
      idle: true,
      followPointer: 'canvas',
      maxPixelRatio: 2,
    });
  } catch {
    failed.value = true;
    return;
  }

  player.value = p;
  p.onContextLost = () => {
    // GPU 上下文被回收：这块 canvas 报废，退回静态图
    player.value = null;
    ready.value = false;
    failed.value = true;
  };

  try {
    const info = await p.load(props.src);
    if (!alive) return;
    const [w, h] = info.size;
    if (w > 0 && h > 0) aspect.value = w / h;
    ready.value = true;
    applyMood(props.mood);

    // 口型：跟游戏里正在播的报牌/呼喊语音走
    removeMouth = p.use({
      order: 10,
      update: (frame) => frame.add({ mouthOpen: sfx.level() }),
    });
  } catch (e) {
    if ((e as { name?: string } | null)?.name === 'AbortError') return;
    console.error(`[avatar] ${props.name} 加载失败`, e);
    if (alive) failed.value = true;
  }
});

watch(
  () => props.mood,
  (mood) => applyMood(mood),
);

watch(
  () => props.isTurn,
  (on) => {
    if (!on) return;
    player.value?.act('nod', 0.5);
  },
);

watch(
  () => props.startle,
  (n, prev) => {
    if (!n || n === prev) return;
    player.value?.act('hop', 0.55);
    // 这两个角色的表情只有 smile / shy / angry / sad（见 model.json），没有 surprised：
    // 传不存在的 id 会被静默忽略，所以被炸时用 angry 顶一下，别写成 surprised。
    player.value?.setExpression('angry');
    window.setTimeout(() => applyMood(props.mood), 900);
  },
);

onBeforeUnmount(() => {
  alive = false;
  removeMouth?.();
  removeMouth = null;
  const p = player.value;
  player.value = null;
  try {
    p?.dispose({ release: true });
  } catch {
    /* 上下文已经没了，忽略 */
  }
});
</script>

<template>
  <div
    class="relative shrink-0 select-none"
    :style="{ height: `${height}px`, aspectRatio: String(aspect) }"
  >
    <canvas
      v-show="ready && !failed"
      ref="canvas"
      class="block w-full h-full"
      :aria-label="name"
      style="filter: drop-shadow(0 6px 8px rgba(0, 0, 0, 0.35));"
    />

    <!-- 加载中：角色封面做一层柔边虚化占位，避免白块 -->
    <img
      v-if="!ready && !failed && poster"
      :src="poster"
      alt=""
      draggable="false"
      class="absolute inset-0 w-full h-full object-contain opacity-50 blur-[2px]"
      style="
        -webkit-mask-image: radial-gradient(closest-side, #000 45%, transparent 82%);
        mask-image: radial-gradient(closest-side, #000 45%, transparent 82%);
      "
    />

    <!-- WebGL2 不可用 / 加载失败：退回原来的静态立绘 -->
    <img
      v-if="failed"
      :src="fallback"
      :alt="name"
      class="absolute inset-0 w-full h-full object-contain"
      style="filter: drop-shadow(0 6px 8px rgba(0, 0, 0, 0.35));"
      draggable="false"
    />
  </div>
</template>
