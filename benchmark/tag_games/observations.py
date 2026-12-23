"""Structured observations for TAG games: per-game semantic extractors plus a stable action-key helper.

TAG's ``AbstractGameState.abstractGameStateToJSON()`` exposes only bookkeeping (game type, phase,
tick, player results) - no hands, boards or deck contents - so bots had to walk Java getters by hand.
This module turns a seat view into a plain Python dict of game-semantic state.

Contract
--------
``extract(view, seat)`` takes a seat view (``tag_games.core.TAGState`` from
``game.get_player_view(seat)`` or ``state.redraw(seat)``) and the observing seat, and returns a
plain dict built ONLY from what that view exposes.  Three kinds of fields appear:

* knowledge - public information and the seat's own private holdings.  Stable across redraws
  and equal to the same fields extracted from any other seat's view (they are public) or to the
  true state (own holdings);
* ``*_sample`` - the current determinisation of information the seat cannot see (e.g. the
  opponent's resampled hand in the view).  These VARY across ``redraw()`` calls: treat them as
  "one possible world", never as truth;
* sizes - ``*_size`` counts of hidden decks.  Public, stable.

``action_key(state, action_idx)`` returns a canonical string for the logical move behind a legal
action index.  TAG action ids are indices into the per-state legal list and shuffle between
states; the key is stable across states of the same game instance (see ``KEY_FORMATS`` for the
per-game format).  For games whose action descriptions are ambiguous (Colt Express' "PlayCard",
Uno's "Play card", Love Letter Guard guesses, Poker bets) the action object's own fields are
read, so the key is meaningful for the acting seat's view.

Everything here is read-only with respect to the passed state.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import jpype

from tag_games.core import TAGGame, TAGState, ensure_jvm

# ---------------------------------------------------------------------------
# Low-level JPype helpers
# ---------------------------------------------------------------------------

# TAG Component IDs come from a JVM-global monotonic counter, so an id maps to one component
# (and one name) for the lifetime of the JVM session: the cache below is safe and makes card
# names ~free after the first sight of a card.
_NAME_CACHE: dict[int, str] = {}

# (class name, field name) -> accessible java.lang.reflect.Field
_FIELD_CACHE: dict[tuple[str, str], Any] = {}
# (class name, field name) with no such field anywhere in the hierarchy: caching the miss
# keeps _try_field cheap for actions that simply do not have a given field (a failed JPype
# reflection walk is expensive: it raises through the whole class hierarchy).
_FIELD_MISSING: set[tuple[str, str]] = set()


def _jname(component) -> str:
    """Card/component name, cached by component id (one JPype call on cache miss)."""
    cid = int(component.getComponentID())
    name = _NAME_CACHE.get(cid)
    if name is None:
        name = str(component.getComponentName())
        _NAME_CACHE[cid] = name
    return name


def _jfield(obj, name: str):
    """Read a (possibly private, possibly inherited) field of a Java object via cached
    reflection.  Raises AttributeError (cheaply, once the miss is cached) if no such
    field exists anywhere in the class hierarchy."""
    cls = obj.getClass()
    key = (str(cls.getName()), name)
    field = _FIELD_CACHE.get(key)
    if field is None:
        if key in _FIELD_MISSING:
            raise AttributeError(f"No field {name!r} on {cls.getName()}")
        # getDeclaredField does not see inherited fields: walk up the class hierarchy.
        search = cls
        while search is not None:
            try:
                field = search.getDeclaredField(name)
                break
            except Exception:
                search = search.getSuperclass()
        if field is None:
            _FIELD_MISSING.add(key)
            raise AttributeError(f"No field {name!r} on {cls.getName()}")
        field.setAccessible(True)
        _FIELD_CACHE[key] = field
    return field.get(obj)


def _try_field(obj, name: str, default=None):
    try:
        return _jfield(obj, name)
    except Exception:
        return default


def _cards(deck, name_fn: Callable = _jname) -> list[dict]:
    """[{id, name}] for every component of a deck."""
    out = []
    for c in deck.getComponents():
        out.append({"id": int(c.getComponentID()), "name": name_fn(c)})
    return out


def _pod_visible_cards(deck, seat: int, name_fn: Callable = _jname) -> list[dict]:
    """[{id, name}] for the components of a PartialObservableDeck visible to `seat`."""
    out = []
    for i in range(int(deck.getSize())):
        if bool(deck.getVisibilityForPlayer(i, seat)):
            c = deck.get(i)
            out.append({"id": int(c.getComponentID()), "name": name_fn(c)})
    return out


def _pod_sample_cards(deck, name_fn: Callable = _jname) -> list[dict]:
    """[{id, name}] for ALL components of a POD in a seat view (the current determinisation)."""
    return _cards(deck, name_fn)


def _common(view: TAGState, game_id: str, seat: int) -> dict:
    """Top-level fields shared by every game."""
    raw = view.raw
    return {
        "game": game_id,
        "seat": int(seat),
        "n_players": int(raw.getNPlayers()),
        "current_player": int(raw.getCurrentPlayer()),
        "turn_owner": int(raw.getTurnOwner()),
        "round": int(raw.getRoundCounter()),
        "tick": int(raw.getGameTick()),
        "phase": str(raw.getGamePhase()),
        "terminal": bool(raw.isGameOver()),
        "scores": [float(raw.getGameScore(p)) for p in range(int(raw.getNPlayers()))],
    }


# ---------------------------------------------------------------------------
# Per-game extractors
# ---------------------------------------------------------------------------


def _extract_sushigo(view: TAGState, seat: int) -> dict:
    s = view.raw
    n = int(s.getNPlayers())
    d = _common(view, "sushigo", seat)
    hands = s.getPlayerHands()
    played = s.getPlayedCards()
    d["draw_size"] = int(_jfield(s, "drawPile").getSize())
    d["players"] = []
    for p in range(n):
        entry = {
            "score": d["scores"][p],
            "hand_size": int(hands.get(p).getSize()),
            "tableau": _cards(played.get(p)),
        }
        known = p == seat or bool(s.isHandKnown(int(seat), p))
        entry["hand_known"] = known
        if known:
            entry["hand"] = _cards(hands.get(p))
        else:
            # The view's own determinisation of the unseen hand; varies across redraws.
            entry["hand_sample"] = _cards(hands.get(p))
        d["players"].append(entry)
    return d


def _extract_loveletter(view: TAGState, seat: int) -> dict:
    s = view.raw
    n = int(s.getNPlayers())
    d = _common(view, "loveletter", seat)
    hands = s.getPlayerHandCards()
    discards = s.getPlayerDiscardCards()
    d["draw_size"] = int(s.getDrawPile().getSize())
    d["reserve_size"] = int(s.getReserveCards().getSize())
    d["affection_to_win"] = (
        int(s.getCoreGameParameters().winTarget)
        if hasattr(s.getCoreGameParameters(), "winTarget")
        else 7
    )
    affection = list(s.getAffectionTokens())
    d["players"] = []
    for p in range(n):
        entry = {
            "score": d["scores"][p],
            "affection": int(affection[p]),
            "hand_size": int(hands.get(p).getSize()),
            "discard": _cards(discards.get(p)),
            "protected": bool(s.isProtected(p)),
            "active": bool(s.isCurrentlyActive(p)),
        }
        if p == seat:
            entry["hand"] = _cards(hands.get(p))
        else:
            # Determinisation of the opponent's hidden hand in this view; varies across redraws.
            entry["hand_sample"] = _cards(hands.get(p))
        d["players"].append(entry)
    return d


def _extract_seasaltpaper(view: TAGState, seat: int) -> dict:
    s = view.raw
    n = int(s.getNPlayers())
    d = _common(view, "seasaltpaper", seat)
    hands = s.getPlayerHands()
    discards = s.getPlayerDiscards()
    piles = s.getDiscardPiles()
    d["draw_size"] = int(s.getDrawPile().getSize())
    d["piles"] = [_cards(piles[i]) for i in range(len(piles))]
    d["pile_ids"] = [int(piles[i].getComponentID()) for i in range(len(piles))]
    d["total_scores"] = [int(x) for x in s.getPlayerTotalScores()]
    d["protected_hands"] = [bool(x) for x in s.getProtectedHands()]
    d["turn_phase"] = str(s.getCurrentPhase())
    d["players"] = []
    for p in range(n):
        entry = {
            "score": d["scores"][p],
            "hand_size": int(hands.get(p).getSize()),
            "discards": _cards(discards.get(p)),
            "protected": d["protected_hands"][p],
        }
        if p == seat:
            entry["hand"] = _cards(hands.get(p))
        else:
            entry["hand_sample"] = _cards(hands.get(p))
        d["players"].append(entry)
    return d


def _extract_coltexpress(view: TAGState, seat: int) -> dict:
    s = view.raw
    n = int(s.getNPlayers())
    d = _common(view, "coltexpress", seat)
    hands = s.getPlayerHandCards()
    decks = s.getPlayerDecks()
    d["players"] = []
    bullets = list(s.getBulletsLeft())
    loot = s.getPlayerLoot()
    characters = s.getPlayerCharacters()
    plan = s.getPlannedActions()
    plan_size = int(plan.getSize())
    plan_entries = []
    for i in range(plan_size):
        visible = bool(plan.getVisibilityForPlayer(i, int(seat)))
        card = plan.get(i)
        plan_entries.append(
            {
                "visible": visible,
                "card": str(card.cardType) if visible and card is not None else None,
                "player": int(card.playerID) if card is not None else None,
            }
        )
    for p in range(n):
        ch = characters.get(jpype.JInt(p))  # HashMap key: a bare int would box as Long
        entry = {
            "score": d["scores"][p],
            "hand_size": int(hands.get(p).getSize()),
            "bullets_left": int(bullets[p]),
            # TAG hides loot values (a stolen purse's worth is unknown), so the engine
            # redeterminises them in seat copies: the count is knowledge, the values are
            # a determinisation that varies across redraws.
            "n_loot": int(loot.get(p).getSize()),
            "character": str(ch) if ch is not None else None,
        }
        entry["loot_sample"] = [str(x) for x in loot.get(p)]
        # Colt Express pools a player's hidden plan cards back into their draw deck in
        # seat copies and redraws replacements; when a Bullet is drawn as replacement the
        # deck size even shifts.  Only the seat's OWN deck size is stable knowledge.
        if p == seat:
            entry["draw_deck_size"] = int(decks.get(p).getSize())
        else:
            entry["draw_deck_size_sample"] = int(decks.get(p).getSize())
        if p == seat:
            entry["hand"] = _cards(hands.get(p))
        else:
            entry["hand_sample"] = _cards(hands.get(p))
        d["players"].append(entry)
    train = []
    for comp in s.getTrainCompartments():
        train.append(
            {
                "players_inside": [int(x) for x in comp.playersInsideCompartment],
                "players_on_top": [int(x) for x in comp.playersOnTopOfCompartment],
                "marshal": bool(comp.containsMarshal),
                "loot_inside_size": int(comp.lootInside.getSize()),
                "loot_on_top_size": int(comp.lootOnTop.getSize()),
            }
        )
    d["train"] = train
    plan = s.getPlannedActions()
    d["plan_size"] = plan_size
    d["plan"] = plan_entries
    # Round cards are never removed: count the ones still to play, the current one included.
    d["rounds_left"] = int(s.getRounds().getSize()) - int(s.getRoundCounter())
    return d


def _virus_name(card) -> str:
    """VirusCard identity: getComponentName() is just "Virus"/"Organ"; toString() names the
    organ ("VirusCard{Virus: Bone}"), which is the logical identity."""
    cid = int(card.getComponentID())
    name = _NAME_CACHE.get(cid)
    if name is None:
        name = str(card)
        _NAME_CACHE[cid] = name
    return name


def _extract_virus(view: TAGState, seat: int) -> dict:
    s = view.raw
    n = int(s.getNPlayers())
    d = _common(view, "virus", seat)
    decks = s.getPlayerDecks()
    d["draw_size"] = int(s.getDrawDeck().getSize())
    d["discard_size"] = int(s.getDiscardDeck().getSize())
    d["players"] = []
    for p in range(n):
        body = s.getPlayerBody(p)
        organs = {}
        for k, v in body.getOrgans().items():
            organs[str(k)] = {
                "state": str(v.state),
                "n_cards": int(v.getComponents().size())
                if hasattr(v, "getComponents")
                else 0,
            }
        entry = {
            "score": d["scores"][p],
            "hand_size": int(decks.get(p).getSize()),
            "body": organs,
        }
        if p == seat:
            entry["hand"] = _cards(decks.get(p), _virus_name)
        else:
            entry["hand_sample"] = _cards(decks.get(p), _virus_name)
        d["players"].append(entry)
    return d


def _extract_diamant(view: TAGState, seat: int) -> dict:
    s = view.raw
    n = int(s.getNPlayers())
    d = _common(view, "diamant", seat)
    in_cave = [int(x) for x in s.getPlayersInCave()]
    hands = s.getHands()
    chests = s.getTreasureChests()
    d["players"] = []
    for p in range(n):
        d["players"].append(
            {
                "score": d["scores"][p],
                "gems_in_hand": int(hands.get(p).getValue()),
                "chest": int(chests.get(p).getValue()),
                "in_cave": p in in_cave,
            }
        )
    d["main_deck_size"] = int(s.getMainDeck().getSize())
    d["relic_deck_size"] = int(s.getRelicDeck().getSize())
    d["discard_size"] = int(s.getDiscardDeck().getSize())
    d["path"] = _cards(s.getPath())
    d["hazards_on_path"] = {str(k): int(v) for k, v in s.getHazardsOnPath().items()}
    d["gems_on_path"] = int(s.getTotalGemsOnPath())
    d["players_in_cave"] = in_cave
    return d


def _extract_pentegrammai(view: TAGState, seat: int) -> dict:
    # Perfect information.
    s = view.raw
    d = _common(view, "pentegrammai", seat)
    n_points = 10
    d["points"] = [
        [int(s.getPiecesAt(i, p)) for p in range(d["n_players"])]
        for i in range(n_points)
    ]
    d["sacred_points"] = [int(x) for x in s.sacredPoints]
    die = _jfield(s, "die")
    d["die_value"] = int(die.getValue())
    d["players"] = [
        {
            "score": d["scores"][p],
            "pieces_at_goal": int(s.getPiecesAtGoal(p)),
            "off_board": int(s.getOffBoard(p)),
        }
        for p in range(d["n_players"])
    ]
    return d


def _extract_explodingkittens(view: TAGState, seat: int) -> dict:
    s = view.raw
    n = int(s.getNPlayers())
    d = _common(view, "explodingkittens", seat)
    d["draw_size"] = int(s.getDrawPile().getSize())
    d["discard_size"] = int(s.getDiscardPile().getSize())
    d["in_play"] = _cards(s.getInPlay())
    d["players"] = []
    for p in range(n):
        hand = s.getPlayerHand(p)
        entry = {
            "score": d["scores"][p],
            "hand_size": int(hand.getSize()),
        }
        if p == seat:
            entry["hand"] = _cards(hand)
        else:
            entry["hand_sample"] = _cards(hand)
        d["players"].append(entry)
    return d


_STATE_CLASS_GAME: dict[str, str] = {
    "SGGameState": "sushigo",
    "LoveLetterGameState": "loveletter",
    "SeaSaltPaperGameState": "seasaltpaper",
    "ColtExpressGameState": "coltexpress",
    "VirusGameState": "virus",
    "DiamantGameState": "diamant",
    "PenteGameState": "pentegrammai",
    "ExplodingKittensGameState": "explodingkittens",
}

_EXTRACTORS: dict[str, Callable[[TAGState, int], dict]] = {
    "sushigo": _extract_sushigo,
    "loveletter": _extract_loveletter,
    "seasaltpaper": _extract_seasaltpaper,
    "coltexpress": _extract_coltexpress,
    "virus": _extract_virus,
    "diamant": _extract_diamant,
    "pentegrammai": _extract_pentegrammai,
    "explodingkittens": _extract_explodingkittens,
}

#: Games with a structured extractor.
SUPPORTED_GAMES = sorted(_EXTRACTORS)


def _game_id_of(view: TAGState) -> str | None:
    """Benchmark game id for a view's underlying state class."""
    raw = view.raw
    cls = str(raw.getClass().getSimpleName())
    return _STATE_CLASS_GAME.get(cls)


