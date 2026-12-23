"""Core TAG wrapper module: JVM initialization, game loading, and state wrapping."""

from __future__ import annotations

import os
import random
import subprocess
from pathlib import Path
from typing import Any

import jpype
import jpype.imports

CODE_ROOT = Path(__file__).resolve().parents[1]
# Holds PyTAG and the optional jars. As in harness/__init__.py, which is not imported here because builder agents
# can read this package but not harness/.
PROJECT_ROOT = Path(os.environ.get("BENCH_PROJECT_ROOT") or CODE_ROOT).resolve()
REPO_ROOT = PROJECT_ROOT
JAR_PATH = PROJECT_ROOT / "PyTAG" / "pytag" / "jars" / "TAG.jar"
JARS_DIR = PROJECT_ROOT / "tag_games" / "jars"
KRYO_JARS = sorted(JARS_DIR.glob("*.jar")) if os.path.isdir(JARS_DIR) else []

# JDK 21 packages Kryo/objenesis need opened to the unnamed module for reflection (H7): every JVM
# this module starts gets them, so the referee and a bot process share one JVM configuration.
KRYO_ADD_OPENS = (
    "java.base/java.lang",
    "java.base/java.lang.reflect",
    "java.base/java.lang.invoke",
    "java.base/java.util",
    "java.base/java.util.concurrent",
    "java.base/java.util.concurrent.atomic",
    "java.base/java.math",
    "java.base/java.text",
    "java.base/java.util.regex",
    "java.base/java.io",
    "jdk.unsupported/sun.misc",
    "java.desktop/java.awt",
    "java.desktop/java.awt.geom",
)


def _get_java_home() -> str:
    if "JAVA_HOME" in os.environ and os.path.isdir(os.environ["JAVA_HOME"]):
        return os.environ["JAVA_HOME"]
    # Check standard Homebrew path first to avoid invoking brew in sandbox
    standard_brew = "/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home"
    if os.path.isdir(standard_brew):
        return standard_brew
    try:
        prefix = subprocess.check_output(
            ["brew", "--prefix", "openjdk@21"], text=True
        ).strip()
        candidate = os.path.join(prefix, "libexec", "openjdk.jdk", "Contents", "Home")
        if os.path.isdir(candidate):
            return candidate
    except Exception:
        pass
    raise RuntimeError(
        "Could not find Java 21 Home. Please ensure openjdk@21 is installed."
    )


def h7_jvm_requested() -> bool:
    """BENCH_TAG_BOT_PROCESS: "1" = TAG bots in their own processes, "jvm" = the Kryo JVM with bots
    in-process (the comparison arm of the H7 experiments). Unset or "0" = the default JVM, unchanged.
    Off by default: the existing builds were made and are scored on the default JVM."""
    return os.environ.get("BENCH_TAG_BOT_PROCESS", "0") in ("1", "jvm")


