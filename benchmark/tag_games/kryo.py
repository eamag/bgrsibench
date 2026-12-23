"""Kryo serialization of TAG states (H7, out-of-process TAG bots).

Generic reflection-based serialization of a TAG seat view (`state.copy(playerId)`) with Kryo 5
(jars in `tag_games/jars/`, loaded by `core.ensure_jvm`), so a bot process with its own JVM and
TAG.jar can rebuild an equivalent state and run the forward model on it. No per-game code.

Requirements found by the H7 spike (results/v7_prep_20261130/reports/h7_spike.md):
- `setReferences(true)`: Kryo 5 disables references by default; TAG graphs share objects (the
  allComponents registry references the same Decks as the state fields), and without references
  every shared Deck/Card is duplicated and registry mutations land in a stale copy.
- `DefaultInstantiatorStrategy(StdInstantiatorStrategy)`: Kryo's no-arg constructor first (JDK
  collections get a real backing array; objenesis-only leaves Vector.elementData null), objenesis
  Std fallback for TAG classes without no-arg constructors (needs the reflectasm jar).
- serialize transient fields: TAG's `Component.componentID`/`ownerId` and a few action fields are
  `transient` but semantic (card equality uses componentID).
- `ElapsedCpuTimer` beans (JDK-internal objects) nulled before serialize, fresh ones restored after.
- TAG's global `Component.ID` static counter is JVM-global and semantic for games that create
  components at runtime: it is read on the referee side and set on the bot side with every frame.
- Kryo copies `java.util.Random` objects but not their future draw sequence (the scrambled 48-bit
  seed is not restored), so a rebuilt state would roll different dice than the seat view it came
  from. The referee therefore ships the internal state of every `Random` field on the state
  (rnd, redeterminisationRnd, and game-specific ones such as ColtExpress's playerHandRnd) with
  every frame, and the bot process restores them after deserialization.
"""

from __future__ import annotations

import time
from pathlib import Path

KRYO_JARS = sorted((Path(__file__).resolve().parent / "jars").glob("*.jar"))


def kryo_on_classpath() -> bool:
    """True when the Kryo jars are present (core.ensure_jvm puts them on the classpath)."""
    return any(p.name == "kryo-5.6.2.jar" for p in KRYO_JARS)


_KRYO = None
_BEAN_FIELD = None
_TIMER_FIELD = None
_ID_FIELD = None
_RANDOM_FIELDS_CACHE: dict[str, list] = {}
_RANDOM_STATE_FIELDS: tuple = ()


def get_kryo():
    """A Kryo instance: no registration, objenesis fallback, transient fields serialized."""
    global _KRYO
    from tag_games.core import ensure_jvm

    ensure_jvm(kryo=True)
    if _KRYO is None:
        import jpype

        try:
            Kryo = jpype.JClass("com.esotericsoftware.kryo.Kryo")
            Std = jpype.JClass("org.objenesis.strategy.StdInstantiatorStrategy")
            Default = jpype.JClass(
                "com.esotericsoftware.kryo.util.DefaultInstantiatorStrategy"
            )
            Config = jpype.JClass(
                "com.esotericsoftware.kryo.serializers.FieldSerializer$FieldSerializerConfig"
            )
            Factory = jpype.JClass(
                "com.esotericsoftware.kryo.SerializerFactory$FieldSerializerFactory"
            )
        except Exception as e:  # noqa: BLE001  (NoClassDefFoundError from JClass)
            raise RuntimeError(
                f"Kryo classes are not on the JVM classpath ({e}); the jars live at {KRYO_JARS[0].parent}. "
                f"Out-of-process TAG bots need them."
            ) from e
        k = Kryo()
        k.setRegistrationRequired(False)
        k.setReferences(True)
        k.setInstantiatorStrategy(Default(Std()))
        # TAG's Component.componentID/ownerId and a few action fields are `transient` but SEMANTIC
        # (card equality uses componentID). Kryo's pre-registered serializers (maps, collections,
        # enums, arrays, ...) are matched first, so this factory only affects plain classes.
        cfg = Config()
        cfg.setSerializeTransient(True)
        k.setDefaultSerializer(Factory(cfg))
        _KRYO = k
    return _KRYO