def extract(view: TAGState, seat: int) -> dict:
    """Semantic dict for `seat`'s view of a TAG game (see module docstring for the contract).

    ``view`` must be a seat view (``game.get_player_view(seat)`` / ``state.redraw(seat)``);
    on the true state the ``*_sample`` fields would be the real hidden information.
    """
    ensure_jvm()
    game_id = _game_id_of(view)
    if game_id is None:
        raise ValueError(
            f"No structured extractor for state class "
            f"{view.raw.getClass().getSimpleName()}"
        )
    return _EXTRACTORS[game_id](view, int(seat))


def extract_game(game, seat: int) -> dict:
    """Convenience: ``extract(game.get_player_view(seat), seat)`` for a ``TAGGame``."""
    return extract(game.get_player_view(int(seat)), int(seat))


# ---------------------------------------------------------------------------
# Stable action keys
# ---------------------------------------------------------------------------
#
# One canonical string per logical move, stable across states of the same game instance.
# Where the action description already identifies the move the string is parsed; where it is
# ambiguous ("PlayCard", "Play card", a bare Guard guess, class@hash defaults) the action
# object's own fields are read instead.  Component ids that appear in descriptions are
# resolved to semantic names through the same view, so keys stay stable within a game.

KEY_FORMATS: dict[str, str] = {
    "sushigo": "sg:choose:<CardType>[+chop]",
    "loveletter": "ll:play:<CardType>[:guess:<CardType>][:discard] | ll:play:slot<i> "
    "(blind follow-up choice from a hidden hand)",
    "seasaltpaper": "ssp:draw:<pile1|pile2|deck>[:<depth>] | ssp:drawrandom:<pile> | "
    "ssp:draw2disc<n> | ssp:discard:<card>:<pile#> | ssp:<ActionClass>",
    "coltexpress": "ce:scheme:<CardType> | ce:draw:<n> | ce:<ActionClass>[:<fields>]",
    "virus": "vir:replace:<card> | vir:replace2:<a|<b> | vir:newhand | "
    "vir:<ActionClass>[:<card>[:@<target>]]",
    "diamant": "dia:continue | dia:exit | dia:out",
    "pentegrammai": "pg:move:<from>:<to>",
    "explodingkittens": "ek:play:<CardType>[:target<N>] | ek:pass | "
    "ek:placekitten:<index> | ek:givecard:<card>:<giver>-><recipient> | "
    "ek:<ActionClass>[:<fields>]",
}


