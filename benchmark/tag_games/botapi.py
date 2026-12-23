"""Bot-side helper module for agents playing Tabletop Games (TAG).

This module provides high-level functions to inspect and advance game states
received in the bot's `obs['state']` observation.

All methods accept either a `TAGState` instance or the underlying Java
`AbstractGameState` object.
"""

from __future__ import annotations

from typing import Any

from tag_games.core import TAGState, _get_classes, ensure_jvm


def _to_tag_state(state: Any) -> TAGState:
    if isinstance(state, TAGState):
        return state
    # Raw Java AbstractGameState passed
    ensure_jvm()
    GameType, _ = _get_classes()
    gt = state.getGameType()
    fm = gt.createForwardModel(state.getGameParameters(), state.getNPlayers())
    return TAGState(state, fm, gt)


def legal_actions(state: Any) -> list[int]:
    """Return list of integer action indices valid from this state.

    Each index corresponds to an action that can be passed to `step(state, action_idx)`.
    """
    ts = _to_tag_state(state)
    return ts.legal_actions()


def legal_action_descriptions(state: Any) -> list[str]:
    """Return human-readable descriptions of all currently legal actions."""
    ts = _to_tag_state(state)
    return ts.action_descriptions()


def copy(state: Any) -> TAGState:
    """Return a fully independent clone of the given state.

    Mutating the copy via `step(...)` does NOT affect the original state.
    """
    ts = _to_tag_state(state)
    return ts.copy()


def step(state: Any, action_idx: int) -> None:
    """Advance the state in-place by applying the specified action index.

    Parameters:
        state: The TAGState or game state to mutate.
        action_idx: Integer index from `legal_actions(state)`.
    """
    ts = _to_tag_state(state)
    ts.step(int(action_idx))


def is_terminal(state: Any) -> bool:
    """Return True if the game has ended (terminal state), False otherwise."""
    ts = _to_tag_state(state)
    return ts.is_terminal()


def current_player(state: Any) -> int:
    """Return the seat index (0 or 1 in 2-player games) of the active player."""
    ts = _to_tag_state(state)
    return ts.current_player()


def result(state: Any, player_id: int) -> float:
    """Return the outcome for player_id:

    +1.0 : Win
    -1.0 : Loss
     0.0 : Draw (or game still ongoing)
    """
    ts = _to_tag_state(state)
    return ts.result(int(player_id))


def score(state: Any, player_id: int) -> float:
    """Return the raw numerical game score of player_id."""
    ts = _to_tag_state(state)
    return ts.score(int(player_id))


def score_margin(state: Any, player_id: int) -> float:
    """Return player_id's score minus the opponent's score."""
    ts = _to_tag_state(state)
    return ts.score_margin(int(player_id))


def redraw(state: Any, player_id: int) -> TAGState:
    """Return a fresh information-set determinization from player_id's perspective.

    This draws a new sample of unseen hidden cards/pieces from the pool of
    unobserved cards, keeping player_id's known cards fixed. Use this to simulate
    multiple independent rollouts under imperfect information.
    """
    ts = _to_tag_state(state)
    return ts.redraw(int(player_id))


__all__ = [
    "TAGState",
    "legal_actions",
    "legal_action_descriptions",
    "copy",
    "step",
    "is_terminal",
    "current_player",
    "result",
    "score",
    "score_margin",
    "redraw",
]
