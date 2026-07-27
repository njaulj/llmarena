"""Guandan (掼蛋) — 4-player partnership card game engine.

Rule summary:
  - 4 players, 2 teams (partners opposite each other)
  - 2 standard decks (108 cards), 27 cards per player
  - Sequential turns, counter-clockwise
  - 11 hand types (single → heavenly bomb)
  - Red heart level card serves as wild card (逢人配)
  - First to empty hand is 头游 (head swim), last is 末游
  - Finish order determines result

Game Engine Protocol (v0.2):
  create_initial_state, get_observation, get_legal_actions, apply_actions,
  is_terminal, get_result, get_current_seat, advance_phase,
  next_deadline, get_public_state, verify_seed
"""

from __future__ import annotations

import random as _random
from typing import Any

from arena.guandan_config import TURNTIME_FIRST_MS, TURNTIME_DEFAULT_MS


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SUITS = ["s", "h", "c", "d"]
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
RANK_VALUES: dict[str, int] = {r: i for i, r in enumerate(RANKS)}
LEVEL_RANK_VALUE = 13

PLAYER_SEATS = ["player_1", "player_2", "player_3", "player_4"]
TEAM_MAP = {"player_1": "team_a", "player_2": "team_b",
            "player_3": "team_b", "player_4": "team_a"}

BOMB_POWER = {
    "bomb_4": 0, "bomb_5": 1, "straight_flush": 2,
    "bomb_6": 3, "bomb_7": 4, "bomb_8": 5,
    "heavenly_bomb": 6,
}


# ---------------------------------------------------------------------------
# Card utilities
# ---------------------------------------------------------------------------

def _rank_str(card: str) -> str:
    """Extract rank string from a card. For '10s' returns '10'. For 'Sj' returns 'Sj'."""
    if card in ("Sj", "Bj"):
        return card
    return card[:-1]


def _suit(card: str) -> str:
    return card[-1] if card not in ("Sj", "Bj") else "j"


def _sorted(cards: list[str]) -> list[str]:
    def key(c):
        if c == "Bj":
            return (1, 100)
        if c == "Sj":
            return (1, 99)
        return (0, RANK_VALUES.get(_rank_str(c), -1))
    return sorted(cards, key=key)


def _full_deck(level: str = "2") -> list[str]:
    deck = [r + s for r in RANKS for s in SUITS]
    deck = deck + deck
    deck.extend(["Sj", "Bj"])
    deck.extend(["Sj", "Bj"])
    return deck


def make_deck(seed: str | None = None, level: str = "2") -> list[str]:
    _rng = _random.Random(seed)
    deck = _full_deck(level)
    _rng.shuffle(deck)
    return deck


def card_rank_value(card_or_rank: str, level: str | None = None) -> int:
    """Get effective rank value. Accepts full card ('5s') or rank ('5')."""
    if card_or_rank in ("Bj",):
        return 15
    if card_or_rank in ("Sj",):
        return 14
    # Is it already a rank string (no suit suffix)?
    if card_or_rank in RANK_VALUES:
        r = card_or_rank
    else:
        r = _rank_str(card_or_rank)
    if level and r == level:
        return LEVEL_RANK_VALUE
    return RANK_VALUES.get(r, -1)


def is_wild(card: str, level: str | None = None) -> bool:
    if level is None:
        return False
    return _rank_str(card) == level and _suit(card) == "h"


# ---------------------------------------------------------------------------
# Hand classification
# ---------------------------------------------------------------------------

class HandType:
    """Represents a classified hand."""

    def __init__(self, htype: str, prime_rank: int, length: int,
                 sub_rank: int = -1, suit: str = ""):
        self.type = htype
        self.prime_rank = prime_rank
        self.length = length
        self.sub_rank = sub_rank
        self.suit = suit

    def __repr__(self) -> str:
        return (f"HandType({self.type}, rank={self.prime_rank}, "
                f"len={self.length})")

    def can_beat(self, other: "HandType", level: str) -> bool:
        if self.type == other.type:
            if self.type in ("straight", "straight_flush", "three_pair",
                             "two_three"):
                return self.prime_rank > other.prime_rank
            return self.prime_rank > other.prime_rank
        if self._is_bomb() and not other._is_bomb():
            return True
        if self._is_bomb() and other._is_bomb():
            return self._bomb_power() > other._bomb_power()
        return False

    def _is_bomb(self) -> bool:
        return self.type in BOMB_POWER

    def _bomb_power(self) -> int:
        return BOMB_POWER.get(self.type, -1)


