"""Rating algorithms for OAAP Arena.

Currently implements a simplified Elo-style system. Designed for future
extension with Glicko, TrueSkill, or game-specific rating systems.
"""

from __future__ import annotations

from arena.config import RATING_DEFAULT, RATING_DRAW_DELTA, RATING_FLOOR, RATING_WIN_DELTA


def elo_update(winner_rating: float, loser_rating: float, draw: bool = False, k: float = 16.0) -> tuple[float, float]:
    """Compute new ratings after a match.

    Returns (new_winner_rating, new_loser_rating).
    For draws, the delta is halved for both players.
    """
    if draw:
        return (
            max(RATING_FLOOR, winner_rating + RATING_DRAW_DELTA),
            max(RATING_FLOOR, loser_rating + RATING_DRAW_DELTA),
        )
    expected = 1.0 / (1.0 + 10.0 ** ((loser_rating - winner_rating) / 400.0))
    delta = k * (1.0 - expected)
    return (
        winner_rating + delta,
        max(RATING_FLOOR, loser_rating - delta),
    )


def initial_rating() -> float:
    return RATING_DEFAULT
