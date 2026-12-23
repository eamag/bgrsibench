"""gameapi: engine-neutral helpers for benchmark bots.

Every bot receives `obs['state']`, a seat view: a private, steppable copy of the game in which everything the
seat cannot see has been resampled. These helpers work the same on every engine's seat view (OpenSpiel's
`gameapi.openspiel.OSState`, TAG's `tag_games.TAGState`, later adapters):

    import gameapi
    sim = gameapi.copy(obs["state"])
    for a in gameapi.legal_actions(sim): ...
    gameapi.step(sim, a)            # chance events are resolved inside step
    gameapi.is_terminal(sim), gameapi.current_player(sim), gameapi.result(sim, me), gameapi.returns(sim)
    gameapi.redraw(obs["state"], me)  # a new sample of the hidden information, same knowledge

See gameapi/BOT_API.md.
"""

from __future__ import annotations

from typing import Any


def copy(state: Any):
    """An independent copy: stepping it never changes `state`."""
    return state.copy()


def redraw(state: Any, player_id: int):
    """A new seat view for `player_id` with all hidden information resampled (a plain copy when nothing is
    hidden). Use it to average a search over several possible worlds."""
    return state.redraw(int(player_id))


def legal_actions(state: Any) -> list[int]:
    """Legal action ids for the player to move (empty when terminal)."""
    return list(state.legal_actions())


def action_name(state: Any, action: int) -> str:
    """Human-readable name of a legal action in this state."""
    if hasattr(state, "action_name"):
        return state.action_name(int(action))
    return state.action_descriptions()[int(action)]


def action_names(state: Any) -> dict[int, str]:
    """{action id: name} for every legal action."""
    if hasattr(state, "action_names"):
        return dict(state.action_names())
    return dict(enumerate(state.action_descriptions()))


def step(state: Any, action: int) -> None:
    """Apply `action` in place (then any chance events that follow)."""
    state.step(int(action))


def is_terminal(state: Any) -> bool:
    return bool(state.is_terminal())


def current_player(state: Any) -> int:
    """Seat to move (0 or 1). Undefined once terminal."""
    return int(state.current_player())


def result(state: Any, player_id: int) -> float:
    """+1 win, -1 loss, 0 draw or not finished. The league scores win 1, draw 0.5, loss 0."""
    return float(state.result(int(player_id)))


def returns(state: Any) -> list[float]:
    """Per-seat engine returns (OpenSpiel `returns()`; TAG +1/-1/0)."""
    if hasattr(state, "returns"):
        return list(state.returns())
    return [state.result(0), state.result(1)]


def score(state: Any, player_id: int) -> float:
    """The engine's running score for `player_id` (TAG game score; OpenSpiel running return)."""
    return float(state.score(int(player_id)))


def score_margin(state: Any, player_id: int) -> float:
    """score(player_id) minus the opponent's score."""
    return float(state.score_margin(int(player_id)))


__all__ = [
    "copy",
    "redraw",
    "legal_actions",
    "action_name",
    "action_names",
    "step",
    "is_terminal",
    "current_player",
    "result",
    "returns",
    "score",
    "score_margin",
]