def ensure_jvm(kryo: bool | None = None):
    """Start JVM lazily if not already running, pointing classpath at TAG.jar.

    kryo=None follows h7_jvm_requested(); tag_games.kryo passes True. The default JVM (switch off) is the
    pre-H7 configuration, byte for byte. The Kryo JVM differs as follows. The Kryo jars (tag_games/jars/, H7) ride along when present: a state-serializing referee and a
    bot process that rebuilds seat views then share one JVM configuration, and code that never
    touches tag_games.kryo is unaffected. -XX:-UsePerfData keeps the JVM from writing
    /tmp/hsperfdata_<user> (a sandboxed bot process may write nowhere but its temp dir).

    -XX:hashCode=2 pins every identity hash code to a constant. TAG assembles some decks by
    iterating HashMaps keyed by enums (e.g. Sushigo's nCardsPerType), and Enum.hashCode() is
    identity-based, so with the JVM's default hash scheme the dealt order depends on where the
    identity-hash sequence stood when the enum was first hashed - i.e. on whatever the JVM did
    before the game was created. Deals then differ between a referee that built bots in-process
    and one that did not (H7 decision equality), and between any two JVMs with different
    histories. With the constant scheme those maps iterate in insertion order, so every TAG JVM
    deals identically for a given seed."""
    if jpype.isJVMStarted():
        return

    jar = str(JAR_PATH.resolve())
    if not os.path.isfile(jar):
        raise FileNotFoundError(f"TAG.jar not found at {jar}")

    java_home = _get_java_home()
    os.environ["JAVA_HOME"] = java_home
    jvm_lib = os.path.join(java_home, "lib", "server", "libjvm.dylib")
    if not os.path.isfile(jvm_lib):
        jvm_lib = jpype.getDefaultJVMPath()

    if kryo if kryo is not None else h7_jvm_requested():
        classpath = ":".join([jar] + [str(p.resolve()) for p in KRYO_JARS])
        args = [
            f"-Djava.class.path={classpath}",
            "-Djava.awt.headless=true",
            "-XX:-UsePerfData",
            "-XX:+UnlockExperimentalVMOptions",
            "-XX:hashCode=2",
        ]
        args += [f"--add-opens={pkg}=ALL-UNNAMED" for pkg in KRYO_ADD_OPENS]
    else:
        args = [
            f"-Djava.class.path={jar}",
            "--add-opens=java.base/java.lang=ALL-UNNAMED",
            "-Djava.awt.headless=true",
        ]
    jpype.startJVM(jvm_lib, *args, convertStrings=False)


def _get_classes():
    ensure_jvm()
    GameType = jpype.JClass("games.GameType")
    CoreConstants = jpype.JClass("core.CoreConstants")
    GameResult = CoreConstants.GameResult
    return GameType, GameResult


def _is_tunable(params) -> bool:
    """True if the parameters object is a TunableParameters (setParameterValue/preset reads by name)."""
    return jpype.JClass("core.interfaces.ITunableParameters").class_.isInstance(params)


def _java_value(value):
    """A Python scalar as the Java type TAG's parameter state expects.

    JPype boxes a Python int as java.lang.Long whenever the target is Object or an erased generic. A Long put into
    TAG's HashMap<Pair<...>, Integer> (Sushi Go! deck counts) is not an Integer, so the engine either fails the
    cast or never matches the key: the variant then silently plays the default game. jpype.JInt boxes as
    java.lang.Integer, JBoolean as java.lang.Boolean.
    """
    if isinstance(value, bool):
        return jpype.JBoolean(value)
    if isinstance(value, int):
        return jpype.JInt(value)
    if isinstance(value, float):
        return jpype.JDouble(value)
    if isinstance(value, str):
        return jpype.JString(value)
    raise TypeError(
        f"Unsupported TAG parameter value {value!r}: use int, bool, float or str"
    )


_BOXED_NAMES = {
    bool: "java.lang.Boolean",
    int: "java.lang.Integer",
    float: "java.lang.Double",
    str: "java.lang.String",
}


def _check_readback(where: str, got, want) -> None:
    """Fail loudly unless the value read back is the override, in the Java type the engine expects."""
    boxed = _BOXED_NAMES.get(type(want))
    if boxed is not None and hasattr(got, "getClass"):
        actual = str(got.getClass().getName())
        if actual != boxed:
            raise AssertionError(
                f"parameter {where} stored as {actual}, expected {boxed}: a plain Python int boxes to "
                f"java.lang.Long in erased generic maps, which the engine ignores - pass jpype.JInt"
            )
    if isinstance(want, bool):
        same = bool(got) == want
    elif isinstance(want, int):
        same = int(got) == want
    elif isinstance(want, float):
        same = float(got) == want
    elif isinstance(want, str):
        same = str(got) == want
    else:
        same = got == want
    if not same:
        raise AssertionError(
            f"parameter {where} reads back as {got!r}, expected {want!r}"
        )


