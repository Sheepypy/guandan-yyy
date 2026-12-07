<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useGameStore } from '../store/game';
import { gameApi } from '../api/game';
import { sfx } from '../lib/sfx';
import type { Card } from '../types';

const store = useGameStore();
const models = ref<string[]>([]);
const recommendationModels = ref<string[]>([]);
const model = ref('danks-v3-top10');
const scoreModel = 'danks-rank-score';
const recommendationModel = ref(scoreModel);
const selected = ref<string[]>([]);
const busy = ref(false);
const error = ref('');
const started = ref(false);
const previousMuted = sfx.muted;
const previousTitle = document.title;
document.title = '简洁牌桌';
sfx.setMuted(true);
onBeforeUnmount(() => { sfx.setMuted(previousMuted); document.title = previousTitle; });

onMounted(async () => {
  try {
    [models.value, recommendationModels.value] = await Promise.all([
      gameApi.getModels(), gameApi.getRecommendationModels(),
    ]);
  }
  catch { error.value = '无法连接游戏服务，请确认后端已启动。'; }
});
watch(() => store.stateToken, () => { selected.value = []; });
watch(() => store.suggestedUids, (ids) => { selected.value = [...ids]; });

const seatNames = ['你', '下家', '对家（队友）', '上家'];
const selectedCards = computed(() => store.orderedHand.filter(card => selected.value.includes(card.uid)));
const suggestion = computed(() => store.suggestions[store.suggestIndex]);
const resultLabels = ['双上', '1、3名', '1、4名', '对方1、4名', '对方1、3名', '对方双上'];
const ranks = ['2','3','4','5','6','7','8','9','T','J','Q','K','A','B','R'];
const handGroups = computed(() => {
  const groups = new Map<string, Card[]>();
  for (const card of store.orderedHand) {
    const group = groups.get(card.rank) ?? [];
    group.push(card);
    groups.set(card.rank, group);
  }
  const power = (rank: string) => rank === 'B' ? 16 : rank === 'R' ? 17 : rank === store.level ? 15 : ranks.indexOf(rank) + 2;
  return [...groups.entries()].sort(([a], [b]) => power(b) - power(a)).map(([rank, cards]) => ({
    rank, cards: [...cards].sort((a, b) => 'SHCD'.indexOf(a.suit) - 'SHCD'.indexOf(b.suit)),
  }));
});
const suits: Record<string, string> = { S: '♠', H: '♥', C: '♣', D: '♦' };
function face(card: Pick<Card, 'rank' | 'suit'>) {
  if (card.rank === 'B') return '小王';
  if (card.rank === 'R') return '大王';
  return `${suits[card.suit] ?? ''}${card.rank === 'T' ? '10' : card.rank}`;
}
function cardLabel(id: string) {
  return face({ suit: id[0], rank: id.slice(1) });
}
function formatScore(score: number) {
  return (score > 0 ? '+' : '') + score.toFixed(2);
}
function isRed(card: Card) { return card.suit === 'H' || card.suit === 'D' || card.rank === 'R'; }
function toggle(card: Card) {
  selected.value = selected.value.includes(card.uid)
    ? selected.value.filter(id => id !== card.uid) : [...selected.value, card.uid];
}
async function start() {
  busy.value = true; error.value = ''; selected.value = [];
  try {
    const previousId = store.gameId;
    await store.initGame(model.value, recommendationModel.value);
    if (!store.gameId || store.gameId === previousId) throw new Error('无法创建对局');
    started.value = true;
  } catch { error.value = '创建对局失败，请检查后端服务。'; }
  finally { busy.value = false; }
}
async function play() {
  if (!store.humanPlayer || !selectedCards.value.length) return;
  busy.value = true;
  try {
    const current = suggestion.value;
    const picked = selectedCards.value.map(card => card.id).sort();
    const recommended = current?.cards.slice().sort() ?? [];
    const actionIndex = picked.length === recommended.length && picked.every((id, i) => id === recommended[i])
      ? current?.action_index ?? undefined : undefined;
    await store.playCards(store.humanPlayer.id, selectedCards.value, actionIndex);
  }
  finally { busy.value = false; }
}
async function pass() {
  busy.value = true;
  try { await store.passTurn(); }
  finally { busy.value = false; }
}
async function suggest() {
  if (store.suggestions.length) return;
  busy.value = true; error.value = '';
  try {
    await store.cycleSuggestion(true);
    if (!store.suggestions.length) error.value = '没有取得出牌建议，请重试。';
  } finally { busy.value = false; }
}
async function changeModel(event: Event) {
  const target = event.target as HTMLSelectElement;
  const next = target.value;
  if (!store.gameId || next === recommendationModel.value) return;
  busy.value = true; error.value = '';
  try {
    await gameApi.changeModel(store.gameId, next);
    recommendationModel.value = next;
    store.suggestions = []; store.suggestIndex = -1; store.suggestedUids = [];
    selected.value = [];
  } catch {
    target.value = recommendationModel.value;
    error.value = '切换失败，请在自己的回合重试。';
  } finally { busy.value = false; }
}
</script>

