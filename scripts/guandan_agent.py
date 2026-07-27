"""
Guandan AI — strategic card-playing agent.

Critical rule: Always verify can_beat() before returning any play action.
The engine's _find_plays can return bombs that are too weak to beat the target,
so we can't blindly trust legal_actions — we must re-validate.

Strategy:
  - When leading: prefer multi-card plays, throw low cards of preferred type
  - When following: pass when partner leads; beat opponents with minimum effort
  - Bomb management: save for emergencies
  - Finish awareness: aggressively clear hand when close to winning
"""

from __future__ import annotations
from typing import Any

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from arena.guandan_engine import classify, card_rank_value, _ht_from_dict, HandType

# Hand type priority for leading (higher = prefer more)
# Bombs excluded — we save them for defense
LEAD_PREFERENCE = [
    "straight_flush",    # 同花顺 5 cards
    "straight",          # 顺子 5 cards
    "two_three",         # 钢板 6 cards
    "three_pair",        # 三连对 6 cards
    "three_pair_combo",  # 三带二 5 cards
    "three",             # 三同张 3 cards
    "pair",              # 对子 2 cards
    "single",            # 单张 1 card
]


def choose_action(obs: dict[str, Any],
                  legal_actions: list[dict[str, Any]]) -> dict[str, Any]:
    """Pick the best action from legal_actions. Always returns a valid action."""
    hand = obs.get("hand", [])
    level = obs.get("level", "2")
    team = obs.get("your_team", "")
    trick = obs.get("current_trick", {})
    hand_type_dict = obs.get("hand_type")

    hand_size = len(hand)
    last_played_by = trick.get("last_played_by", "")

    play_actions = [a for a in legal_actions if a.get("type") == "play"]
    has_pass = any(a.get("type") == "pass" for a in legal_actions)

    if not play_actions:
        return {"type": "pass"}

    # Classify each play action
    classified: list[tuple[dict, HandType | None]] = []
    for act in play_actions:
        cards = act.get("cards", [])
        ht = classify(cards, level)
        classified.append((act, ht))

    to_beat = _ht_from_dict(hand_type_dict) if hand_type_dict else None
    is_following = has_pass and to_beat is not None

    if is_following:
        return _follow(classified, legal_actions, to_beat, obs)
    else:
        return _lead(classified, legal_actions, hand_size, level)


def _can_beat_unsafe(ht: HandType | None, to_beat: HandType | None,
                     level: str) -> bool:
    """Safe check: can ht beat to_beat? Returns False if uncertain."""
    if ht is None or to_beat is None:
        return False
    try:
        return ht.can_beat(to_beat, level)
    except Exception:
        return False


def _lead(classified: list[tuple[dict, HandType | None]],
          legal_actions: list[dict],
          hand_size: int, level: str) -> dict[str, Any]:
    """Choose a play when leading (nothing to beat)."""

    # Group non-bomb plays by type
    by_type: dict[str, list[dict]] = {}
    for act, ht in classified:
        if ht and not ht.type.startswith("bomb_") and ht.type not in (
                "heavenly_bomb", "straight_flush"):
            by_type.setdefault(ht.type, []).append(act)

    # Sort within each type by card count then rank
    for t in by_type:
        by_type[t].sort(key=lambda a: (len(a.get("cards", [])),
                                       a.get("cards", [])))

    # ── 1) Very few cards left → any play is fine ────────────
    if hand_size <= 2:
        return legal_actions[-1]

    # ── 2) 3-4 cards → biggest play first ────────────────────
    if hand_size <= 4:
        best = max(classified, key=lambda x: len(x[0].get("cards", [])))
        return best[0]

    # ── 3) Prefer multi-card plays ───────────────────────────
    for pref in LEAD_PREFERENCE:
        if pref in by_type and by_type[pref]:
            return by_type[pref][0]

    # ── 4) Fallback to any play action ───────────────────────
    pa = [a for a in legal_actions if a.get("type") == "play"]
    return pa[0] if pa else {"type": "pass"}


def _follow(classified: list[tuple[dict, HandType | None]],
            legal_actions: list[dict],
            to_beat: HandType | None,
            obs: dict[str, Any]) -> dict[str, Any]:
    """Choose a play when following (must beat something)."""
    team = obs.get("your_team", "")
    trick = obs.get("current_trick", {})
    hand_size = len(obs.get("hand", []))
    card_counts = obs.get("card_counts", {})
    finished = obs.get("finished", [])

    last_played_by = trick.get("last_played_by", "")

    def get_team(s):
        return "team_a" if s in ("player_1", "player_4") else "team_b"

    # ── Rule 1: Always pass when partner leads ──────────────
    if (last_played_by and get_team(last_played_by) == team
            and last_played_by != obs.get("your_seat")):
        return {"type": "pass"}

    if to_beat is None:
        return {"type": "pass"}

    # ── Build filtered play list: only plays that CAN beat ───
    level = obs.get("level", "2")
    valid_plays: list[dict] = []
    for act, ht in classified:
        if ht and _can_beat_unsafe(ht, to_beat, level):
            valid_plays.append(act)

    if not valid_plays:
        return {"type": "pass"}

    # ── Determine context ────────────────────────────────────
    opponent = last_played_by
    opp_cards = card_counts.get(opponent, 27) if opponent else 27
    opp_is_dangerous = opp_cards <= 4 and opponent not in finished
    im_finishing = hand_size <= 4

    # Classify valid plays
    vp_by_type: dict[str, list[dict]] = {}
    for act in valid_plays:
        cards = act.get("cards", [])
        ht = classify(cards, level)
        if ht:
            vp_by_type.setdefault(ht.type, []).append(act)
    for t in vp_by_type:
        vp_by_type[t].sort(key=lambda a: (len(a.get("cards", [])), a.get("cards", [])))

    # Check who is next to play after me — if my teammate is next,
    # I can be more conservative
    seats_op = obs.get("seats", ["player_1", "player_2", "player_3", "player_4"])
    my_seat = obs.get("your_seat", "")
    my_idx = seats_op.index(my_seat) if my_seat in seats_op else -1
    next_seat = seats_op[(my_idx + 1) % 4] if my_idx >= 0 else ""
    partner_next = next_seat and get_team(next_seat) == team and next_seat != my_seat

    # ── Rule 2: Opponent close to finishing → block HARD ────
    if opp_is_dangerous:
        # Same type smallest
        if to_beat.type in vp_by_type and vp_by_type[to_beat.type]:
            return vp_by_type[to_beat.type][0]
        # Any bomb
        for t in ("straight_flush", "heavenly_bomb", "bomb_8", "bomb_7",
                  "bomb_6", "bomb_5", "bomb_4"):
            if t in vp_by_type and vp_by_type[t]:
                return vp_by_type[t][0]
        # Any valid play at all
        return valid_plays[0]

    # ── Rule 3: I'm close to finishing → clear cards ─────────
    if im_finishing and valid_plays:
        # Same type smallest
        if to_beat.type in vp_by_type and vp_by_type[to_beat.type]:
            return vp_by_type[to_beat.type][0]
        # Fewest cards
        valid_plays.sort(key=lambda a: len(a.get("cards", [])))
        return valid_plays[0]

    # ── Rule 4: Can pass safely if partner is next player ────
    if partner_next:
        return {"type": "pass"}

    # ── Rule 5: Normal situation — play same type if possible ─
    if to_beat.type in vp_by_type and vp_by_type[to_beat.type]:
        return vp_by_type[to_beat.type][0]

    # ── Rule 6: Use bomb in normal situation only as last resort
    # (pass and let partner / next player handle it)
    return {"type": "pass"}
