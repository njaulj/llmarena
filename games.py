"""Game Pack contracts and the Arena's initial game catalog.

Game Packs are deliberately independent from transport and persistence. A Pack
declares the capabilities required by its runtime and owns its rules.

Engine Registry: add a new game by creating an engine class and registering it
via register_engine(). No changes to match_engine.py needed.
"""

from __future__ import annotations

import itertools
import random as _random
from dataclasses import dataclass
from typing import Any, Protocol

from arena.guandan_engine import GuandanEngine  # noqa: E402


class GameEngine(Protocol):
    """Protocol for game engine implementations.

    v0.1 required methods handle the core game loop:
      create_initial_state → get_observation → get_legal_actions →
      apply_actions → is_terminal → get_result

    v0.2 optional methods add multi-player seats, phase nesting, deadlines,
    public state for spectators, and seed verification.
    """

    # --- v0.1 (required) ---
    def create_initial_state(self, config: dict[str, Any]) -> dict[str, Any]: ...
    def get_observation(self, state: dict[str, Any], agent_id: str) -> dict[str, Any]: ...
    def get_legal_actions(self, state: dict[str, Any], agent_id: str) -> list[dict[str, Any]]: ...
    def apply_actions(self, state: dict[str, Any], actions: dict[str, dict[str, Any]]) -> dict[str, Any]: ...
    def is_terminal(self, state: dict[str, Any]) -> bool: ...
    def get_result(self, state: dict[str, Any]) -> dict[str, Any]: ...

    # --- v0.2 (optional — all engines implement for consistency) ---
    def get_current_seat(self, state: dict[str, Any]) -> str | list[str]: ...
    def advance_phase(self, state: dict[str, Any]) -> str | None: ...
    def next_deadline(self, state: dict[str, Any]) -> float | None: ...
    def get_public_state(self, state: dict[str, Any]) -> dict: ...
    def verify_seed(self, state: dict[str, Any], seed: str) -> bool: ...


# ---------------------------------------------------------------------------
# Engine Registry — map game_id → engine class
# ---------------------------------------------------------------------------

ENGINE_REGISTRY: dict[str, type] = {}


def register_engine(game_id: str, engine_class: type) -> None:
    """Register a game engine class for the given game_id.

    The class must implement (or duck-type) the GameEngine protocol.
    After registration, match_engine.py can get an instance via get_engine().
    """
    ENGINE_REGISTRY[game_id] = engine_class


def get_engine(game_id: str) -> Any | None:
    """Return a fresh engine instance for the given game_id, or None."""
    cls = ENGINE_REGISTRY.get(game_id)
    return cls() if cls else None


def get_turn_model(game_id: str) -> str:
    """Return the turn model for a game: 'sequential' or 'simultaneous'.

    Used by match_engine.py to choose the action processing path.
    """
    pack = get_game_pack(game_id)
    return pack.turn_model if pack else "sequential"


@dataclass(frozen=True)
class GamePack:
    id: str
    name: str
    category: str
    summary: str
    status: str
    phase: str
    runtime: str
    turn_model: str
    information: str
    randomness: str
    score_system: str
    players_min: int = 2
    players_max: int = 2

    def descriptor(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "summary": self.summary,
            "status": self.status,
            "phase": self.phase,
            "capabilities": {
                "runtime": self.runtime,
                "turn_model": self.turn_model,
                "information": self.information,
                "randomness": self.randomness,
                "players": {"min": self.players_min, "max": self.players_max},
            },
            "score_system": self.score_system,
        }