def _map_key_forms(key) -> list[str]:
    """Names a map key can be addressed by: 'a/b' and 'a' for utilities.Pair, str(key) otherwise."""
    if str(key.getClass().getSimpleName()) == "Pair":
        return [f"{key.a}/{key.b}", str(key.a)]
    return [str(key)]


def apply_parameter_overrides(params, overrides: list[dict[str, Any]]) -> None:
    """Apply rule overrides to a live TAG parameters object, verifying each one.

    An override is {"name", "value"} for a tunable parameter or a public field, or {"name", "key", "value"} for an
    entry of a parameters map (Sushi Go! deck counts). TunableParameters games go through setParameterValue, so
    copy() and the engine's own _reset() keep the variant; other games take the public field or map entry. Every
    override is read back from the object and type-checked (_check_readback).
    """
    tunables = (
        {str(n) for n in params.getParameterNames()} if _is_tunable(params) else set()
    )
    fields = {str(f.getName()) for f in params.getClass().getFields()}
    for spec in overrides:
        name, want = str(spec.get("name", "")), spec.get("value")
        if not name or "value" not in spec:
            raise ValueError(f"parameter override needs name and value: {spec}")
        if "key" in spec:
            target = getattr(params, name)
            key = next(
                (k for k in target.keySet() if str(spec["key"]) in _map_key_forms(k)),
                None,
            )
            if key is None:
                raise ValueError(
                    f"no key {spec['key']!r} in {params.getClass().getSimpleName()}.{name}; keys: "
                    f"{[form for k in target.keySet() for form in _map_key_forms(k)]}"
                )
            target.put(key, _java_value(want))
            got, where = target.get(key), f"{name}[{spec['key']}]"
        elif name in tunables:
            params.setParameterValue(name, _java_value(want))
            got, where = params.getParameterValue(name), name
        elif name in fields:
            setattr(params, name, _java_value(want))
            got, where = getattr(params, name), name
        else:
            raise ValueError(
                f"unknown parameter {name!r} for {params.getClass().getSimpleName()}; tunable names "
                f"{sorted(tunables)}, public fields {sorted(fields)}"
            )
        _check_readback(where, got, want)


def build_parameters(gt, seed: int, overrides: list[dict[str, Any]]):
    """The Java parameters object createGameInstance(nPlayers, seed) would build, with the overrides applied."""
    ensure_jvm()
    params = gt.createParameters(jpype.JLong(seed))
    apply_parameter_overrides(params, overrides)
    return params


def _declared_field(cls, name: str):
    """The field `name` that `cls` or its nearest superclass declares; None when no class declares it."""
    while cls is not None:
        try:
            return cls.getDeclaredField(name)
        except (
            Exception
        ):  # java.lang.NoSuchFieldException: not this class, try the parent
            cls = cls.getSuperclass()
    return None


def _new_random(seed):
    """java.util.Random(seed); the seed may arrive as a Python int or as a Java long."""
    return jpype.JClass("java.util.Random")(jpype.JLong(int(seed)))


def _redeterminisation_fields(state) -> list:
    """Every `redeterminisationRnd` field the state's class hierarchy declares, made accessible.

    AbstractGameState declares one (protected, `new Random()`, AbstractGameState.java:108). LoveLetterGameState
    declares a second, package-private field with the same name that shadows it, and Love Letter's own
    _copy() shuffles with *that* one (`new Random(System.currentTimeMillis())`, LoveLetterGameState.java:32),
    so a walk that stopped at the first hit would leave Love Letter unseeded.
    """
    fields, cls = [], state.getClass()
    while cls is not None:
        try:
            field = cls.getDeclaredField("redeterminisationRnd")
        except Exception:
            pass
        else:
            field.setAccessible(True)
            fields.append(field)
        cls = cls.getSuperclass()
    return fields