def _card_type_name(card) -> str:
    """Card type name for SG/ColtExpress-style cards (falls back to the component name)."""
    for field in ("cardType", "type"):
        ct = getattr(card, field, None)
        if ct is not None:
            try:
                return str(ct)
            except Exception:
                pass
    return _jname(card)


# -- per-game key builders ----------------------------------------------------


def _aclass(action):
    """(class object, full class name, simple class name) - one JPype round-trip per action."""
    cls_obj = action.getClass()
    full = str(cls_obj.getName())
    return cls_obj, full, full.rsplit(".", 1)[-1]


def _f(cls_obj, full, obj, name, default=None):
    """Cached reflection field probe: hits and misses are O(1) dict lookups after the first
    sight of (class, field); only the first probe walks the class hierarchy."""
    key = (full, name)
    field = _FIELD_CACHE.get(key)
    if field is None:
        if key in _FIELD_MISSING:
            return default
        search = cls_obj
        while search is not None:
            try:
                field = search.getDeclaredField(name)
                break
            except Exception:
                search = search.getSuperclass()
        if field is None:
            _FIELD_MISSING.add(key)
            return default
        field.setAccessible(True)
        _FIELD_CACHE[key] = field
    return field.get(obj)


def _key_sushigo(raw, action, seat=None) -> str:
    # ChooseCard: public fields playerId/cardIdx/useChopsticks; identity = the chosen card.
    card = action.getCard(raw)
    name = _card_type_name(card) if card is not None else f"slot{int(action.cardIdx)}"
    key = f"sg:choose:{name}"
    if bool(action.useChopsticks):
        key += "+chop"
    return key