def _timer_fields():
    """(Field for playerTimer[] on the state, Field for the ThreadMXBean on ElapsedCpuTimer)."""
    global _BEAN_FIELD, _TIMER_FIELD
    from tag_games.core import ensure_jvm

    ensure_jvm(kryo=True)
    if _BEAN_FIELD is None:
        import jpype

        ET = jpype.JClass("utilities.ElapsedCpuTimer")
        f = ET.class_.getDeclaredField("bean")
        f.setAccessible(True)
        _BEAN_FIELD = f
        AGS = jpype.JClass("core.AbstractGameState")
        pf = AGS.class_.getDeclaredField("playerTimer")
        pf.setAccessible(True)
        _TIMER_FIELD = pf
    return _TIMER_FIELD, _BEAN_FIELD


def _is_tag_state(obj) -> bool:
    """True when obj is a TAG AbstractGameState (the only thing the timer/Random helpers accept)."""
    import jpype

    return bool(jpype.JClass("core.AbstractGameState").class_.isInstance(obj))


def null_timer_beans(st) -> int:
    """Set the ThreadMXBean of every player timer to null (a JDK-internal object Kryo must not carry).

    Only Game.run()/PyTAG's loop read the timers; fm.next()/computeAvailableActions never do.
    Returns how many beans were nulled; 0 for anything that is not a TAG state."""
    if not _is_tag_state(st):
        return 0
    pf, bf = _timer_fields()
    timers = pf.get(st)
    if timers is None:
        return 0
    n = 0
    for i in range(len(timers)):
        t = timers[i]
        if t is not None:
            bf.set(t, None)
            n += 1
    return n


def restore_timer_beans(st) -> int:
    """Re-attach a fresh ThreadMXBean to every player timer of a deserialized state. No-op for
    anything that is not a TAG state (deserialize() also round-trips plain objects)."""
    if not _is_tag_state(st):
        return 0
    pf, bf = _timer_fields()
    timers = pf.get(st)
    if timers is None:
        return 0
    import jpype

    bean = jpype.JClass("java.lang.management.ManagementFactory").getThreadMXBean()
    n = 0
    for i in range(len(timers)):
        t = timers[i]
        if t is not None:
            bf.set(t, bean)
            n += 1
    return n


def _id_field():
    """The static Component.ID counter (reflection; not final, settable)."""
    global _ID_FIELD
    from tag_games.core import ensure_jvm

    ensure_jvm(kryo=True)
    if _ID_FIELD is None:
        import jpype

        Component = jpype.JClass("core.components.Component")
        f = Component.class_.getDeclaredField("ID")
        f.setAccessible(True)
        _ID_FIELD = f
    return _ID_FIELD


def get_component_counter() -> int:
    """Current value of TAG's global component ID counter."""
    return int(_id_field().get(None))


def set_component_counter(v: int) -> None:
    """Reset the counter. Runtime-created components (a rebuilt deck, a dealt card) draw IDs from
    this JVM-global counter, so a bot process that must produce the same action strings as the
    referee's JVM starts every frame from the referee's value."""
    import jpype

    _id_field().set(None, jpype.JInt(v))


def _random_state_fields() -> tuple:
    """(seed Field on Random, value Field on AtomicLong, gauss Field, have Field), cached."""
    global _RANDOM_STATE_FIELDS
    from tag_games.core import ensure_jvm

    ensure_jvm(kryo=True)
    if not _RANDOM_STATE_FIELDS:
        import jpype

        Random = jpype.JClass("java.util.Random")
        AtomicLong = jpype.JClass("java.util.concurrent.atomic.AtomicLong")
        seed_f = Random.class_.getDeclaredField("seed")
        seed_f.setAccessible(True)
        value_f = AtomicLong.class_.getDeclaredField("value")
        value_f.setAccessible(True)
        gauss_f = Random.class_.getDeclaredField("nextNextGaussian")
        gauss_f.setAccessible(True)
        have_f = Random.class_.getDeclaredField("haveNextNextGaussian")
        have_f.setAccessible(True)
        _RANDOM_STATE_FIELDS = (seed_f, value_f, gauss_f, have_f)
    return _RANDOM_STATE_FIELDS


