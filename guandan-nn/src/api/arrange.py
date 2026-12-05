"""智能插牌：把手牌拆成手数最少的牌型组合。

牌型枚举直接复用掼蛋引擎的 `first_actions`，百搭（红桃级牌）的补位
规则和引擎完全一致，不用另写一套识别逻辑。之后用带随机重启的
贪心做集合覆盖：先吃张数多的牌型，剩余的单张单独成手。

注意两副牌会出现重复牌面（两张 C2），剩余手牌必须用多重集表示。
"""

from __future__ import annotations

import random
from collections import Counter

from ..guandan.engine.python_rules import first_actions
from ..guandan.engine.types import parse

RANK_POWER = {
    "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8, "9": 9,
    "T": 10, "J": 11, "Q": 12, "K": 13, "A": 14, "B": 16, "R": 17,
}
TYPE_CN = {
    "Single": "单张",
    "Pair": "对子",
    "Trips": "三张",
    "ThreeWithTwo": "三带二",
    "TwoTrips": "钢板",
    "ThreePair": "三连对",
    "Straight": "顺子",
    "StraightFlush": "同花顺",
    "Bomb": "炸弹",
    "FourKings": "王炸",
}
# 炸弹类尽量整组保留，不要为了凑顺子拆开
BOMB_TYPES = {"Bomb", "StraightFlush", "FourKings"}
TRIALS = 64
WILD_PENALTY = 2.5


def _power(rank: str | None, level: str) -> int:
    if not rank:
        return 0
    if rank == level:
        return 15
    return RANK_POWER.get(rank, 0)


def _group_power(labels: tuple[str, ...], level: str) -> int:
    """一组的牌力按组内最小的自然牌算。

    顺子 4-8 的最小牌是 4，应该排在单张 6 前面，手牌才是从低到高的。
    百搭（红桃级牌）会被塞进小牌型里补位，算牌力时要跳过，否则
    「6 的炸弹 + 百搭」会排到 7 后面，手牌看起来是跳的。
    """
    wild = f"H{level}"
    powers = [_power(label[1], level) for label in labels if label != wild]
    return min(powers, default=0)


def _fits(group: Counter[str], remaining: Counter[str]) -> bool:
    return all(remaining[label] >= count for label, count in group.items())


def _group_value(kind: str, group: Counter[str], level: str) -> float:
    """贪心排序用的价值：张数越多越省手数，炸弹额外加权。"""
    value = float(sum(group.values()) - 1)
    if kind in BOMB_TYPES:
        value += 2.0
    # 级牌、王当百搭塞进小牌型会浪费控场牌，降权让算法尽量少动它们
    elif any(label[1] == level or label[1] in ("B", "R") for label in group):
        value -= WILD_PENALTY
    return value


def _candidates(cards: list[str], level: str) -> list[tuple[str, str, Counter[str], tuple[str, ...]]]:
    parsed = parse(cards)
    hearts = sum(1 for card in parsed if str(card) == f"H{level}")
    actions = first_actions(parsed, hearts, level)
    seen: set[tuple[str, ...]] = set()
    result = []
    for kind, rank, group in actions:
        if not group or kind == "PASS":
            continue
        # 组内按牌力升序，顺子才不会显示成 6、5、7、8、9
        labels = tuple(sorted(
            (str(card) for card in group),
            key=lambda label: (_power(label[1], level), label[0]),
        ))
        if len(labels) < 2 or labels in seen:
            continue
        seen.add(labels)
        result.append((kind, rank, Counter(labels), labels))
    return result


def _greedy(pool, remaining: Counter[str], level: str, rng: random.Random):
    groups = []
    alive = [item for item in pool if _fits(item[2], remaining)]
    while alive:
        # 价值相同的时候随机挑，多次重启能跳出贪心的局部最优
        alive.sort(key=lambda item: (-_group_value(item[0], item[2], level), rng.random()))
        picked = alive[0]
        groups.append(picked)
        remaining -= picked[2]
        alive = [item for item in alive if _fits(item[2], remaining)]
    return groups


def arrange_hand(cards: list[str], level: str) -> list[tuple[str, str | None, tuple[str, ...]]]:
    """返回按建议出牌顺序排列的牌型组，覆盖全部手牌。"""
    labels = [str(card) for card in parse(cards)]
    if not labels:
        return []
    pool = _candidates(labels, level)
    rng = random.Random(20261203)
    best: list | None = None
    best_rest: Counter[str] = Counter(labels)
    for _ in range(TRIALS):
        remaining = Counter(labels)
        groups = _greedy(pool, remaining, level, rng)
        if best is None or len(groups) + sum(remaining.values()) < len(best) + sum(best_rest.values()):
            best, best_rest = groups, Counter(remaining)
    groups = list(best or [])
    leftover = best_rest

    singles = [("Single", label[1], Counter([label]), (label,)) for label in leftover.elements()]
    groups = groups + singles

    # 出牌顺序：先小牌、后炸弹；同样牌力先走张数多的
    def order_key(item):
        kind, _rank, _counter, group_labels = item
        bomb = 1 if kind in BOMB_TYPES else 0
        return (bomb, _group_power(group_labels, level), -len(group_labels), kind)

    groups.sort(key=order_key)
    return [(kind, rank, group_labels) for kind, rank, _counter, group_labels in groups]
