<script setup lang="ts">
import { computed } from 'vue';
import { useStage } from '../composables/useStage';

const { stage } = useStage();

// stage.w / stage.h 已是旋转后的逻辑尺寸（rotate 前先按这个大小铺好）
const stageStyle = computed(() =>
  stage.rotated ? { width: `${stage.w}px`, height: `${stage.h}px` } : undefined
);
</script>

<template>
  <div class="stage-root" :class="{ 'stage-root--rotated': stage.rotated }">
    <div class="stage-box" :class="{ 'stage-box--rotated': stage.rotated }" :style="stageStyle">
      <slot />
    </div>
  </div>
</template>