def _key_loveletter(raw, action, seat=None) -> str:
    cls_obj, full, _cls = _aclass(action)
    card_type = _f(cls_obj, full, action, "cardType")
    target = _f(cls_obj, full, action, "targetCardType")
    discard = _f(cls_obj, full, action, "discard")
    if card_type is None:
        # Follow-up decisions (e.g. Prince: pick a card from a hand) carry only a slot index.
        # If `seat` is given and that slot is visible to it, the card content is the stable
        # identity; otherwise (unseen hand) the blind slot choice is the logical move.
        card_idx = _f(cls_obj, full, action, "cardIdx", -1)
        player_id = _f(cls_obj, full, action, "playerID", -1)
        name = None
        if (
            seat is not None
            and card_idx is not None
            and card_idx >= 0
            and player_id is not None
        ):
            deck = raw.getPlayerHandCards().get(int(player_id))
            if bool(deck.getVisibilityForPlayer(int(card_idx), int(seat))):
                card = deck.get(int(card_idx))
                name = str(card) if card is not None else None
        key = f"ll:play:{name if name else 'slot' + str(card_idx)}"
    else:
        key = f"ll:play:{card_type}"
    if target is not None:
        key += f":guess:{target}"
    if discard:
        key += ":discard"
    return key


def _ssp_pile_name(raw, deck_from: int) -> str:
    """Resolve a Sea Salt & Paper deck component id to 'pile1'/'pile2'/'deck'."""
    if int(raw.getDrawPile().getComponentID()) == deck_from:
        return "deck"
    piles = raw.getDiscardPiles()
    for i in range(len(piles)):
        if int(piles[i].getComponentID()) == deck_from:
            return f"pile{i + 1}"
    return f"deck{deck_from}"