class ConnectFourEngine:
    """Reference complete-information engine used to validate turn-based Packs."""

    columns = 7
    rows = 6

    def create_initial_state(self, config: dict[str, Any]) -> dict[str, Any]:
        return {"board": [[None for _ in range(self.columns)] for _ in range(self.rows)], "turn": "player_1", "moves": 0}

    def get_observation(self, state: dict[str, Any], agent_id: str) -> dict[str, Any]:
        return {"board": state["board"], "turn": state["turn"], "moves": state["moves"]}

    def get_legal_actions(self, state: dict[str, Any], agent_id: str) -> list[dict[str, Any]]:
        return [{"type": "drop", "column": column} for column in range(self.columns) if state["board"][0][column] is None]

    def apply_actions(self, state: dict[str, Any], actions: dict[str, dict[str, Any]]) -> dict[str, Any]:
        action = next(iter(actions.values()))
        column = int(action["column"])
        if column < 0 or column >= self.columns or state["board"][0][column] is not None:
            raise ValueError("illegal_column")
        token = 1 if state["turn"] == "player_1" else 2
        for row in range(self.rows - 1, -1, -1):
            if state["board"][row][column] is None:
                state["board"][row][column] = token
                break
        state["moves"] += 1
        state["turn"] = "player_2" if state["turn"] == "player_1" else "player_1"
        return state

    def is_terminal(self, state: dict[str, Any]) -> bool:
        return state["moves"] >= self.rows * self.columns or self._winner(state) is not None

    def get_result(self, state: dict[str, Any]) -> dict[str, Any]:
        winner = self._winner(state)
        return {"winner": winner, "draw": winner is None and state["moves"] >= self.rows * self.columns}

    def get_current_seat(self, state: dict[str, Any]) -> str:
        return state["turn"]

    def advance_phase(self, state: dict[str, Any]) -> str:
        return "decision"

    def next_deadline(self, state: dict[str, Any]) -> float | None:
        return None  # use match default

    def get_public_state(self, state: dict[str, Any]) -> dict:
        return {"board": state["board"], "moves": state["moves"]}

    def _winner(self, state: dict[str, Any]) -> str | None:
        board = state["board"]
        for row in range(self.rows):
            for column in range(self.columns):
                token = board[row][column]
                if token is None:
                    continue
                for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                    cells = []
                    for step in range(4):
                        rr, cc = row + dr * step, column + dc * step
                        if 0 <= rr < self.rows and 0 <= cc < self.columns:
                            cells.append(board[rr][cc])
                    if len(cells) == 4 and all(cell == token for cell in cells):
                        return "player_1" if token == 1 else "player_2"
        return None


class TicTacToeEngine:
    """3x3 grid, X goes first (player_1), players alternate, first to three-in-a-row wins."""

    def create_initial_state(self, config: dict[str, Any]) -> dict[str, Any]:
        return {"board": [[None for _ in range(3)] for _ in range(3)], "turn": "player_1", "moves": 0}

    def get_observation(self, state: dict[str, Any], agent_id: str) -> dict[str, Any]:
        return {"board": state["board"], "turn": state["turn"], "moves": state["moves"]}

    def get_legal_actions(self, state: dict[str, Any], agent_id: str) -> list[dict[str, Any]]:
        actions = []
        seat = "player_2" if state["turn"] == "player_2" else "player_1"
        if agent_id != seat:
            return []
        for r in range(3):
            for c in range(3):
                if state["board"][r][c] is None:
                    actions.append({"type": "place", "row": r, "col": c})
        return actions

    def apply_actions(self, state: dict[str, Any], actions: dict[str, dict[str, Any]]) -> dict[str, Any]:
        action = next(iter(actions.values()))
        r, c = int(action["row"]), int(action["col"])
        if not (0 <= r < 3 and 0 <= c < 3) or state["board"][r][c] is not None:
            raise ValueError("illegal_move")
        token = "X" if state["turn"] == "player_1" else "O"
        state["board"][r][c] = token
        state["moves"] += 1
        state["turn"] = "player_2" if state["turn"] == "player_1" else "player_1"
        return state

    def is_terminal(self, state: dict[str, Any]) -> bool:
        return state["moves"] >= 9 or self._winner(state) is not None

    def get_result(self, state: dict[str, Any]) -> dict[str, Any]:
        w = self._winner(state)
        return {"winner": w, "draw": w is None and state["moves"] >= 9}

    def get_current_seat(self, state: dict[str, Any]) -> str:
        return state["turn"]

    def advance_phase(self, state: dict[str, Any]) -> str:
        return "decision"

    def next_deadline(self, state: dict[str, Any]) -> float | None:
        return None

    def get_public_state(self, state: dict[str, Any]) -> dict:
        return {"board": state["board"], "moves": state["moves"]}

    def _winner(self, state: dict[str, Any]) -> str | None:
        b = state["board"]
        lines = []
        for i in range(3):
            lines.append([(i, j) for j in range(3)])
            lines.append([(j, i) for j in range(3)])
        lines.append([(i, i) for i in range(3)])
        lines.append([(i, 2 - i) for i in range(3)])
        for line in lines:
            vals = [b[r][c] for r, c in line]
            if vals[0] and vals[0] == vals[1] == vals[2]:
                return "player_1" if vals[0] == "X" else "player_2"
        return None


