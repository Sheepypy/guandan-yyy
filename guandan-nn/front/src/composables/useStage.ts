import { computed, reactive } from 'vue';

/**
 * 舞台尺寸。
 *
 * 手机竖屏时（触屏或窄窗口），整页会旋转 90° 显示成横屏，
 * 这时可用的「逻辑横屏尺寸」是宽 = 视口高、高 = 视口宽。
 * 布局需要的尺寸统一从这里取，避免直接用 vh/vw（旋转后方向是错的）。
 */
type Stage = { w: number; h: number; rotated: boolean };

const state = reactive<Stage>({ w: 0, h: 0, rotated: false });
let inited = false;

const isTouchDevice = () => {
  const coarse = window.matchMedia?.('(pointer: coarse)').matches ?? false;
  return coarse || (navigator.maxTouchPoints ?? 0) > 0;
};

const sync = () => {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  // 竖屏 + 触屏（或窄屏）：旋转成横屏布局
  const rotated = vh > vw && (isTouchDevice() || vw <= 900);

  state.rotated = rotated;
  state.w = rotated ? vh : vw;
  state.h = rotated ? vw : vh;

  const root = document.documentElement;
  root.style.setProperty('--app-w', `${state.w}px`);
  root.style.setProperty('--app-h', `${state.h}px`);
  root.classList.toggle('landscape-forced', rotated);
  // 舞台偏矮（手机横屏，含旋转后）时统一压缩牌面尺寸：
  // 不旋转、但窗口本来就很矮的情况也要生效，否则卡片会按桌面的 256px 渲染。
  root.classList.toggle('stage-compact', state.h > 0 && state.h < 560);
};

const init = () => {
  if (inited || typeof window === 'undefined') return;
  inited = true;
  sync();
  window.addEventListener('resize', sync);
  window.addEventListener('orientationchange', sync);
  window.visualViewport?.addEventListener('resize', sync);
};

export const useStage = () => {
  init();

  return {
    stage: state,
    rotated: computed(() => state.rotated),
    /** 高度偏矮（手机横屏）时用紧凑布局 */
    compact: computed(() => state.h > 0 && state.h < 560),
  };
};