def _key_seasaltpaper(raw, action, seat=None) -> str:
    cls_obj, full, cls = _aclass(action)
    if cls == "SSPDrawCard":
        return f"ssp:draw:{_ssp_pile_name(raw, int(action.getDeckFrom()))}"
    if cls == "DrawCard":
        # A Crab Duo lets the player choose any depth in the selected pile.
        pile = _ssp_pile_name(raw, int(action.getDeckFrom()))
        return f"ssp:draw:{pile}:{action.getFromIndex()}"
    if cls == "DrawRandom":
        return f"ssp:drawrandom:{_ssp_pile_name(raw, int(action.getDeckFrom()))}"
    if cls == "DrawAndDiscard":
        n_draw = int(_f(cls_obj, full, action, "howManyDraw", 0) or 0)
        n_disc = int(_f(cls_obj, full, action, "howManyDiscard", 0) or 0)
        return f"ssp:draw{n_draw}disc{n_disc}"
    if cls == "Discard":
        card_id = int(_f(cls_obj, full, action, "discardCardId"))
        pile_id = int(_f(cls_obj, full, action, "discardPileId"))
        card = raw.getComponentById(card_id)
        card_name = str(card) if card is not None else f"card{card_id}"
        return f"ssp:discard:{card_name}:{_ssp_pile_name(raw, pile_id)}"
    if cls == "ChoosePile":
        pile_id = int(_f(cls_obj, full, action, "pileId", -1))
        return f"ssp:choose:{_ssp_pile_name(raw, pile_id)}"
    if cls == "DrawMultiple":
        return f"ssp:drawmultiple:{int(_f(cls_obj, full, action, 'count', 0) or 0)}"
    if cls == "LastChance":
        return "ssp:lastchance"
    if cls == "Stop":
        return "ssp:stop"
    return f"ssp:{cls}"