def seed_redeterminisation(state, seed: int) -> None:
    """Seed every redeterminisation generator of `state` (see _redeterminisation_fields).

    TAG draws the hidden components of a seat copy from these generators: AbstractGameState.copy(playerId)
    seeds the copy's `rnd` from it and each game's _copy() shuffles or resamples with it. The engine creates
    them unseeded and every copy re-creates them unseeded, so a state left alone returns a different
    information set on every call - and so does every determinisation a bot builds from one. A referee that
    wants to replay a deal seeds the live state's generator here before taking a view, and the view's own
    generator is then branched from it by _seat_copy.
    """
    for field in _redeterminisation_fields(state):
        field.set(state, _new_random(seed))


def _branch_redeterminisation(source, copy_state) -> None:
    """Give `copy_state` a generator stream branched from `source`'s, the way copy() already branches `rnd`.

    AbstractGameState.copy() seeds the copy's `rnd` from the *source's* redeterminisationRnd, but no longer
    branches redeterminisationRnd itself (that block went upstream with AbstractParameters.redeterminisationSeed).
    A copy therefore starts with a fresh unseeded generator, and a copy of a copy - or a second redraw from a
    bot's view - is unreproducible again. One drawn long per field keeps the whole copy tree of a seeded state
    reproducible.
    """
    for field in _redeterminisation_fields(copy_state):
        field.set(copy_state, _new_random(field.get(source).nextLong()))


def seed_player_rng(player, seed: int) -> None:
    """Seed a TAG Java player's random generator with the harness bot seed; a no-op for a Python baseline.

    PlayerFactory builds "random", "osla" and "mcts" through constructors that take no seed, so
    AbstractPlayer.rnd stays `new Random(System.currentTimeMillis())` and the seed the harness passes to
    create_baseline never reached Java: the same deal chose different moves on every replay. BasicMCTS keeps
    the seed in its parameters as well (its copy() re-reads it), so that is set too. A wall-clock budget
    (mcts_low/mcts_high, BUDGET_TIME) still varies the number of iterations, so such a rung cannot replay
    even with every generator seeded - only its randomness is fixed here.
    """
    if player is None or not hasattr(player, "getClass"):
        return
    field = _declared_field(player.getClass(), "rnd")
    if field is not None:
        field.setAccessible(True)
        field.set(player, _new_random(seed))
    try:
        player.getParameters().setRandomSeed(jpype.JLong(int(seed)))
    except Exception:
        pass  # plain PlayerParameters: only MCTS reads the tunable back


_HIDE_RNG = random.Random()


def _hide_loveletter_removed_card(st, player_id: int) -> None:
    """Fix a TAG v4.0 leak in LoveLetterGameState._copy(playerId) (17 Nov 2026).

    The engine keeps the true face-down removed card in every seat's copy and never puts it back into the
    pool it redraws from, so a determinised opponent hand can never be the removed card. Swap the removed
    card with a uniformly chosen hidden slot (draw pile or the opponent's unseen hand cards), or leave it,
    so the hidden cards are again a uniform random arrangement of everything the seat has not seen.
    """
    if str(st.getClass().getSimpleName()) != "LoveLetterGameState":
        return
    field = st.getClass().getDeclaredField("removedCard")
    field.setAccessible(True)
    removed = field.get(st)
    draw = st.getDrawPile()
    if removed is None:
        return
    slots = [(draw, j) for j in range(draw.getSize())]
    hands = st.getPlayerHandCards()
    if draw.getSize() == 0:
        # A Prince can put the reserve card into play after the last draw. Until then
        # it is still hidden, even when only the opponent's hand remains to sample.
        removed_id = removed.getComponentID()
        if any(
            card.getComponentID() == removed_id
            for decks in (hands, st.getPlayerDiscardCards())
            for deck in decks
            for card in deck.getComponents()
        ):
            return
    for i in range(hands.size()):
        if i == player_id:
            continue
        deck = hands.get(i)
        for j in range(deck.getSize()):
            if not deck.getVisibilityForPlayer(j, player_id):
                slots.append((deck, j))
    k = _HIDE_RNG.randrange(len(slots) + 1)
    if k == len(slots):
        return
    deck, j = slots[k]
    card = deck.get(j)
    deck.setComponent(j, removed)
    field.set(st, card)


