"""Estimate finish-order scores from public information, without training."""

from collections import Counter
from copy import deepcopy
from random import Random

from ..guandan.engine.types import DIGITAL
from .ai import AiPolicy, label_action
from .models import ThinkingActionModel, ThinkingModel

RANK_SCORE_MODEL = "danks-rank-score"
SAMPLES = 16
PAYOUT = (3, 2, 1, -1, -2, -3)


def result_bucket(order: list[int]) -> int:
    if sorted(order) != [0, 1, 2, 3]:
        raise ValueError("模拟没有产生完整名次")
    partner = (order[0] + 2) % 4
    rank = order.index(partner) - 1
    return rank if order[0] % 2 == 0 else 5 - rank


def simulate(table, root_index, policy):
    for _ in range(432):
        messages = table.loop({"actIndex": root_index})
        for message in messages:
            if message.body.get("stage") == "episodeOver":
                return result_bucket(message.body["order"])
        actions = table.legal_moves.action_list
        if len(actions) == 1:
            root_index = 0
            continue
        seat = table.state.current_pos
        counts = [len(player.hand_cards) for player in table.players]
        ctx = {
            "seat": seat,
            "hand": table.players[seat].hand2json(),
            "greater_action": table.state.greater_action.to_json(),
            "greater_pos": table.state.greater_pos,
            "current_rank": table.rank,
            "opponent_min_count": min(counts[(seat + offset) % 4] for offset in (1, 3)),
        }
        root_index = policy.rank_actions(actions, ctx)[0][0]
    raise ValueError("模拟超过单副牌步数限制")


def recommend(table, ctx, played_counts, actions, candidate_policy: AiPolicy):
    hand, counts = ctx["hand"], ctx["public_counts"]
    visible = Counter(hand) + played_counts
    deck = Counter({card: 2 for card in DIGITAL})
    unseen = list((deck - visible).elements())
    if visible - deck or len(unseen) != sum(counts[1:]):
        raise ValueError("公开牌数不一致，无法模拟")

    # Compare the same sampled deals for every candidate.
    policy = AiPolicy("rule-smart")
    proposal = candidate_policy.suggestions(actions, ctx)
    roots = []
    for item in proposal.top_actions:
        index = item.action_index
        if index is not None and actions[index][0] != "PASS" and index not in roots:
            roots.append(index)
        if len(roots) == 5:
            break
    passing = next((index for index, action in enumerate(actions) if action[0] == "PASS"), None)
    if passing is not None:
        roots.append(passing)
    if not roots:
        roots = [policy.rank_actions(actions, ctx)[0][0]]

    rng = Random(repr((hand, counts, ctx["public_history"])))
    results = {index: [0] * len(PAYOUT) for index in roots}
    for _ in range(SAMPLES):
        rng.shuffle(unseen)
        world = deepcopy(table)
        offset = 0
        for seat in range(1, 4):
            player = world.players[seat]
            player.hand_cards = []
            player.hearts_num = 0
            for card in unseen[offset:offset + counts[seat]]:
                player.play_back([card], world.rank)
            offset += counts[seat]
        for index in roots:
            results[index][simulate(deepcopy(world), index, policy)] += 1

    rows = []
    for index, tally in results.items():
        score = sum(count * points for count, points in zip(tally, PAYOUT)) / SAMPLES
        action = actions[index]
        rows.append(ThinkingActionModel(
            play=label_action(action),
            action_index=index,
            cards=action[2] if isinstance(action[2], list) else [],
            prob=sum(tally[:3]) / SAMPLES,
            expected_score=score,
            result_counts=tally,
        ))
    rows.sort(key=lambda row: row.expected_score, reverse=True)
    return ThinkingModel(player_idx=0, chosen_play=rows[0].play, top_actions=rows)