def _key_coltexpress(raw, action, seat=None) -> str:
    cls_obj, full, cls = _aclass(action)
    if cls == "SchemeAction":
        card = action.getCard(raw)
        name = _card_type_name(card) if card is not None else "unknown"
        return f"ce:scheme:{name}"
    if cls == "DrawComponents":
        return f"ce:draw:{int(_f(cls_obj, full, action, 'nComponents'))}"
    if cls == "DrawCard":
        return "ce:draw:1"
    if cls == "MoveMarshalAction":
        return (
            f"ce:movemarshal:{int(_f(cls_obj, full, action, 'sourceCompartment'))}:"
            f"{int(_f(cls_obj, full, action, 'targetCompartment'))}"
        )
    if cls == "MoveSidewaysAction":
        return (
            f"ce:movesideways:{int(_f(cls_obj, full, action, 'sourceCompartment'))}:"
            f"{int(_f(cls_obj, full, action, 'targetCompartment'))}"
        )
    if cls == "MoveVerticalAction":
        return (
            f"ce:movevertical:{int(_f(cls_obj, full, action, 'compartment'))}:"
            f"{bool(_f(cls_obj, full, action, 'climbRoof'))}"
        )
    if cls == "PunchAction":
        return (
            f"ce:punch:{int(_f(cls_obj, full, action, 'opponentID'))}:"
            f"{_f(cls_obj, full, action, 'loot')}"
        )
    if cls == "ShootPlayerAction":
        return f"ce:shoot:{int(_f(cls_obj, full, action, 'targetID'))}"
    if cls == "CollectMoneyAction":
        return f"ce:collect:{_f(cls_obj, full, action, 'loot')}"
    return f"ce:{cls}"


