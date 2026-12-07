<script setup lang="ts">
import { ref, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { gameApi } from '../api/game';
import { useStage } from '../composables/useStage';

const router = useRouter();
const models = ref<string[]>([]);
const selectedModel = ref<string>('');
const { compact } = useStage();

onMounted(async () => {
  try {
    models.value = await gameApi.getModels();
    if (models.value.length > 0) {
      selectedModel.value = models.value[0];
    }
  } catch (e) {
    console.error("Failed to load models", e);
  }
});

const startGame = () => {
  router.push({ path: '/game', query: { model: selectedModel.value } });
};
</script>

<template>
  <div
    class="bg-gradient-to-br from-green-800 to-green-900 flex items-center justify-center text-white overflow-hidden"
    :class="compact ? 'flex-row gap-8 p-6' : 'flex-col p-4'"
    :style="{ height: 'var(--app-h, 100dvh)' }"
  >
    <div class="text-center" :class="compact ? 'mb-0' : 'mb-12'">
      <h1 class="font-bold drop-shadow-lg" :class="compact ? 'text-5xl mb-2' : 'text-6xl mb-4'">掼蛋 AI 对战</h1>
      <p class="opacity-80" :class="compact ? 'text-base' : 'text-xl'">四人两副牌 · 对家配合 · 进贡升级</p>
    </div>

    <div
      class="bg-white/10 backdrop-blur-md rounded-2xl shadow-xl border border-white/20 w-full"
      :class="compact ? 'p-6 max-w-sm' : 'p-8 max-w-md'"
    >
      <div class="space-y-4">

        <div v-if="models.length > 0">
          <label class="block text-left text-sm font-bold mb-2 opacity-80">Select AI Model:</label>
          <select v-model="selectedModel" class="w-full p-3 bg-black/20 border border-white/20 rounded-lg text-white focus:outline-none focus:border-yellow-500 transition-colors">
            <option v-for="m in models" :key="m" :value="m" class="bg-gray-800">{{ m }}</option>
          </select>
        </div>

        <button
          @click="startGame"
          class="w-full py-4 bg-yellow-500 hover:bg-yellow-400 text-black font-bold text-xl rounded-lg shadow-lg transition-all transform hover:scale-105 active:scale-95"
        >
          Start Game
        </button>
        <router-link to="/simple" class="block w-full py-3 text-center border border-white/60 rounded-lg">打开简洁版牌桌</router-link>

        <div v-if="!compact" class="text-center text-sm opacity-60 mt-4">
          <p>四人两副牌，规则由 DanKS 掼蛋引擎判定。</p>
          <p>点「推荐」可查看合法出牌方案。</p>
        </div>
      </div>
    </div>
  </div>
</template>