<template>
  <main class="simple-page">
    <header class="header">
      <div><h1>牌桌</h1><p>简洁版 · 四人对局</p></div>
      <router-link to="/">返回原版</router-link>
    </header>

    <section v-if="!started" class="panel setup">
      <h2>开始对局</h2>
      <label for="simple-model">选择电脑玩家模型</label>
      <select id="simple-model" v-model="model">
        <option v-for="name in models" :key="name" :value="name">{{ name }}</option>
      </select>
      <button class="primary" :disabled="busy || !models.length" @click="start">{{ busy ? '正在发牌…' : '开始游戏' }}</button>
      <p class="muted">对家为队友。你的推荐默认按名次评分。</p>
    </section>

    <template v-else>
      <section class="status panel" aria-label="对局状态">
        <div><span>当前级牌</span><strong>{{ store.level === 'T' ? '10' : store.level }}</strong></div>
        <div><span>局数</span><strong>第 {{ store.round }} 局</strong></div>
        <div class="status-message"><span>当前状态</span><strong>{{ store.message || (store.isHumanTurn ? '轮到你' : '等待其他玩家') }}</strong></div>
        <label class="model-switch">我的推荐模型
          <select :value="recommendationModel" :disabled="busy || !store.isHumanTurn" @change="changeModel">
            <option v-for="name in recommendationModels" :key="name" :value="name">{{ name === scoreModel ? 'DanKS · 名次评分' : name }}</option>
          </select>
        </label>
        <button :disabled="busy" @click="start">重新开始</button>
      </section>

      <section class="table-layout" aria-label="四人牌桌">
        <article v-for="(seat, index) in store.players" :key="seat.id" class="seat panel" :class="[`seat-${index}`, { active: seat.isTurn }]">
          <div class="seat-heading"><strong>{{ seatNames[index] }}</strong><span v-if="seat.isTurn">行动中</span></div>
          <p>剩余 {{ seat.cardsCount }} 张 <span v-if="store.finishOrder.includes(index)"> · 已出完</span></p>
        </article>
      <div v-for="(seat, index) in store.players" :key="`play-${seat.id}`" class="play-position" :class="`play-${index}`" :aria-label="`${seatNames[index]}的出牌`">
        <div v-if="store.lastPlayedCardsByPlayer[index]?.length" class="mini-cards">
          <span v-for="(card, n) in store.lastPlayedCardsByPlayer[index]" :key="n" class="table-card" :class="{ red: isRed(card) }">{{ face(card) }}</span>
        </div>
        <span v-else-if="store.lastPlayedCardsByPlayer[index]" class="pass-label">不出</span>
      </div>
      <div class="table-play">
        <div><h2>牌桌</h2><p class="muted">{{ store.lastPlayerIndex === null ? '新一轮领出' : `当前由${seatNames[store.lastPlayerIndex]}领先` }}</p></div>
      </div>
      </section>

      <section class="panel hand-panel">
        <div class="section-heading"><div><h2>我的手牌 <small>{{ store.orderedHand.length }} 张</small></h2><p class="muted">点击牌面选择，再点击出牌</p></div><button :disabled="!selected.length || busy" @click="selected = []">清空选择</button></div>
        <div class="hand-and-advice">
        <div class="hand-controls">
        <div class="hand" aria-label="我的手牌">
          <div v-for="group in handGroups" :key="group.rank" class="card-stack">
          <button v-for="card in group.cards" :key="card.uid" class="playing-card" :class="{ selected: selected.includes(card.uid), red: isRed(card) }" :disabled="!store.isHumanTurn || busy" :aria-pressed="selected.includes(card.uid)" :aria-label="face(card)" @click="toggle(card)">
            <span>{{ face(card) }}</span><small v-if="card.suit === 'H' && card.rank === store.level">配</small>
          </button>
          </div>
        </div>
        <div class="actions">
          <button class="primary" :disabled="!store.isHumanTurn || !selected.length || busy" @click="play">{{ store.actionLabel }}{{ selected.length ? `（${selected.length}）` : '' }}</button>
          <button :disabled="!store.isHumanTurn || !store.canPass || busy" @click="pass">不出</button>
          <button :disabled="!store.isHumanTurn || busy || !!store.suggestions.length" @click="suggest">{{ store.suggesting ? '计算中…' : '推荐' }}</button>
        </div>
        </div>
        <aside class="advice" aria-label="推荐评分" :aria-busy="store.suggesting">
          <div class="advice-heading"><h2>推荐出牌</h2><span v-if="store.phase === 'play'">预计得分</span></div>
          <p v-if="store.suggesting" class="muted">正在模拟本副结果…</p>
          <p v-else-if="!store.suggestions.length" class="muted">轮到你时点击「推荐」。</p>
          <template v-else>
            <button v-for="(item, index) in store.suggestions" :key="index"
              class="advice-row" :aria-pressed="store.suggestIndex === index"
              :disabled="busy || !store.isHumanTurn" @click="store.selectSuggestion(index)">
              <span>{{ item.cards.length ? item.play : '不出' }}
                <small v-if="item.cards.length">{{ item.cards.map(cardLabel).join(' ') }}</small>
              </span>
              <strong v-if="store.phase === 'play'">{{ item.expected_score != null ? formatScore(item.expected_score) : '—' }}</strong>
            </button>
            <p v-if="suggestion?.result_counts?.length" class="muted">
              {{ suggestion.result_counts.reduce((a, b) => a + b, 0) }} 次模拟：
              {{ suggestion.result_counts.map((count, index) => `${resultLabels[index]} ${count} 次`).join(' · ') }}
            </p>
            <p v-else-if="store.phase !== 'play'" class="muted">进贡和还贡阶段只给选牌建议，出牌阶段会计算名次得分。</p>
            <p v-else class="muted">本次未返回预计得分。</p>
          </template>
        </aside>
        </div>
        <p v-if="store.status === 'settlement'" class="result">本局结束：{{ store.finishOrder.map((seat, i) => `${i + 1}. ${seatNames[seat]}`).join('　') }}</p>
      </section>

      <section class="panel counter"><h2>剩余牌数参考</h2><p class="muted">两副牌减去你的手牌和已出牌，不代表某一家的手牌。</p><div><span v-for="rank in ranks" :key="rank">{{ rank === 'T' ? '10' : rank === 'B' ? '小王' : rank === 'R' ? '大王' : rank }} <b>{{ store.remainingByRank[rank] }}</b></span></div></section>
    </template>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </main>
