import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import type { Card } from "../types";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export interface CardStack {
  layer: number;
  groupSize: number;
  lift: number;
  isFirst: boolean;
  firstIndex: number;
}

/** 同点数（或同一列 key）的牌收进同一列，纵向叠放。 */
export function stackGroups(
  cards: readonly Card[],
  keyOf: (card: Card, index: number) => string = (card) => card.rank,
): CardStack[] {
  const keys = cards.map((card, index) => keyOf(card, index));
  const size = new Map<string, number>();
  for (const key of keys) size.set(key, (size.get(key) ?? 0) + 1);

  const seen = new Map<string, number>();
  const firstIndex = new Map<string, number>();

  return cards.map((card, index) => {
    const key = keys[index];
    const layer = seen.get(key) ?? 0;
    seen.set(key, layer + 1);
    const groupSize = size.get(key) ?? 1;
    if (!firstIndex.has(key)) firstIndex.set(key, index);

    return {
      layer,
      groupSize,
      lift: groupSize - 1 - layer,
      isFirst: layer === 0,
      firstIndex: firstIndex.get(key) ?? index,
    };
  });
}

export function slotCount(
  cards: readonly Card[],
  keyOf: (card: Card, index: number) => string = (card) => card.rank,
): number {
  return new Set(cards.map((card, index) => keyOf(card, index))).size;
}

export function rankLabel(rank: string): string {
  if (rank === 'T') return '10';
  if (rank === 'B') return '小王';
  if (rank === 'R') return '大王';
  return rank;
}

export function suitSymbol(suit: string): string {
  return { S: '♠', H: '♥', C: '♣', D: '♦' }[suit] ?? '';
}

export function isRedCard(card: Card): boolean {
  return card.suit === 'H' || card.suit === 'D' || card.rank === 'R';
}