def _seat_copy(raw, player_id: int):
    if str(raw.getClass().getSimpleName()) == "SGGameState":
        # TAG v4.0's Sushi Go seat copy mutates its source turn owner and hand components.
        copy_state = raw.copy()
        # The seat copy below redraws the unknown hands by shuffling from the *intermediate's* generator, which
        # raw.copy() left unseeded: branch it from raw before it is used.
        _branch_redeterminisation(raw, copy_state)
        copy_state = copy_state.copy(int(player_id))
        copy_state.setTurnOwner(raw.getTurnOwner())
    else:
        copy_state = raw.copy(int(player_id))
    _hide_loveletter_removed_card(copy_state, int(player_id))
    _branch_redeterminisation(raw, copy_state)
    return copy_state


class TAGState:
    """Wrapper around a Java AbstractGameState instance for bot simulation and search."""

    def __init__(self, raw_state, fm, gt=None):
        self._raw = raw_state
        self._fm = fm
        self._gt = gt
        self._cached_actions = None

    @property
    def raw(self):
        """The underlying Java AbstractGameState object."""
        return self._raw

    @property
    def fm(self):
        """The underlying Java AbstractForwardModel object."""
        return self._fm

    def copy(self) -> TAGState:
        """Return an independent copy of this game state."""
        copy_state = self._raw.copy()
        _branch_redeterminisation(self._raw, copy_state)
        return TAGState(copy_state, self._fm, self._gt)

    def redraw(self, player_id: int) -> TAGState:
        """Return a fresh information-set determinization from player_id's perspective.

        The acting player's private cards/pieces are preserved; all unseen information
        is re-drawn at random from the pool of unobserved components.
        """
        return TAGState(_seat_copy(self._raw, player_id), self._fm, self._gt)

    def _get_actions(self):
        if self._cached_actions is None:
            self._cached_actions = self._fm.computeAvailableActions(self._raw)
        return self._cached_actions

    def legal_actions(self) -> list[int]:
        """Return list of integer action indices available in this state."""
        actions = self._get_actions()
        return list(range(actions.size()))

    def action_descriptions(self) -> list[str]:
        """Return list of human-readable action description strings."""
        actions = self._get_actions()
        return [str(actions.get(i)) for i in range(actions.size())]

    def step(self, action_idx: int):
        """Advance this state in-place by applying the action at action_idx."""
        actions = self._get_actions()
        if action_idx < 0 or action_idx >= actions.size():
            raise IndexError(
                f"Action index {action_idx} out of range [0, {actions.size()})"
            )
        action = actions.get(action_idx)
        self._fm.next(self._raw, action)
        self._cached_actions = None

    def is_terminal(self) -> bool:
        """Return True if the game has ended."""
        return bool(self._raw.isGameOver())

    def current_player(self) -> int:
        """Return the seat index of the player whose turn it is to act."""
        return int(self._raw.getCurrentPlayer())

    def action_name(self, action_idx: int) -> str:
        """Human-readable description of one legal action."""
        return str(self._get_actions().get(int(action_idx)))

    def action_names(self) -> dict[int, str]:
        """{action index: description} for every legal action."""
        return dict(enumerate(self.action_descriptions()))

    def returns(self) -> list[float]:
        """Per-seat result: +1 win, -1 loss, 0 draw or ongoing."""
        return [self.result(p) for p in range(int(self._raw.getNPlayers()))]

    def result(self, player_id: int) -> float:
        """Return game result for player_id: +1.0 (win), -1.0 (loss), 0.0 (draw/ongoing)."""
        _, GameResult = _get_classes()
        res = self._raw.getPlayerResults()[int(player_id)]
        if res == GameResult.WIN_GAME:
            return 1.0
        elif res == GameResult.LOSE_GAME:
            return -1.0
        else:
            return 0.0

    def score(self, player_id: int) -> float:
        """Return the raw score of player_id."""
        return float(self._raw.getGameScore(int(player_id)))

    def score_margin(self, player_id: int) -> float:
        """Return the score difference between player_id and the opponent."""
        p = int(player_id)
        return float(self._raw.getGameScore(p) - self._raw.getGameScore(1 - p))

    def __repr__(self) -> str:
        return f"<TAGState {self._raw.getClass().getSimpleName()} p={self.current_player()} terminal={self.is_terminal()}>"