def _key_virus(raw, action, seat=None) -> str:
    cls_obj, full, cls = _aclass(action)
    if cls == "ReplaceAllCards":
        return "vir:replaceall"
    if cls == "ReplaceOneCard":
        card = action.getCard(raw)
        name = _virus_name(card) if card is not None else "unknown"
        return f"vir:replace:{name}"
    if cls == "ReplaceCards":
        names = []
        deck = raw.getComponentById(int(_f(cls_obj, full, action, "deckFrom")))
        idxs = _f(cls_obj, full, action, "idxs")
        if deck is not None and idxs is not None:
            for i in idxs:
                card = deck.get(int(i))
                names.append(_virus_name(card) if card is not None else "?")
        return "vir:replace2:" + "|".join(sorted(names))
    if cls == "DrawNewPlayerHand":
        return "vir:newhand"
    # Play* / Apply* actions all extend DrawCard: the card comes from the hand, and the
    # target organ / player are fields on the subclass.
    card = action.getCard(raw) if hasattr(action, "getCard") else None
    name = _virus_name(card) if card is not None else None
    organ = _f(cls_obj, full, action, "organ")
    other_player = _f(cls_obj, full, action, "otherPlayerId")
    key = f"vir:{cls}"
    if name is not None:
        key += f":{name}"
    if organ is not None:
        key += f":on:{organ}"
    if other_player is not None:
        key += f":@{other_player}"
    return key


def _key_diamant(raw, action, seat=None) -> str:
    return {
        "ContinueInCave": "dia:continue",
        "ExitFromCave": "dia:exit",
        "OutOfCave": "dia:out",
    }.get(_aclass(action)[2], None) or f"dia:{_aclass(action)[2]}"


def _key_move_parse(desc: str, prefix: str) -> str:
    if desc == "Roll Dice":
        return f"{prefix}:roll"
    if desc == "DoNothing":
        return f"{prefix}:donothing"
    # "Move from A to B" (Pente Grammai) or "Move Piece from A to B" (Backgammon/XII Scripta).
    parts = desc.split(" ")
    if (
        len(parts) == 5
        and parts[0] == "Move"
        and parts[1] == "from"
        and parts[3] == "to"
    ):
        return f"{prefix}:move:{parts[2]}:{parts[4]}"
    if (
        len(parts) == 6
        and parts[0] == "Move"
        and parts[1] == "Piece"
        and parts[2] == "from"
        and parts[4] == "to"
    ):
        return f"{prefix}:move:{parts[3]}:{parts[5]}"
    raise ValueError(f"Unrecognised move: {desc!r}")


