"""Build a card count and per-seat history from ordered screenshot observations."""

from collections import Counter

from ..guandan.engine.types import DIGITAL

# Counterclockwise action order in the table view.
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
    cleared_passes = set()
    for record in records[1:]:
        observation = record.get("recognition", {})
        plays = observation.get("last_plays", {})
        states = observation.get("states", {})
        turn = record["turn"]
        round_plays = {}
        last_actions = {seat: events[-1]["turn"] for seat, events in history.items() if events}
        for seat in SEATS:
            cards = plays.get(seat, [])
            state = states.get(seat)
            if seat == "self" and state == "pending":
                round_plays[seat] = {"status": "pending"}
                previous.pop(seat, None)
                cleared_passes.discard(seat)
                continue
            if state == "pass":
                event = {"turn": turn, "cards": [], "status": "pass", "counted": False}
                round_plays[seat] = event
                if previous.get(seat) == "pass":
                    last_pass = history[seat][-1]["turn"]
                    # A missing label alone may be a recognition miss. Require
                    # both a cleared row and evidence that play came back around.
                    if seat not in cleared_passes or not all(
                        last_actions.get(other, -1) > last_pass
                        for other in SEATS if other != seat
                    ):
                        cleared_passes.discard(seat)
                        continue
                history[seat].append(event)
                previous[seat] = "pass"
                cleared_passes.discard(seat)
                continue
            if seat in plays and not cards and previous.get(seat) == "pass":
                cleared_passes.add(seat)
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
            "allow_partial": "states" in probe,
            "inferred_plays": probe.get("inferred_plays", probe.get("inferred_straights", [])),
        }})
    summary = summarize_game(projected)
    summary["initial_hand"] = opening.get("hand", [])
    return summary
