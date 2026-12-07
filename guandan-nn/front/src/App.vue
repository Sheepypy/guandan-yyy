<script setup lang="ts">
import LandscapeFrame from './components/LandscapeFrame.vue';
import { useRoute } from 'vue-router';
const route = useRoute();
</script>

<template>
  <router-view v-if="route.name === 'simple'" />
  <LandscapeFrame v-else>
    <router-view />
  </LandscapeFrame>
</template>