def _state_random_fields(cls) -> list:
    """[(key, Field)] of every java.util.Random field declared on cls or a superclass. The key is
    "<declaring class>#<field name>", stable across JVMs, so a captured map can be applied to the
    deserialized state of another JVM. Cached per class."""
    name = str(cls.getName())
    cached = _RANDOM_FIELDS_CACHE.get(name)
    if cached is not None:
        return cached
    import jpype

    Random = jpype.JClass("java.util.Random")
    out = []
    c = cls
    while c is not None:
        for f in c.getDeclaredFields():
            if jpype.JClass("java.lang.reflect.Modifier").isStatic(f.getModifiers()):
                continue
            if not Random.class_.isAssignableFrom(f.getType()):
                continue
            f.setAccessible(True)
            out.append((f"{f.getDeclaringClass().getName()}#{f.getName()}", f))
        c = c.getSuperclass()
    _RANDOM_FIELDS_CACHE[name] = out
    return out


def capture_randoms(obj) -> dict[str, dict]:
    """Internal state of every Random field on obj, keyed "<class>#<field>".

    Kryo round-trips Random objects unfaithfully: the copy draws a different sequence than the
    original would have. Games whose forward model draws dice (CantStop) or whose search copies
    draw from redeterminisationRnd would then decide differently from the referee's own seat view,
    so the referee ships the real state of every Random with the frame and the bot process
    restores it on the rebuilt state."""
    seed_f, value_f, gauss_f, have_f = _random_state_fields()
    out: dict[str, dict] = {}
    for key, f in _state_random_fields(obj.getClass()):
        r = f.get(obj)
        if r is None:
            continue
        out[key] = {
            "seed": int(value_f.getLong(seed_f.get(r))),
            "gauss": float(gauss_f.getDouble(r)),
            "have": bool(have_f.getBoolean(r)),
        }
    return out


def restore_randoms(obj, captured: dict) -> int:
    """Apply a capture_randoms() map onto obj's Random fields. Returns how many were restored."""
    seed_f, value_f, gauss_f, have_f = _random_state_fields()
    n = 0
    for key, f in _state_random_fields(obj.getClass()):
        state = captured.get(key)
        if state is None:
            continue
        r = f.get(obj)
        if r is None:
            continue
        value_f.setLong(seed_f.get(r), state["seed"])
        gauss_f.setDouble(r, state["gauss"])
        have_f.setBoolean(r, state["have"])
        n += 1
    return n


def serialize(st) -> tuple[bytes, float]:
    """Serialize a state with writeClassAndObject. Returns (blob, ms)."""
    import jpype

    k = get_kryo()
    BAOS = jpype.JClass("java.io.ByteArrayOutputStream")
    Output = jpype.JClass("com.esotericsoftware.kryo.io.Output")
    t0 = time.perf_counter()
    baos = BAOS(1 << 16)
    out = Output(baos)
    k.writeClassAndObject(out, st)
    out.flush()
    blob = bytes(baos.toByteArray())
    return blob, (time.perf_counter() - t0) * 1000.0


def deserialize(blob: bytes) -> tuple[object, float]:
    """Deserialize a writeClassAndObject blob. Returns (state, ms)."""
    import jpype

    k = get_kryo()
    BAIS = jpype.JClass("java.io.ByteArrayInputStream")
    Input = jpype.JClass("com.esotericsoftware.kryo.io.Input")
    t0 = time.perf_counter()
    obj = k.readClassAndObject(Input(BAIS(blob)))
    dt = (time.perf_counter() - t0) * 1000.0
    restore_timer_beans(obj)
    return obj, dt


def serialize_view(st) -> bytes:
    """Serialize a seat view without disturbing it: the ElapsedCpuTimer beans (JDK-internal,
    unread by play) are nulled for the blob and replaced with fresh ones afterwards. The caller
    gets the blob; the live object keeps working timers."""
    null_timer_beans(st)
    try:
        blob, _ = serialize(st)
    finally:
        restore_timer_beans(st)
    return blob