</template>

<style scoped>
.simple-page { min-height: 100vh; background: #f7f7f6; color: #1d1d1d; padding: 28px max(20px, calc((100vw - 1320px) / 2)); font-family: system-ui, sans-serif; }
.header, .section-heading, .seat-heading { display: flex; justify-content: space-between; align-items: center; gap: 16px; }
.header { margin-bottom: 22px; } h1, h2, p { margin: 0; } h1 { font-size: 25px; font-weight: 700; } h2 { font-size: 17px; font-weight: 700; } h2 small { font-size: 13px; color: #666; font-weight: 400; }
.header p, .muted, .seat p { color: #707070; font-size: 13px; } .header a { color: #333; font-size: 14px; text-decoration: underline; }
.panel { border: 1px solid #dededb; background: white; border-radius: 8px; padding: 18px; }
.setup { max-width: 440px; display: grid; gap: 14px; } label { font-size: 14px; } select { padding: 10px; border: 1px solid #aaa; border-radius: 5px; background: white; }
button { background: white; border: 1px solid #aaa; border-radius: 5px; padding: 9px 16px; color: #222; cursor: pointer; } button:hover:not(:disabled) { border-color: #222; } button:disabled { opacity: .42; cursor: not-allowed; } button.primary { background: #222; color: white; border-color: #222; }
.status { display: flex; align-items: center; gap: 36px; margin-bottom: 14px; } .status div { display: grid; gap: 4px; } .status span, .seat-play > span { color: #777; font-size: 12px; } .status strong { font-size: 15px; } .status-message { flex: 1; }
.seats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 14px; } .seat { min-width: 0; padding: 15px; } .seat.active { outline: 2px solid #333; outline-offset: -2px; } .seat-heading { font-size: 14px; } .seat-heading span { font-size: 12px; } .seat p { margin-top: 6px; } .seat-play { margin-top: 14px; min-height: 47px; } .mini-cards { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 5px; } .mini-card, .table-card { border: 1px solid #ddd; border-radius: 4px; background: white; padding: 3px 6px; font-size: 14px; font-weight: 650; }
.table-play { margin-bottom: 14px; min-height: 90px; display: flex; align-items: center; gap: 35px; } .table-play p { margin-top: 4px; } .table-card { font-size: 20px; padding: 8px 10px; }
.hand-panel { margin-bottom: 14px; } .section-heading p { margin-top: 3px; } .hand { display: flex; flex-wrap: wrap; gap: 6px; margin: 20px 0; } .playing-card { position: relative; width: 57px; height: 77px; padding: 8px 3px; font-size: 19px; font-weight: 700; text-align: center; border: 1px solid #bcbcbc; } .playing-card.selected { background: #e7e7e7; border: 2px solid #222; } .playing-card small { display: block; font-size: 11px; color: #555; } .red { color: #b52d2d; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; } .suggestion, .result { margin-top: 14px; font-size: 14px; } .suggestion span { color: #777; font-size: 12px; } .counter p { margin-top: 4px; } .counter > div { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; } .counter span { font-size: 13px; border: 1px solid #ddd; border-radius: 4px; padding: 5px 8px; } .counter b { margin-left: 4px; } .error { margin-top: 14px; font-size: 14px; }
@media (max-width: 700px) { .simple-page { padding: 16px 12px; } .seats { grid-template-columns: repeat(2, 1fr); } .status { gap: 12px; flex-wrap: wrap; } .status-message { flex-basis: 40%; } .panel { padding: 13px; } .playing-card { width: 47px; height: 65px; font-size: 16px; } .table-play { gap: 14px; flex-wrap: wrap; } }
.table-layout { display: grid; grid-template-columns: minmax(150px, 1fr) minmax(200px, 1.4fr) minmax(150px, 1fr); grid-template-areas: '. partner .' 'next center previous' '. self .'; gap: 10px; align-items: center; margin-bottom: 14px; }
.seat-0 { grid-area: self; } .seat-1 { grid-area: next; } .seat-2 { grid-area: partner; } .seat-3 { grid-area: previous; }
.table-play { grid-area: center; flex-direction: column; justify-content: center; text-align: center; gap: 6px; margin: 0; }
.table-play .mini-cards { justify-content: center; }
.hand { flex-wrap: nowrap; align-items: flex-end; overflow-x: auto; padding: 0 10px 8px 0; }
.card-stack { display: flex; flex-direction: column; flex: 0 0 auto; padding-right: 8px; }
.playing-card { display: flex; align-items: flex-start; justify-content: flex-start; flex: 0 0 auto; text-align: left; padding: 4px 5px; }
.playing-card + .playing-card { margin-top: -44px; }
.playing-card.selected { transform: translateX(6px); outline: 2px solid #222; outline-offset: -2px; }
.playing-card small { display: inline; margin-left: 2px; }
.model-switch { display: grid; gap: 4px; color: #666; font-size: 12px; }
.model-switch select { color: #222; font-size: 13px; padding: 6px; }
.table-layout { grid-template-columns: minmax(110px, 1fr) minmax(60px, .6fr) minmax(120px, 1fr) minmax(60px, .6fr) minmax(110px, 1fr); grid-template-areas: none; }
.seat-0 { grid-area: 5 / 3; } .seat-1 { grid-area: 3 / 1; } .seat-2 { grid-area: 1 / 3; } .seat-3 { grid-area: 3 / 5; }
.table-play { grid-area: 3 / 3; }
.play-position { min-width: 0; min-height: 48px; display: flex; justify-content: center; align-items: center; }
.play-position .mini-cards { justify-content: center; margin: 0; }
.play-0 { grid-area: 4 / 3; } .play-1 { grid-area: 3 / 2; } .play-2 { grid-area: 2 / 3; } .play-3 { grid-area: 3 / 4; }
.pass-label { color: #555; font-size: 14px; }
.hand-and-advice { display: grid; grid-template-columns: minmax(0, 1fr) minmax(260px, 28%); gap: 18px; align-items: end; }
.hand-controls { min-width: 0; }
.advice { display: grid; gap: 5px; border: 1px solid #dededb; border-radius: 6px; margin-top: 12px; padding: 10px; }
.advice-heading, .advice-row { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.advice-heading span, .advice-row small { color: #666; font-size: 12px; }
.advice-row { text-align: left; padding: 4px 8px; font-size: 13px; }
.advice-row small { display: block; }
.advice-row strong { font-variant-numeric: tabular-nums; }
.advice-row[aria-pressed="true"] { background: #eee; border-color: #222; }
@media (max-width: 700px) {
  .hand-and-advice { grid-template-columns: minmax(0, 1fr); gap: 0; }
  .table-layout { grid-template-columns: minmax(65px, 1fr) minmax(36px, .65fr) minmax(70px, 1fr) minmax(36px, .65fr) minmax(65px, 1fr); gap: 4px; }
  .seat { padding: 8px; } .seat-heading { display: block; } .seat-heading span { display: block; }
  .seat-play { margin-top: 6px; } .mini-card { padding: 2px 3px; font-size: 12px; }
  .playing-card + .playing-card { margin-top: -39px; }
  .table-card { padding: 4px; font-size: 13px; }
}
</style>
