"""Build a card count and per-seat history from ordered screenshot observations."""

from collections import Counter

from ..guandan.engine.types import DIGITAL

SEATS = ("self", "right", "opposite", "left")


def summarize_game(records):
    opening = records[0].get("recognition", {})
    hand = opening.get("hand", [])
    level = opening.get("levels", {}).get("current")
    deck = Counter({card: 2 for card in DIGITAL})
    own = Counter(hand)
    ready = len(hand) == 27 and not (own - deck) and level in set("23456789TJQKA")
    unseen = deck - own if ready else None
    previous = {}
    history = {seat: [] for seat in SEATS}
    rounds = {}
    previous_hand = own if ready else None
    previous_turn = records[0].get("turn", 0)
    for record in records[1:]:
        observation = record.get("recognition", {})
        plays = observation.get("last_plays", {})
        states = observation.get("states", {})
        hand = observation.get("hand")
        before_self_play = observation.get("before_self_play", False)
        hand_delta = None
        if "states" in observation:
            current = Counter(hand) if hand else None
            if ready and current and not (current - own):
                if previous_hand is not None and not (current - previous_hand):
                    hand_delta = previous_hand - current
                previous_hand = current
            else:
                previous_hand = None
        round_plays = {}
        if before_self_play:
            pending = {"turn": record["turn"], "cards": [], "status": "pending", "counted": False}
            round_plays["self"] = pending
            history["self"].append(pending)
            previous_play = rounds.get(previous_turn, {}).get("self")
            if previous_play and previous_play["status"] == "pending":
                if hand_delta is None:
                    previous_play["status"] = "unknown"
                else:
                    previous_play.update(
                        cards=list(hand_delta.elements()),
                        status="played" if hand_delta else "pass",
                        source="hand_diff",
                    )
        for seat in SEATS:
            if before_self_play and seat == "self":
                continue
            cards = plays.get(seat, [])
            state = states.get(seat)
            if state == "pass":
                event = {"turn": record["turn"], "cards": [], "status": "pass", "counted": False}
                round_plays[seat] = event
                if before_self_play or previous.get(seat) != "pass":
                    history[seat].append(event)
                previous[seat] = "pass"
                continue
            if seat == "self" and state == "pending":
                round_plays[seat] = {"status": "pending"}
                continue
            if not cards:
                continue
            play = Counter(card for card in cards if card)
            if play - deck:
                continue
            event = {"turn": record["turn"], "cards": cards, "counted": False,
                     "status": "partial" if None in cards else "played"}
            if seat in observation.get("inferred_plays", []):
                event["source"] = "play_rules"
            round_plays[seat] = event
            signature = tuple(cards) if None in cards else play
            if previous.get(seat) == signature:
                continue
            # A later view can reveal slots that were obscured in the same row.
            last = history[seat][-1] if history[seat] else None
            if (None in cards and last and last["status"] == "played" and previous.get(seat) == Counter(last["cards"])
                and len(last["cards"]) == len(cards) and play
                and all(b is None or a == b for a, b in zip(last["cards"], cards))):
                continue
            if last and last["status"] == "partial" and previous.get(seat) == tuple(last["cards"]):
                old = last["cards"]
                if len(old) == len(cards) and any(a and a == b for a, b in zip(old, cards)) and all(
                    a is None or b is None or a == b for a, b in zip(old, cards)
                ):
                    combined = [a or b for a, b in zip(old, cards)]
                    total = Counter(card for card in combined if card)
                    added = total - Counter(card for card in old if card) if last["counted"] else total
                    if unseen is not None and seat != "self" and not (added - unseen):
                        unseen.subtract(added)
                        last["counted"] = True
                    last["cards"] = combined
                    last["status"] = "partial" if None in combined else "played"
                    previous[seat] = tuple(combined) if None in combined else total
                    continue
            previous[seat] = signature
            counted = False
            if unseen is not None and seat != "self" and play and not (play - unseen) and (
                event["status"] == "played" or observation.get("allow_partial")
            ):
                unseen.subtract(play)
                counted = True
            event["counted"] = counted
            history[seat].append(event)
        rounds[record["turn"]] = round_plays
        previous_turn = record["turn"]
    return {
        "initialized": ready,
        "initial_hand": hand,
        "level": level,
        "unseen_total": unseen.total() if unseen is not None else None,
        "unseen": dict(+unseen) if unseen is not None else None,
        "history": history,
        "rounds": rounds,
    }


def summarize_probe(records):
    """Run a separate tracker from complete observations by the candidate model."""
    opening = records[0].get("recognition", {}).get("opening_probe")
    if not opening or "error" in opening:
        return None
    sample = {"hand": opening.get("hand", []) if opening.get("valid") else [],
              "levels": {"current": opening.get("level")}}
    projected = [{"recognition": sample}]
    for row in records[1:]:
        probe = row.get("recognition", {}).get("table_probe", {})
        projected.append({"turn": row["turn"], "recognition": {
            "last_plays": probe.get("plays", {}),
            "states": probe.get("states", {}),
            "hand": probe.get("hand"),
            "before_self_play": "plays" in probe,
            "allow_partial": "states" in probe,
            "inferred_plays": probe.get("inferred_plays", probe.get("inferred_straights", [])),
        }})
    summary = summarize_game(projected)
    summary["initial_hand"] = opening.get("hand", [])
    return summary