def _key_pentegrammai(raw, action, seat=None) -> str:
    return _key_move_parse(str(action), "pg")


def _key_explodingkittens(raw, action, seat=None) -> str:
    cls_obj, full, cls = _aclass(action)
    if cls == "PlayEKCard":
        key = f"ek:play:{action.cardType}"
        if int(action.target) != -1:
            key += f":target{int(action.target)}"
        return key
    if cls == "Pass":
        return "ek:pass"
    if cls == "PlaceKitten":
        # Where in the draw pile the kitten is re-inserted (0..n) is the whole decision.
        return f"ek:placekitten:{int(action.index)}"
    if cls == "GiveCard":
        return (
            f"ek:givecard:{_f(cls_obj, full, action, 'cardType')}"
            f":{_f(cls_obj, full, action, 'giver')}->{_f(cls_obj, full, action, 'recipient')}"
        )
    card_type = _f(cls_obj, full, action, "cardType")
    target = _f(cls_obj, full, action, "target", _f(cls_obj, full, action, "playerID"))
    key = f"ek:{cls}"
    if card_type is not None:
        key += f":{card_type}"
    if target is not None:
        key += f":@{target}"
    return key


def _key_builder_for(raw):
    """Builder (raw, action, seat) -> key for the state's game, or None."""
    cls = str(raw.getClass().getSimpleName())
    builder = {
        "SGGameState": _key_sushigo,
        "LoveLetterGameState": _key_loveletter,
        "SeaSaltPaperGameState": _key_seasaltpaper,
        "ColtExpressGameState": _key_coltexpress,
        "VirusGameState": _key_virus,
        "DiamantGameState": _key_diamant,
        "PenteGameState": _key_pentegrammai,
        "ExplodingKittensGameState": _key_explodingkittens,
    }.get(cls)
    return builder


def action_key(
    state: TAGState | TAGGame, action_idx: int, seat: int | None = None
) -> str:
    """Canonical key for the logical move at `action_idx` in `state` (TAGState or TAGGame).

    The key is stable across different states of the same game instance: the same logical
    move maps to the same key, and distinct logical moves map to distinct keys.  Actions that
    are logically identical to the seat (e.g. two copies of the same card in hand) share a key
    on purpose: from the acting seat's view they are the same move.

    `seat` (the observing seat, when `state` is that seat's view) sharpens a few keys where a
    hidden slot can only be named as a slot unless it is visible to the seat (Love Letter
    follow-up decisions); it is optional everywhere else.
    """
    raw = state.raw_state if isinstance(state, TAGGame) else state.raw
    builder = _key_builder_for(raw)
    if builder is None:
        raise ValueError(
            f"No action key format for state class {raw.getClass().getSimpleName()}"
        )
    action = state._get_actions().get(int(action_idx))
    return builder(raw, action, seat)


def action_keys(state: TAGState | TAGGame, seat: int | None = None) -> dict[int, str]:
    """{action index: canonical key} for every legal action in `state`.

    Returns ``{}`` for terminal states: some TAG forward models (Poker) assert when asked
    to compute actions on a finished game.
    """
    if bool(state.is_terminal()):
        return {}
    raw = state.raw_state if isinstance(state, TAGGame) else state.raw
    builder = _key_builder_for(raw)
    if builder is None:
        raise ValueError(
            f"No action key format for state class {raw.getClass().getSimpleName()}"
        )
    actions = state._get_actions()
    return {i: builder(raw, actions.get(i), seat) for i in range(int(actions.size()))}


__all__ = [
    "extract",
    "extract_game",
    "action_key",
    "action_keys",
    "SUPPORTED_GAMES",
    "KEY_FORMATS",
]