def classify(cards: list[str], level: str | None = None) -> HandType | None:
    """Classify card list into a HandType. Returns None if invalid."""
    n = len(cards)
    if n == 0:
        return None

    ordinary = [c for c in cards if not is_wild(c, level)]
    wilds = [c for c in cards if is_wild(c, level)]

    if wilds:
        return _classify_with_wilds(ordinary, wilds, n, level)
    return _classify_ordinary(ordinary, n, level)


def _classify_ordinary(ordinary: list[str], n: int,
                       level: str | None = None) -> HandType | None:
    if n == 0:
        return None

    rank_counts: dict[str, int] = {}
    for c in ordinary:
        r = _rank_str(c)
        rank_counts[r] = rank_counts.get(r, 0) + 1

    suits = set(_suit(c) for c in ordinary)

    ranks = sorted(rank_counts.keys(), key=lambda r: RANK_VALUES.get(r, -1))

    # Heavenly bomb
    if n == 4 and all(c in ("Sj", "Bj") for c in ordinary):
        sj = sum(1 for c in ordinary if c == "Sj")
        bj = sum(1 for c in ordinary if c == "Bj")
        if sj == 2 and bj == 2:
            return HandType("heavenly_bomb", 99, 4)
        return None

    # Single
    if n == 1:
        return HandType("single", card_rank_value(ordinary[0], level), 1)

    # Pair
    if n == 2 and len(rank_counts) == 1:
        rv = card_rank_value(list(rank_counts.keys())[0], level)
        return HandType("pair", rv, 2)

    # Three of a kind
    if n == 3 and len(rank_counts) == 1:
        rv = card_rank_value(list(rank_counts.keys())[0], level)
        return HandType("three", rv, 3)

    # Bomb (4+ same rank)
    if n >= 4 and len(rank_counts) == 1:
        r = list(rank_counts.keys())[0]
        rv = card_rank_value(r, level)
        return HandType(f"bomb_{n}", rv, n)

    # Three + pair (三带二)
    if n == 5 and len(rank_counts) == 2:
        cnts = list(rank_counts.values())
        if 3 in cnts and 2 in cnts:
            three_rank = [r for r in rank_counts if rank_counts[r] == 3][0]
            return HandType("three_pair_combo",
                          card_rank_value(three_rank, level), 5)

    # Three consecutive pairs (三连对)
    if n == 6 and len(rank_counts) == 3 and all(v == 2 for v in rank_counts.values()):
        if len(ranks) == 3 and _consecutive(ranks):
            return HandType("three_pair",
                          card_rank_value(ranks[-1], level), 6)

    # Two consecutive triples (钢板)
    if n == 6 and len(rank_counts) == 2 and all(v == 3 for v in rank_counts.values()):
        if _consecutive(ranks):
            return HandType("two_three",
                          card_rank_value(ranks[-1], level), 6)

    # Straight (5 consecutive ranks)
    if n == 5 and len(rank_counts) == 5:
        if _consecutive(ranks):
            # Check for straight flush
            if len(suits) == 1:
                return HandType("straight_flush",
                              card_rank_value(ranks[-1], level), 5)
            return HandType("straight",
                          card_rank_value(ranks[-1], level), 5)

    return None


def _consecutive(ranks: list[str]) -> bool:
    """Check if ranks form a consecutive sequence."""
    if len(ranks) < 2:
        return True
    vals = [RANK_VALUES.get(r, -1) for r in ranks]
    for i in range(1, len(vals)):
        if vals[i] != vals[i - 1] + 1:
            return False
    return True