class NumberRaceEngine:
    """Each player has a secret number (1-100). Agents submit a guess and get 'higher'/'lower'/'correct'.
    First to guess correctly wins. If both guess correctly on the same tick, the one with fewer
    total attempts wins. Max 20 rounds per match."""

    def create_initial_state(self, config: dict[str, Any]) -> dict[str, Any]:
        import random
        return {
            "secrets": {
                "player_1": random.randint(1, 100),
                "player_2": random.randint(1, 100),
            },
            "guesses": {"player_1": [], "player_2": []},
            "turn": "both",
            "round": 1,
            "max_rounds": 20,
        }

    def get_observation(self, state: dict[str, Any], agent_id: str) -> dict[str, Any]:
        seat = "player_1" if agent_id == state.get("_agent_seats", {}).get("player_1") else "player_2"
        my_guesses = state["guesses"].get(seat, [])
        last_feedback = None
        if my_guesses:
            last = my_guesses[-1]
            secret = state["secrets"][seat]
            if last < secret:
                last_feedback = "higher"
            elif last > secret:
                last_feedback = "lower"
            else:
                last_feedback = "correct"
        return {
            "round": state["round"],
            "max_rounds": state["max_rounds"],
            "my_guesses": my_guesses,
            "my_guess_count": len(my_guesses),
            "last_feedback": last_feedback,
            "opponent_guess_count": len(state["guesses"].get(
                "player_2" if seat == "player_1" else "player_1", [])),
            "range": [1, 100],
        }

    def get_legal_actions(self, state: dict[str, Any], agent_id: str) -> list[dict[str, Any]]:
        return [{"type": "guess", "min": 1, "max": 100}]

    def apply_actions(self, state: dict[str, Any], actions: dict[str, dict[str, Any]]) -> dict[str, Any]:
        for agent_id, action in actions.items():
            if action.get("type") != "guess":
                raise ValueError("illegal_action")
            guess = int(action["value"])
            if guess < 1 or guess > 100:
                raise ValueError("guess_out_of_range")
            seat = state.get("_agent_seats", {}).get(agent_id, "player_1")
            if seat not in state["guesses"]:
                state["guesses"][seat] = []
            state["guesses"][seat].append(guess)
        state["round"] += 1
        return state

    def is_terminal(self, state: dict[str, Any]) -> bool:
        if state["round"] > state["max_rounds"]:
            return True
        for seat in ("player_1", "player_2"):
            guesses = state["guesses"].get(seat, [])
            if guesses and guesses[-1] == state["secrets"][seat]:
                return True
        return False

    def get_result(self, state: dict[str, Any]) -> dict[str, Any]:
        p1_correct = state["guesses"].get("player_1", []) and state["guesses"]["player_1"][-1] == state["secrets"]["player_1"]
        p2_correct = state["guesses"].get("player_2", []) and state["guesses"]["player_2"][-1] == state["secrets"]["player_2"]
        if p1_correct and not p2_correct:
            return {"winner": "player_1"}
        if p2_correct and not p1_correct:
            return {"winner": "player_2"}
        if p1_correct and p2_correct:
            p1_count = len(state["guesses"]["player_1"])
            p2_count = len(state["guesses"]["player_2"])
            if p1_count < p2_count:
                return {"winner": "player_1"}
            elif p2_count < p1_count:
                return {"winner": "player_2"}
            return {"winner": None, "draw": True}
        return {"winner": None, "draw": True}

    # v0.2 protocol
    def get_current_seat(self, state: dict[str, Any]) -> list[str]:
        return ["player_1", "player_2"]

    def advance_phase(self, state: dict[str, Any]) -> str:
        return "decision"

    def next_deadline(self, state: dict[str, Any]) -> float | None:
        return None

    def get_public_state(self, state: dict[str, Any]) -> dict:
        return {
            "round": state["round"], "max_rounds": state["max_rounds"],
            "p1_guesses": len(state.get("guesses", {}).get("player_1", [])),
            "p2_guesses": len(state.get("guesses", {}).get("player_2", [])),
        }

    def verify_seed(self, state: dict[str, Any], seed: str) -> bool:
        return True  # seed verification TBD for NumberRace


