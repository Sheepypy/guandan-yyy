<script setup lang="ts">
import { computed } from 'vue';
import { rankLabel } from '../lib/utils';

const RANKS = ['2', '3', '4', '5', '6', '7', '8', '9', 'T', 'J', 'Q', 'K', 'A', 'B', 'R'];

const props = defineProps<{
  counts: Record<string, number>;
  level?: string;
  compact?: boolean;
}>();

const cells = computed(() =>
  RANKS.map((rank) => ({
    rank,
    label: rankLabel(rank),
    count: props.counts[rank] ?? 0,
    isLevel: rank === props.level,
  })),
);
</script>

<template>
  <div class="flex justify-end shrink-0">
    <div
      class="flex w-fit max-w-full overflow-hidden rounded-md bg-white/95 shadow-md ring-1 ring-black/15"
    >
      <div
        v-for="(cell, i) in cells"
        :key="cell.rank"
        class="flex flex-col items-center"
        :class="[
          i > 0 ? 'border-l border-gray-200' : '',
          compact ? 'w-[22px]' : 'w-[30px]',
          cell.isLevel ? 'bg-amber-50' : '',
        ]"
      >
        <div
          class="w-full text-center font-black leading-none whitespace-nowrap"
          :class="[
            compact ? 'text-[11px] py-[3px]' : 'text-[14px] py-[4px]',
            cell.label.length > 1 ? 'text-[0.85em]' : '',
            cell.isLevel ? 'text-amber-600' : 'text-gray-800',
          ]"
        >
          {{ cell.label }}
        </div>
        <div
          class="w-full text-center border-t border-gray-100 font-bold leading-none tabular-nums"
          :class="[
            compact ? 'text-[12px] py-[3px]' : 'text-[15px] py-[4px]',
            cell.count > 0 ? 'text-orange-500' : 'text-gray-300',
          ]"
        >
          {{ cell.count }}
        </div>
      </div>
    </div>
  </div>
</template>