class TAGGame:
    """Thin wrapper around a TAG Game instance so the harness does not touch JPype directly."""

    def __init__(
        self,
        tag_name: str,
        seed: int,
        n_players: int = 2,
        params: list[dict[str, Any]] | None = None,
    ):
        ensure_jvm()
        GameType, _ = _get_classes()
        if not hasattr(GameType, tag_name):
            raise ValueError(f"Unknown TAG GameType: {tag_name}")
        self.tag_name = tag_name
        self.gt = getattr(GameType, tag_name)
        self.seed = int(seed)
        self.n_players = int(n_players)
        self.params = [dict(p) for p in params] if params else []

        if self.params:
            # 3-argument overload: the parameters createParameters(seed) would build, plus the rule overrides.
            self.game = self.gt.createGameInstance(
                self.n_players,
                jpype.JLong(self.seed),
                build_parameters(self.gt, self.seed, self.params),
            )
        else:
            self.game = self.gt.createGameInstance(self.n_players, self.seed)
        self.state = self.game.getGameState()
        self.fm = self.game.getForwardModel()
        self._cached_actions = None

    @property
    def raw_state(self):
        return self.state

    @property
    def raw_fm(self):
        return self.fm

    def current_player(self) -> int:
        """Return the current player index."""
        return int(self.state.getCurrentPlayer())

    def _get_actions(self):
        if self._cached_actions is None:
            self._cached_actions = self.fm.computeAvailableActions(self.state)
        return self._cached_actions

    def get_legal_actions(self) -> list[tuple[int, str]]:
        """Return stable list of (index, readable string) for all legal actions."""
        actions = self._get_actions()
        return [(i, str(actions.get(i))) for i in range(actions.size())]

    def legal_action_indices(self) -> list[int]:
        """Return stable list of action indices."""
        actions = self._get_actions()
        return list(range(actions.size()))

    def apply_action(self, action_idx: int):
        """Apply an action by index to the genuine game state."""
        actions = self._get_actions()
        if action_idx < 0 or action_idx >= actions.size():
            raise IndexError(
                f"Action index {action_idx} out of range [0, {actions.size()})"
            )
        action = actions.get(action_idx)
        self.fm.next(self.state, action)
        self._cached_actions = None

    def is_terminal(self) -> bool:
        """Return True if the game is over."""
        return bool(self.state.isGameOver())

    def get_results(self) -> list[float]:
        """Return result per player (+1 win, -1 loss, 0 draw)."""
        _, GameResult = _get_classes()
        results = []
        for p in range(self.n_players):
            res = self.state.getPlayerResults()[p]
            if res == GameResult.WIN_GAME:
                results.append(1.0)
            elif res == GameResult.LOSE_GAME:
                results.append(-1.0)
            else:
                results.append(0.0)
        return results

    def get_scores(self) -> list[float]:
        """Return score per player."""
        return [float(self.state.getGameScore(p)) for p in range(self.n_players)]

    def get_score_margins(self) -> list[float]:
        """Return score margin per player."""
        sc = self.get_scores()
        return [sc[0] - sc[1], sc[1] - sc[0]]

    def get_player_view(self, player_id: int) -> TAGState:
        """Return a player's view: a state determinization copy seen from player_id only.

        The genuine state is never modified and opponent hidden information is redrawn.
        """
        copy_state = _seat_copy(self.state, player_id)
        return TAGState(copy_state, self.fm, self.gt)