def _classify_with_wilds(ordinary: list[str], wilds: list[str],
                         total_n: int, level: str | None) -> HandType | None:
    """Try classifications with wild cards substituted."""
    wc = len(wilds)

    if len(ordinary) == 0:
        if total_n == 1:
            return HandType("single", LEVEL_RANK_VALUE, 1)
        if total_n >= 4:
            return HandType(f"bomb_{total_n}", LEVEL_RANK_VALUE, total_n)
        if total_n == 2:
            return HandType("pair", LEVEL_RANK_VALUE, 2)
        if total_n == 3:
            return HandType("three", LEVEL_RANK_VALUE, 3)
        return None

    base_counts: dict[str, int] = {}
    for c in ordinary:
        r = _rank_str(c)
        base_counts[r] = base_counts.get(r, 0) + 1

    # Try wild cards as bombs of the most common rank
    if total_n >= 4:
        for r in list(base_counts.keys()):
            if base_counts[r] + wc == total_n:
                rv = card_rank_value(r, level)
                return HandType(f"bomb_{total_n}", rv, total_n)

    # Try as extension of each rank for pair/three
    for r in RANKS + ["Sj", "Bj"]:
        counts = dict(base_counts)
        counts[r] = counts.get(r, 0) + wc

        # Build synthetic ordinary list for classification
        syn_ordinary = list(ordinary)
        r_extra = [r] * wc  # marker
        # Try each hand size
        if total_n == 2 and counts.get(r, 0) >= 2:
            rv = card_rank_value(r, level)
            return HandType("pair", rv, 2)
        if total_n == 3 and counts.get(r, 0) >= 3:
            rv = card_rank_value(r, level)
            return HandType("three", rv, 3)

    # Try for straights — wild fills missing ranks
    if total_n == 5:
        for start in range(len(RANKS) - 4):
            needed = RANKS[start:start + 5]
            missing = [nr for nr in needed if base_counts.get(nr, 0) == 0]
            if len(missing) == wc and all(base_counts.get(nr, 0) <= 1 for nr in needed):
                rv = card_rank_value(needed[-1], level)
                return HandType("straight", rv, 5)

    return None


# ---------------------------------------------------------------------------
# Hand comparison
# ---------------------------------------------------------------------------

def hand_can_beat(played: list[str], to_beat: HandType | None,
                  level: str | None = None) -> bool:
    played_type = classify(played, level)
    if played_type is None:
        return False
    if to_beat is None:
        return True
    return played_type.can_beat(to_beat, level if level else "2")


def _ht_to_dict(ht: HandType | None) -> dict | None:
    """Convert HandType to JSON-safe dict for state storage."""
    if ht is None:
        return None
    d: dict = {"type": ht.type, "prime_rank": ht.prime_rank, "length": ht.length}
    if ht.sub_rank >= 0:
        d["sub_rank"] = ht.sub_rank
    if ht.suit:
        d["suit"] = ht.suit
    return d


def _ht_from_dict(d: dict | None) -> HandType | None:
    """Convert dict from state back to HandType for comparison."""
    if d is None:
        return None
    return HandType(d["type"], d["prime_rank"], d["length"],
                    d.get("sub_rank", -1), d.get("suit", ""))


# ---------------------------------------------------------------------------
# Guandan Engine
# ---------------------------------------------------------------------------