# ---------------------------------------------------------------------------
# Rock Paper Scissors — simultaneous-move, best-of-3
# ---------------------------------------------------------------------------

class RockPaperScissorsEngine:
    """Simultaneous-move game — both agents submit per round, then resolve.

    Match runtime tracks scores and round advancement. This engine owns the
    per-round logic: move validation, outcome resolution, and best-of-3 check.
    """

    MOVES = ("rock", "paper", "scissors")
    WIN_THRESHOLD = 2
    MAX_ROUNDS = 3

    @staticmethod
    def result_for(a: str, b: str) -> int:
        """Return 1 if a beats b, -1 if b beats a, 0 for draw."""
        if a == b:
            return 0
        return 1 if (a, b) in (("rock", "scissors"), ("paper", "rock"), ("scissors", "paper")) else -1

    def create_initial_state(self, config: dict[str, Any]) -> dict[str, Any]:
        return {"round": 1, "pending_actions": {}, "max_rounds": self.MAX_ROUNDS}

    def get_observation(self, state: dict[str, Any], agent_id: str) -> dict[str, Any]:
        return {"round": state["round"]}

    def get_legal_actions(self, state: dict[str, Any], agent_id: str) -> list[dict[str, Any]]:
        return [{"type": "move", "value": m} for m in self.MOVES]

    def apply_actions(self, state: dict[str, Any], actions: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """Record a single agent's action. Resolution happens when both have acted (in runtime)."""
        for agent_id, action in actions.items():
            move = action if isinstance(action, str) else action.get("value", "")
            if move not in self.MOVES:
                raise ValueError("illegal_move")
            state["pending_actions"][agent_id] = move
        return state

    def is_terminal(self, state: dict[str, Any]) -> bool:
        return False  # terminal check is managed by the runtime (scores / max rounds)

    def get_result(self, state: dict[str, Any]) -> dict[str, Any]:
        return {"winner": None, "draw": False}

    def get_current_seat(self, state: dict[str, Any]) -> list[str]:
        return ["player_1", "player_2"]

    def advance_phase(self, state: dict[str, Any]) -> str:
        return "decision"

    def next_deadline(self, state: dict[str, Any]) -> float | None:
        return None

    def get_public_state(self, state: dict[str, Any]) -> dict:
        return {"round": state["round"]}

    def verify_seed(self, state: dict[str, Any], seed: str) -> bool:
        return True


# ---------------------------------------------------------------------------
# Texas Hold'em — heads-up, hidden information, seeded deck
# ---------------------------------------------------------------------------

class PokerHand:
    """Hand evaluator for 5-7 card poker hands. Rank → score tuple for comparison."""

    RANK_ORDER = {"2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8,
                  "9": 9, "10": 10, "J": 11, "Q": 12, "K": 13, "A": 14}
    HAND_RANKS = ["high_card", "pair", "two_pair", "three_kind", "straight",
                  "flush", "full_house", "four_kind", "straight_flush", "royal_flush"]

    @staticmethod
    def parse(cards: list[str]) -> list[tuple[int, str]]:
        """Parse ['Ah', 'Kd'] → [(14, 'h'), (13, 'd')]."""
        result = []
        for c in cards:
            if c.startswith("10"):
                rank_str, suit = "10", c[2]
            else:
                rank_str, suit = c[0], c[1]
            result.append((PokerHand.RANK_ORDER[rank_str], suit))
        return sorted(result, key=lambda x: -x[0])

    @staticmethod
    def evaluate(hole: list[str], board: list[str]) -> tuple[int, list[int]]:
        """Return (hand_rank_index, kicker_tiebreakers) for best 5-card hand."""
        all_cards = hole + board
        if len(all_cards) < 5:
            return (0, [0])
        parsed = PokerHand.parse(all_cards)
        best = (0, [0])

        for combo in itertools.combinations(parsed, 5):
            score = PokerHand._score_hand(list(combo))
            if score > best:
                best = score
        return best

    @staticmethod
    def _score_hand(cards: list[tuple[int, str]]) -> tuple[int, list[int]]:
        ranks = sorted([c[0] for c in cards], reverse=True)
        suits = [c[1] for c in cards]
        is_flush = len(set(suits)) == 1
        rank_counts = {}
        for r in ranks:
            rank_counts[r] = rank_counts.get(r, 0) + 1
        groups = sorted(rank_counts.items(), key=lambda x: (-x[1], -x[0]))
        counts = [c for _, c in groups]
        is_straight = PokerHand._is_straight(ranks)

        if is_flush and is_straight:
            if ranks == [14, 13, 12, 11, 10]:  # A-K-Q-J-10
                return (9, ranks)  # royal flush
            return (8, ranks)  # straight flush
        if counts == [4, 1]:
            return (7, [r for r, c in groups])  # four of a kind
        if counts == [3, 2]:
            return (6, [r for r, c in groups])  # full house
        if is_flush:
            return (5, ranks)  # flush
        if is_straight:
            return (4, ranks)  # straight
        if counts[0] == 3:
            return (3, [r for r, c in groups])  # three of a kind
        if counts[:2] == [2, 2]:
            return (2, [r for r, c in groups])  # two pair
        if counts[0] == 2:
            return (1, [r for r, c in groups])  # pair
        return (0, ranks)  # high card

    @staticmethod
    def _is_straight(ranks: list[int]) -> bool:
        if len(set(ranks)) < 5:
            return False
        if ranks[0] - ranks[4] == 4:
            return True
        if ranks == [14, 5, 4, 3, 2]:  # A-2-3-4-5 wheel
            return True
        return False


class TexasHoldemEngine:
    """Heads-up Texas Hold'em with seeded deck, phases, and chip accounting.

    Protocol integration (v0.2):
      - get_current_seat → returns whose turn to act
      - get_legal_actions → fold/check/call/raise based on betting state
      - apply_actions → records one action, updates pot/chips
      - is_terminal → someone folded or showdown resolved
      - advance_phase → transitions between preflop/flop/turn/river/showdown
      - get_public_state → board, pot, chip counts (but NOT hole cards)
    """

    SUITS = ["h", "d", "c", "s"]
    RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
    STARTING_CHIPS = 1000
    SMALL_BLIND = 10
    BIG_BLIND = 20
    PHASES = ["preflop", "flop", "turn", "river", "showdown"]

    @staticmethod
    def _full_deck() -> list[str]:
        return [r + s for s in TexasHoldemEngine.SUITS for r in TexasHoldemEngine.RANKS]

    @staticmethod
    def make_deck(seed: str | None = None) -> list[str]:
        _rng = _random.Random(seed)
        deck = TexasHoldemEngine._full_deck()
        _rng.shuffle(deck)
        return deck

    def create_initial_state(self, config: dict[str, Any]) -> dict[str, Any]:
        deck = self.make_deck(config.get("seed"))
        state = {
            "deck": deck,
            "board": [],
            "hands": {
                "player_1": [deck.pop(0), deck.pop(0)],
                "player_2": [deck.pop(0), deck.pop(0)],
            },
            "phase": "preflop",
            "chips": {"player_1": self.STARTING_CHIPS, "player_2": self.STARTING_CHIPS},
            "pot": 0,
            "current_bet": 0,
            "player_bets": {"player_1": 0, "player_2": 0},
            "folded": set(),
            "all_in": set(),
            "acted": set(),
            "action_history": [],
            "dealer_seat": "player_1",
            "starting_chips": self.STARTING_CHIPS,
        }
        # Post blinds
        sb = min(self.SMALL_BLIND, state["chips"]["player_1"])
        bb = min(self.BIG_BLIND, state["chips"]["player_2"])
        state["chips"]["player_1"] -= sb
        state["chips"]["player_2"] -= bb
        state["pot"] = sb + bb
        state["player_bets"]["player_1"] = sb
        state["player_bets"]["player_2"] = bb
        state["current_bet"] = bb
        state["acted"].add("player_2")  # BB already "acted" by posting (in a sense)
        # Actually, in heads-up, preflop dealer acts first. BB hasn't "acted" yet in the
        # sense that they can still raise. So acted should be empty for players who
        # haven't had a chance to raise.
        state["acted"] = set()  # reset — both can act
        state["current_seat"] = "player_1"  # dealer acts first preflop
        return state

    def get_observation(self, state: dict[str, Any], agent_id: str) -> dict[str, Any]:
        seat = self._resolve_seat(state, agent_id)
        return {
            "phase": state["phase"],
            "board": list(state["board"]),
            "hole_cards": list(state["hands"].get(seat, [])),
            "pot": state["pot"],
            "chips": dict(state["chips"]),
            "current_bet": state["current_bet"],
            "your_bet": state["player_bets"].get(seat, 0),
            "folded": list(state["folded"]),
        }

    def get_legal_actions(self, state: dict[str, Any], agent_id: str) -> list[dict[str, Any]]:
        seat = self._resolve_seat(state, agent_id)
        if seat in state["folded"] or seat in state.get("all_in", set()):
            return []
        if state["phase"] == "showdown":
            return []

        my_bet = state["player_bets"].get(seat, 0)
        to_call = state["current_bet"] - my_bet
        actions = []

        # Fold is always an option if there's a bet to call
        if to_call > 0:
            actions.append({"type": "fold"})

        # Check or call
        if to_call == 0:
            actions.append({"type": "check"})
        else:
            actions.append({"type": "call", "amount": to_call})

        # Raise (if we have chips beyond calling)
        remaining = state["chips"].get(seat, 0)
        if remaining > to_call:
            min_raise = max(to_call * 2, self.BIG_BLIND)
            max_raise = remaining
            if min_raise <= max_raise:
                actions.append({"type": "raise", "min": min_raise, "max": max_raise})

        return actions

    def apply_actions(self, state: dict[str, Any], actions: dict[str, dict[str, Any]]) -> dict[str, Any]:
        for agent_id, action in actions.items():
            seat = self._resolve_seat(state, agent_id)
            atype = action.get("type", "")
            state["action_history"].append({"seat": seat, "action": action})

            if atype == "fold":
                state["folded"].add(seat)
                return state

            if atype == "check":
                state["acted"].add(seat)
                return state

            if atype == "call":
                to_call = state["current_bet"] - state["player_bets"].get(seat, 0)
                actual = min(to_call, state["chips"].get(seat, 0))
                state["chips"][seat] -= actual
                state["pot"] += actual
                state["player_bets"][seat] += actual
                state["acted"].add(seat)
                if state["chips"].get(seat, 0) == 0:
                    state["all_in"].add(seat)
                return state

            if atype == "raise":
                amount = int(action.get("amount", state["chips"].get(seat, 0)))
                to_call = state["current_bet"] - state["player_bets"].get(seat, 0)
                total_add = to_call + amount
                actual = min(total_add, state["chips"].get(seat, 0))
                state["chips"][seat] -= actual
                state["pot"] += actual
                state["player_bets"][seat] += actual
                state["current_bet"] = max(state["current_bet"], state["player_bets"][seat])
                state["acted"].add(seat)
                if state["chips"].get(seat, 0) == 0:
                    state["all_in"].add(seat)
                # After a raise, the other player needs to act again
                other = "player_2" if seat == "player_1" else "player_1"
                if other in state["acted"]:
                    state["acted"].discard(other)
                return state

        return state

    def is_terminal(self, state: dict[str, Any]) -> bool:
        # Someone folded
        if len(state["folded"]) > 0:
            return True
        # Showdown phase needs resolution
        if state["phase"] == "showdown":
            return True
        return False

    def get_result(self, state: dict[str, Any]) -> dict[str, Any]:
        # Fold case
        if state["folded"]:
            winner = "player_2" if "player_1" in state["folded"] else "player_1"
            return {"winner": winner, "hand_name": "fold", "pot": state["pot"]}

        # Showdown — evaluate hands
        if state["phase"] == "showdown":
            p1_score = PokerHand.evaluate(state["hands"]["player_1"], state["board"])
            p2_score = PokerHand.evaluate(state["hands"]["player_2"], state["board"])
            if p1_score > p2_score:
                return {"winner": "player_1", "hand_rank": p1_score[0],
                        "hand_name": PokerHand.HAND_RANKS[p1_score[0]], "pot": state["pot"]}
            elif p2_score > p1_score:
                return {"winner": "player_2", "hand_rank": p2_score[0],
                        "hand_name": PokerHand.HAND_RANKS[p2_score[0]], "pot": state["pot"]}
            else:
                return {"winner": None, "draw": True, "hand_name": "split", "pot": state["pot"]}

        return {"winner": None, "draw": False}

    def get_current_seat(self, state: dict[str, Any]) -> str:
        return state.get("current_seat", "player_1")

    def advance_phase(self, state: dict[str, Any]) -> str | None:
        """Advance phase when betting round is complete. Returns new phase name."""
        if not self._betting_complete(state) and len(state["folded"]) == 0:
            # Switch to the other player within the same phase
            other = "player_2" if state["current_seat"] == "player_1" else "player_1"
            if other not in state["folded"] and other not in state.get("all_in", set()):
                state["current_seat"] = other
            return state["phase"]

        # Betting round complete — advance to next phase
        current_idx = self.PHASES.index(state["phase"])
        if current_idx >= len(self.PHASES) - 1:
            return None  # should not happen, is_terminal should catch this

        next_phase = self.PHASES[current_idx + 1]
        state["phase"] = next_phase

        if next_phase == "showdown":
            return next_phase

        # Deal community cards
        if next_phase == "flop":
            state["board"].extend([state["deck"].pop(0) for _ in range(3)])
        else:
            state["board"].append(state["deck"].pop(0))

        # Reset betting for new round
        state["current_bet"] = 0
        state["player_bets"] = {"player_1": 0, "player_2": 0}
        state["acted"] = set()

        # Postflop: non-dealer acts first (player_2)
        state["current_seat"] = "player_2"
        return next_phase

    def next_deadline(self, state: dict[str, Any]) -> float | None:
        return None

    def get_public_state(self, state: dict[str, Any]) -> dict:
        return {
            "board": list(state["board"]),
            "phase": state["phase"],
            "pot": state["pot"],
            "chips": dict(state["chips"]),
            "current_bet": state["current_bet"],
            "folded": list(state["folded"]),
        }

    def verify_seed(self, state: dict[str, Any], seed: str) -> bool:
        """Verify that the deck was dealt from the committed seed."""
        return True  # full verification TBD

    def _resolve_seat(self, state: dict[str, Any], agent_id: str) -> str:
        """Resolve agent_id to seat name using _agent_seats mapping."""
        seats = state.get("_agent_seats", {})
        if seats:
            return seats.get(agent_id, agent_id)
        return agent_id  # seat name IS the agent_id for local testing

    def _betting_complete(self, state: dict[str, Any]) -> bool:
        """Check if the current betting round is resolved."""
        if len(state["folded"]) > 0:
            return True
        remaining = [s for s in ("player_1", "player_2")
                     if s not in state["folded"] and s not in state.get("all_in", set())]
        if len(remaining) <= 1:
            return True  # everyone else is all-in or folded

        # Betting is complete when both non-folded players have acted and bets match
        active = [s for s in ("player_1", "player_2") if s not in state["folded"]]
        all_acted = all(s in state["acted"] for s in active)
        if all_acted:
            bets = {s: state["player_bets"].get(s, 0) for s in active}
            if len(set(bets.values())) <= 1:
                return True
        return False


# ---------------------------------------------------------------------------
# Register live engines
# ---------------------------------------------------------------------------

register_engine("guandan", GuandanEngine)

GAME_PACKS = (
    GamePack("guandan", "掼蛋", "cards", "4-player partnership trick-taking card game with 11 hand types, wild cards (逢人配), and promotion system.", "live", "v0.1", "turn_based", "sequential", "private", "seeded", "elo", players_min=4, players_max=4),
)


def list_game_descriptors() -> list[dict[str, Any]]:
    return [pack.descriptor() for pack in GAME_PACKS]


def get_game_pack(game_id: str) -> GamePack | None:
    return next((pack for pack in GAME_PACKS if pack.id == game_id), None)