class GuandanEngine:

    def create_initial_state(self, config: dict[str, Any]) -> dict[str, Any]:
        level = config.get("level", "2")
        seed = config.get("seed")
        deck = make_deck(seed, level)

        hands: dict[str, list[str]] = {}
        for seat in PLAYER_SEATS:
            hands[seat] = [deck.pop(0) for _ in range(27)]

        state = {
            "level": level,
            "hands": hands,
            "team": dict(TEAM_MAP),
            "player_order": list(PLAYER_SEATS),
            "current_trick": {
                "lead_seat": PLAYER_SEATS[0],
                "last_played_by": None,
                "hand_type": None,
                "played_cards": {s: None for s in PLAYER_SEATS},
                "pass_count": 0,
                "turn_index": 0,
            },
            "finished": [],
            "current_seat": PLAYER_SEATS[0],
            "tick": 0,
            "_agent_seats": {},
        }
        return state

    def get_observation(self, state: dict[str, Any],
                        agent_id: str) -> dict[str, Any]:
        seat = self._resolve_seat(state, agent_id)
        trick = state["current_trick"]

        played = {}
        for s, cards in trick["played_cards"].items():
            if cards is not None:
                played[s] = list(cards)

        card_counts = {}
        for s in PLAYER_SEATS:
            if s != seat:
                card_counts[s] = len(state["hands"].get(s, []))

        return {
            "level": state["level"],
            "your_seat": seat,
            "hand": list(state["hands"].get(seat, [])),
            "current_trick": {
                "lead_seat": trick["lead_seat"],
                "last_played_by": trick["last_played_by"],
                "played_cards": played,
                "pass_count": trick["pass_count"],
            },
            "hand_type": trick["hand_type"],
            "last_action": state.get("last_action"),
            "card_counts": card_counts,
            "finished": list(state["finished"]),
            "your_team": state["team"].get(seat),
        }

    def get_legal_actions(self, state: dict[str, Any],
                          agent_id: str) -> list[dict[str, Any]]:
        seat = self._resolve_seat(state, agent_id)
        hand = state["hands"].get(seat, [])

        if not hand or seat in state["finished"]:
            return []

        # Only the current player can act in sequential play
        current = state.get("current_seat", PLAYER_SEATS[0])
        if seat != current:
            return []

        trick = state["current_trick"]
        level = state["level"]

        actions: list[dict[str, Any]] = []
        to_beat = _ht_from_dict(trick["hand_type"])
        if to_beat is not None:
            actions.append({"type": "pass"})

        plays = self._find_plays(hand, to_beat, level)
        for play_cards in plays:
            actions.append({"type": "play", "cards": play_cards})

        return actions

    def apply_actions(self, state: dict[str, Any],
                      actions: dict[str, dict[str, Any]]) -> dict[str, Any]:
        for agent_id, action in actions.items():
            seat = self._resolve_seat(state, agent_id)
            atype = action.get("type", "")

            if atype == "pass":
                self._do_pass(state, seat)
            elif atype == "play":
                cards = action.get("cards", [])
                self._validate_play(state, cards, seat)

        return state

    def is_terminal(self, state: dict[str, Any]) -> bool:
        return len(state["finished"]) >= 3

    def get_result(self, state: dict[str, Any]) -> dict[str, Any]:
        finished = list(state["finished"])
        unfinished = [s for s in PLAYER_SEATS if s not in finished]
        finish_order = finished + unfinished

        head_swim = finished[0] if finished else PLAYER_SEATS[0]
        head_team_value = state["team"].get(head_swim)

        partner = None
        for s in PLAYER_SEATS:
            if state["team"].get(s) == head_team_value and s != head_swim:
                partner = s
                break

        # Both members of the head team are winners
        winners = [head_swim]
        if partner:
            winners.append(partner)

        # Opponents are the other team
        opponents = [s for s in PLAYER_SEATS if s not in winners]

        partner_pos = finish_order.index(partner) + 1 if partner else 4
        promotion = 3 if partner_pos == 2 else (2 if partner_pos == 3 else 1)

        return {
            "winner": head_swim,
            "winners": winners,
            "opponents": opponents,
            "head_swim": head_swim,
            "finish_order": finish_order,
            "draw": False,
            "head_team": head_team_value,
            "promotion_levels": promotion,
        }

    def get_current_seat(self, state: dict[str, Any]) -> str:
        return state.get("current_seat", PLAYER_SEATS[0])

    def advance_phase(self, state: dict[str, Any]) -> str | None:
        trick = state["current_trick"]

        # Check if trick is over (3 passes)
        if trick["pass_count"] >= 3:
            self._resolve_trick_end(state)
            return "decision"

        n = len(PLAYER_SEATS)
        next_idx = (trick["turn_index"] + 1) % n
        next_seat = PLAYER_SEATS[next_idx]

        checked = 0
        while next_seat in state["finished"] and checked < n:
            next_idx = (next_idx + 1) % n
            next_seat = PLAYER_SEATS[next_idx]
            checked += 1

        trick["turn_index"] = next_idx
        state["current_seat"] = next_seat
        state["tick"] = state.get("tick", 0) + 1

        # After advancing, if still 3 passes (all skipped players), end trick
        if trick["pass_count"] >= 3:
            self._resolve_trick_end(state)

        return "decision"

    def next_deadline(self, state: dict[str, Any]) -> float | None:
        """Return deadline in seconds for the current tick.
        
        First turn (tick=0, initial deal): 30s to plan strategy.
        Subsequent turns: 20s for fast follow-up.
        """
        tick = state.get("tick", 0)
        if tick == 0:
            return TURNTIME_FIRST_MS / 1000.0
        return TURNTIME_DEFAULT_MS / 1000.0

    def get_public_state(self, state: dict[str, Any]) -> dict:
        trick = state["current_trick"]
        played = {}
        for s, cards in trick["played_cards"].items():
            if cards is not None:
                played[s] = list(cards)

        return {
            "level": state["level"],
            "current_trick": {
                "lead_seat": trick["lead_seat"],
                "last_played_by": trick["last_played_by"],
                "played_cards": played,
                "pass_count": trick["pass_count"],
            },
            "hand_type": trick["hand_type"],
            "last_action": state.get("last_action"),
            "card_counts": {s: len(state["hands"].get(s, []))
                           for s in PLAYER_SEATS},
            "hands": {s: list(state["hands"].get(s, []))
                     for s in PLAYER_SEATS},
            "finished": list(state["finished"]),
            "current_seat": state["current_seat"],
        }

    def verify_seed(self, state: dict[str, Any], seed: str) -> bool:
        return True

    # -- internal helpers ----------------------------------------------------

    def _validate_play(self, state: dict[str, Any], cards: list[str],
                       seat: str):
        """Validate a play and update state. Raises ValueError on failure."""
        level = state["level"]
        trick = state["current_trick"]

        played_type = classify(cards, level)
        if played_type is None:
            raise ValueError(f"invalid_hand: {cards}")

        to_beat = _ht_from_dict(trick["hand_type"])
        if to_beat is not None:
            if not played_type.can_beat(to_beat, level):
                import sys as _sys
                print(f"[guandan] hand_too_weak: seat={seat} cards={cards} "
                      f"played_type={played_type} to_beat={to_beat} "
                      f"trick_hand_type={trick['hand_type']} level={level}",
                      file=_sys.stderr, flush=True)
                raise ValueError("hand_too_weak")

        # Remove cards from hand
        hand = state["hands"].get(seat, [])
        remaining = list(hand)
        for card in cards:
            try:
                remaining.remove(card)
            except ValueError:
                raise ValueError(f"card_not_in_hand: {card}")
        state["hands"][seat] = remaining

        # Update trick state (store hand_type as dict for JSON safety)
        trick["hand_type"] = _ht_to_dict(played_type)
        trick["last_played_by"] = seat
        trick["played_cards"][seat] = list(cards)
        trick["pass_count"] = 0

        # Save last_action so other agents always see the latest play
        state["last_action"] = {
            "seat": seat,
            "played_cards": dict(trick["played_cards"]),
            "hand_type": trick["hand_type"],
            "pass_count": trick["pass_count"],
        }

        # Check if this player finished
        if not remaining and seat not in state["finished"]:
            state["finished"].append(seat)

    def _resolve_seat(self, state: dict[str, Any], agent_id: str) -> str:
        seats = state.get("_agent_seats", {})
        return seats.get(agent_id, agent_id)

    def _do_pass(self, state: dict[str, Any], seat: str) -> None:
        trick = state["current_trick"]
        trick["pass_count"] += 1
        trick["played_cards"][seat] = None
        # Save last_action so other agents see the pass
        state["last_action"] = {
            "seat": seat,
            "played_cards": dict(trick["played_cards"]),
            "hand_type": trick["hand_type"],
            "pass_count": trick["pass_count"],
        }

    def _resolve_trick_end(self, state: dict[str, Any]) -> None:
        trick = state["current_trick"]
        last_player = trick["last_played_by"]

        # ── Save last_action BEFORE clearing ──────────────────────────────
        # Other agents need to see who played what, even after trick ends
        state["last_action"] = {
            "seat": last_player,
            "played_cards": dict(trick["played_cards"]),
            "hand_type": trick["hand_type"],
            "trick_winner": last_player,
            "pass_count": trick["pass_count"],
        }

        trick["hand_type"] = None
        trick["pass_count"] = 0
        trick["played_cards"] = {s: None for s in PLAYER_SEATS}
        trick["lead_seat"] = last_player
        trick["last_played_by"] = None

        # 接风: if last player finished, partner leads
        if last_player and last_player in state["finished"]:
            partner = self._get_partner(state, last_player)
            if partner and partner not in state["finished"]:
                last_player = partner
            else:
                for s in PLAYER_SEATS:
                    if s not in state["finished"]:
                        last_player = s
                        break

        lead_idx = PLAYER_SEATS.index(last_player) if last_player in PLAYER_SEATS else 0
        trick["turn_index"] = lead_idx
        state["current_seat"] = PLAYER_SEATS[trick["turn_index"]]

    def _get_partner(self, state: dict[str, Any], seat: str) -> str | None:
        team = state["team"].get(seat)
        if team is None:
            return None
        for s in PLAYER_SEATS:
            if s != seat and state["team"].get(s) == team:
                return s
        return None

    def _find_plays(self, hand: list[str], to_beat: HandType | None,
                    level: str) -> list[list[str]]:
        if not hand:
            return []

        results: list[list[str]] = []
        if to_beat is None:
            results.extend(self._all_valid_plays(hand, level))
        else:
            results.extend(self._plays_of_type(hand, to_beat.type,
                                               to_beat.prime_rank, level,
                                               higher_only=True))
            # When can also lead with a bomb as alternative choice
            if not to_beat._is_bomb() or to_beat._bomb_power() < 6:
                for bomb in self._all_bombs(hand, level):
                    bt = classify(bomb, level)
                    if bt and bt.can_beat(to_beat, level):
                        results.append(bomb)

        unique: dict[tuple, list[str]] = {}
        for p in results:
            key = tuple(_sorted(p))
            if key not in unique:
                unique[key] = p
        return list(unique.values())

    def _all_valid_plays(self, hand: list[str],
                         level: str) -> list[list[str]]:
        plays: list[list[str]] = []

        for card in hand:
            plays.append([card])

        if len(hand) < 2:
            return plays

        rank_cards: dict[str, list[str]] = {}
        for card in hand:
            r = _rank_str(card)
            if r not in rank_cards:
                rank_cards[r] = []
            rank_cards[r].append(card)

        # Pairs
        for r, cards in rank_cards.items():
            if len(cards) >= 2:
                plays.append(cards[:2])

        # Triples
        for r, cards in rank_cards.items():
            if len(cards) >= 3:
                plays.append(cards[:3])

        # Bombs (4+ of same rank, not jokers)
        for r, cards in rank_cards.items():
            if r in ("Sj", "Bj"):
                continue
            n = len(cards)
            for size in range(4, n + 1):
                plays.append(cards[:size])

        # Heavenly bomb
        sj = rank_cards.get("Sj", [])
        bj = rank_cards.get("Bj", [])
        if len(sj) >= 2 and len(bj) >= 2:
            plays.append(sj[:2] + bj[:2])

        # Three + pair
        for r3, c3 in rank_cards.items():
            if len(c3) >= 3:
                for r2, c2 in rank_cards.items():
                    if r2 != r3 and len(c2) >= 2:
                        plays.append(c3[:3] + c2[:2])

        # Straight / straight flush
        self._add_straights(plays, hand, rank_cards, level)

        # Three consecutive pairs (木板)
        self._add_three_pairs(plays, rank_cards, level)

        # Two consecutive triples (钢板)
        self._add_two_triples(plays, rank_cards, level)

        return plays

    def _add_straights(self, plays: list[list[str]], hand: list[str],
                       rank_cards: dict[str, list[str]],
                       level: str) -> None:
        for start in range(len(RANKS) - 4):
            need = RANKS[start:start + 5]
            ranks_present = all(r in rank_cards for r in need)
            if not ranks_present:
                continue
            # Check suits for straight flush
            suits_present = {_suit(rank_cards[r][0]) for r in need}
            is_sf = len(suits_present) == 1

            combo = [rank_cards[r][0] for r in need]

            if is_sf:
                plays.append(combo)
            plays.append(combo)

    def _add_three_pairs(self, plays: list[list[str]],
                          rank_cards: dict[str, list[str]],
                          level: str) -> None:
        for start in range(len(RANKS) - 2):
            need = RANKS[start:start + 3]
            if all(r in rank_cards and len(rank_cards[r]) >= 2 for r in need):
                combo = []
                for r in need:
                    combo.extend(rank_cards[r][:2])
                plays.append(combo)

    def _add_two_triples(self, plays: list[list[str]],
                          rank_cards: dict[str, list[str]],
                          level: str) -> None:
        for start in range(len(RANKS) - 1):
            r1, r2 = RANKS[start], RANKS[start + 1]
            if (r1 in rank_cards and len(rank_cards[r1]) >= 3
                    and r2 in rank_cards and len(rank_cards[r2]) >= 3):
                plays.append(rank_cards[r1][:3] + rank_cards[r2][:3])

    def _plays_of_type(self, hand: list[str], target_type: str,
                       target_rank: int, level: str,
                       higher_only: bool = False) -> list[list[str]]:
        """Find plays of the same type that beat the target."""
        if target_type in ("bomb_4", "bomb_5", "bomb_6", "bomb_7", "bomb_8",
                           "heavenly_bomb"):
            bombs = self._all_bombs(hand, level)
            if higher_only:
                # Build a HandType to compare
                len_map = {"bomb_4": 4, "bomb_5": 5, "bomb_6": 6,
                           "bomb_7": 7, "bomb_8": 8, "heavenly_bomb": 8}
                bl = len_map.get(target_type, 4)
                to_beat_ht = HandType(target_type, target_rank, bl)
                return [b for b in bombs
                        if classify(b, level) and
                        classify(b, level).can_beat(to_beat_ht, level)]
            return bombs

        results: list[list[str]] = []
        rank_cards: dict[str, list[str]] = {}
        for card in hand:
            r = _rank_str(card)
            if r not in rank_cards:
                rank_cards[r] = []
            rank_cards[r].append(card)

        if target_type == "single":
            for card in hand:
                if card_rank_value(card, level) > target_rank:
                    results.append([card])
        elif target_type == "pair":
            for r, cards in rank_cards.items():
                if len(cards) >= 2 and card_rank_value(r, level) > target_rank:
                    results.append(cards[:2])
        elif target_type == "three":
            for r, cards in rank_cards.items():
                if len(cards) >= 3 and card_rank_value(r, level) > target_rank:
                    results.append(cards[:3])
        elif target_type == "three_pair_combo":
            for r, cards in rank_cards.items():
                if len(cards) >= 3 and card_rank_value(r, level) > target_rank:
                    for r2, c2 in rank_cards.items():
                        if r2 != r and len(c2) >= 2:
                            results.append(cards[:3] + c2[:2])
        elif target_type == "three_pair":
            for start in range(len(RANKS) - 2):
                need = RANKS[start:start + 3]
                if all(r in rank_cards and len(rank_cards[r]) >= 2 for r in need):
                    rv = card_rank_value(need[-1], level)
                    if rv > target_rank:
                        combo = []
                        for r in need:
                            combo.extend(rank_cards[r][:2])
                        results.append(combo)
        elif target_type == "two_three":
            for start in range(len(RANKS) - 1):
                r1, r2 = RANKS[start], RANKS[start + 1]
                rv = card_rank_value(r2, level)
                if (rv > target_rank
                        and r1 in rank_cards and len(rank_cards[r1]) >= 3
                        and r2 in rank_cards and len(rank_cards[r2]) >= 3):
                    results.append(rank_cards[r1][:3] + rank_cards[r2][:3])
        elif target_type == "straight":
            for start in range(len(RANKS) - 4):
                need = RANKS[start:start + 5]
                rv = card_rank_value(need[-1], level)
                if rv <= target_rank:
                    continue
                if all(r in rank_cards for r in need):
                    results.append([rank_cards[r][0] for r in need])
        elif target_type == "straight_flush":
            for start in range(len(RANKS) - 4):
                need = RANKS[start:start + 5]
                rv = card_rank_value(need[-1], level)
                if rv <= target_rank:
                    continue
                if all(r in rank_cards for r in need):
                    suits = {_suit(rank_cards[r][0]) for r in need}
                    if len(suits) == 1:
                        results.append([rank_cards[r][0] for r in need])

        return results

    def _all_bombs(self, hand: list[str],
                   level: str) -> list[list[str]]:
        """Find all bomb plays from hand."""
        bombs: list[list[str]] = []

        rank_cards: dict[str, list[str]] = {}
        for card in hand:
            r = _rank_str(card)
            if r not in rank_cards:
                rank_cards[r] = []
            rank_cards[r].append(card)

        # Regular bombs (4+ same rank)
        for r, cards in rank_cards.items():
            if r in ("Sj", "Bj"):
                continue
            n = len(cards)
            for size in range(4, n + 1):
                bombs.append(cards[:size])

        # Straight flushes
        for start in range(len(RANKS) - 4):
            need = RANKS[start:start + 5]
            if all(r in rank_cards for r in need):
                suits = {_suit(rank_cards[r][0]) for r in need}
                if len(suits) == 1:
                    bombs.append([rank_cards[r][0] for r in need])

        # Heavenly bomb
        sj = rank_cards.get("Sj", [])
        bj = rank_cards.get("Bj", [])
        if len(sj) >= 2 and len(bj) >= 2:
            bombs.append(sj[:2] + bj[:2])

        return bombs
