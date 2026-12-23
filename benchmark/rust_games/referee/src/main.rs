//! `referee`: plays one shard of a match of a Rust game (23 Nov 2026).
//!
//! The referee holds the true game (the same `benchgame::Game` code that `benchpy` wraps) and runs every bot in
//! its own process: one `harness/bot_host.py` per side, started by the referee, so the bots (which may ship
//! native code) never share an address space with the true state or with each other. Per decision the referee
//! sends the seat to move its seat view (`seat_view(seat, seed)` as `engine_state_json`), the legal actions, their
//! names and the move limit; the host rebuilds the observation exactly as the Python referee
//! (`harness/match_worker.py`) does, times `act()` itself and replies with the action and that time.
//!
//! Rules (identical to match_worker): A takes seat 0 on even game indices; a fresh Bot per game (unless
//! `reuse_bots`); a bot's own measured `act()` time over `move_time_s` is a timeout, as is `__init__` over
//! `init_time_s`; crash, illegal action, malformed action_probs and init failure forfeit the game. On top, the referee waits at most
//! `max(2, 10 * limit) + kill_grace` wall-clock seconds for any reply of an untrusted bot: past that it kills the
//! bot's process, forfeits the game to it (timeout) and starts a new process for the rest of the shard. A process
//! that dies during a call forfeits the game (crash) the same way.
//!
//! Output on stdout (read by harness/engine.py), the match_worker line protocol:
//!     c <game_idx> <role> <hard_limit_s>   an untrusted bot call starts (role a|b)
//!     e                                    it returned
//!     {"g": ...}                           one finished game (same JSON record as match_worker)
//!     {"done": true, "restarts": k}        the shard is finished (k bot processes restarted)
//! Referee errors (not a bot's fault) go to stderr with exit code 2. With `--stats` the shard ends with one
//! `referee_stats {...}` line on stderr: per-side decision counts, wall and think seconds, init timings, pipe
//! overhead, and the host's CPU seconds around act calls: `cpu_s` (total), `cpu_mean_s` and
//! `cpu_max_s` (mean and max per measured move). CPU never decides a game: the time limit stays wall clock.
//!
//! Host protocol (frames of a 4-byte big-endian length + payload; a payload is a JSON header, optionally
//! followed by "\n" and a raw body):
//!   host -> referee  {"t":"ready", "check":"ok"|<problem>}          after start-up and the build check below
//!   referee -> host  {"t":"init","g","seat","seed","gseed","reuse","drop","tmpdir"}   build the Bot for game g
//!   host -> referee  {"t":"ok","init_s"} | {"t":"fail","ft","msg","tb","init_s"} | {"t":"fatal","msg"}
//!   referee -> host  {"t":"act","g","p","mt","rs","legal","names"} "\n" <seat view engine_state_json>
//!   host -> referee  {"t":"act","a","dt"} | {"t":"fail","ft","msg","tb"}
//!   end of input: the host exits.
//! `tmpdir`: the host's private temp directory for game g, under `<--tmp-root>/<role>/g<g>`; the
//! host exports it as TMPDIR (and tempfile.tempdir) before building the Bot, and the referee deletes it when
//! the game ends, so no bot state carries across games. `--tmp-root` (given by engine.py): the shard's temp
//! root; the whole root is deleted when the shard ends.
//! `--seeds-stdin` (always): the referee derives no seed of its own. It reads
//! `{"seeds": {"<g>": [engine, view, bot_seat0, bot_seat1, sample]}}` from stdin (never argv or env, which a bot
//! sharing a process or reading /proc could see): per-game seeds that engine.py derives by HMAC from a key no
//! sandboxed process can read, five independent subkeys per game, so no bot's seed reveals the game's chance stream.
//! `--native` (games where bots may load native code) implies `--fresh-process` and `--private-seeds`; with
//! `--private-seeds` the same payload also carries one host command per side (`"hosts": {"a": [..], "b": [..]}`),
//! each under its own sandbox profile.
//! The move and init limits are enforced on the referee's own clock (request sent to reply received, minus
//! `--pipe-allowance-ms`, default 5), not on the time the host reports.
//! `--fresh-process` (games where bots may load native code): each submission gets a new host process for every
//! game, started before its __init__ (not charged to the bot), so no state of a compiled module carries over.
//! The build check (`probe`) is sent right after start, before any bot code is loaded: the referee plays a short
//! random game and sends every engine_state_json; the host replays it with the benchpy installed in .venv, which
//! must produce the same states, so a referee and a benchpy built from different sources never play.

mod host;
mod pyrandom;

use std::fmt::Write as _;
use std::io::{BufRead, BufReader, Write as _};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::time::{Duration, Instant};

use benchgame::{Game, SplitMix64, Turn};
use host::{CallError, Host};
use pyrandom::PyRandom;
use serde_json::Value;

const PROBE_SEED: u64 = 20_261_123;
const PROBE_ACTIONS: usize = 80;

fn hard_limit_s(soft_s: f64) -> f64 {
    f64::max(2.0, 10.0 * soft_s)
}

/// benchpy's seed mixer (rust_games/benchpy/src/lib.rs): a seat view's own generator is seeded with
/// `mix(view_seed, 0x5EA7)`, so the host rebuilds the view with the same generator.
fn mix(a: u64, b: u64) -> u64 {
    SplitMix64(a ^ b.wrapping_mul(0x9E37_79B9_7F4A_7C15)).next_u64()
}

fn js<T: serde::Serialize + ?Sized>(v: &T) -> String {
    serde_json::to_string(v).unwrap_or_else(|_| "null".to_string())
}

// -----------------------------------------------------------------------------------------------------------------
// A bot host's CPU time (macOS): libproc's PROC_PIDTASKINFO on the child pid. pti_total_user and
// pti_total_system are mach time units, NOT nanoseconds (mach_timebase_info reports 125/3 on this machine),
// so the numer/denom ratio converts them to seconds; dividing by 1e9 alone would under-report ~42x. A bot's
// own subprocesses are separate tasks and are not counted; a killed or reaped pid reads as None.
// -----------------------------------------------------------------------------------------------------------------

#[cfg(target_os = "macos")]
mod cpu {
    use std::os::raw::{c_int, c_void};

    /// struct proc_taskinfo (libproc.h); only the layout matters, the first six fields carry the times.
    #[repr(C)]
    #[derive(Default)]
    struct ProcTaskInfo {
        pti_virtual_size: u64,
        pti_resident_size: u64,
        pti_total_user: u64,
        pti_total_system: u64,
        pti_threads_user: u64,
        pti_threads_system: u64,
        pti_policy: i32,
        pti_faults: i32,
        pti_pageins: i32,
        pti_cow_faults: i32,
        pti_messages_sent: i32,
        pti_messages_received: i32,
        pti_syscalls_mach: i32,
        pti_syscalls_unix: i32,
        pti_csw: i32,
        pti_threadnum: i32,
        pti_numrunning: i32,
        pti_priority: i32,
    }

    const PROC_PIDTASKINFO: c_int = 4;

    /// struct mach_timebase_info (mach_timebase.h): the (numer, denom) ratio of one mach time unit to a
    /// nanosecond - 125/3 on this machine, not 1/1, so the conversion below is load-bearing.
    #[repr(C)]
    struct TimebaseInfo {
        numer: u32,
        denom: u32,
    }

    extern "C" {
        fn proc_pidinfo(pid: c_int, flavor: c_int, arg: u64, buffer: *mut c_void, buffersize: c_int) -> c_int;
        fn mach_timebase_info(info: *mut TimebaseInfo) -> c_int;
    }

    fn timebase() -> Option<(u32, u32)> {
        static RATIO: std::sync::OnceLock<Option<(u32, u32)>> = std::sync::OnceLock::new();
        *RATIO.get_or_init(|| {
            let mut tb = TimebaseInfo { numer: 0, denom: 0 };
            if unsafe { mach_timebase_info(&mut tb) } != 0 || tb.denom == 0 {
                None
            } else {
                Some((tb.numer, tb.denom))
            }
        })
    }

    fn seconds(mach_units: u64, numer: u32, denom: u32) -> f64 {
        (mach_units as u128 * numer as u128) as f64 / (denom as f64 * 1e9)
    }

    /// The process's own user+system CPU seconds so far, or None if it cannot be read.
    pub fn cpu_seconds(pid: u32) -> Option<f64> {
        let mut ti = ProcTaskInfo::default();
        let size = std::mem::size_of::<ProcTaskInfo>() as c_int;
        let n = unsafe {
            proc_pidinfo(pid as c_int, PROC_PIDTASKINFO, 0, &mut ti as *mut ProcTaskInfo as *mut c_void, size)
        };
        if n != size {
            return None;
        }
        let (numer, denom) = timebase()?;
        Some(seconds(ti.pti_total_user, numer, denom) + seconds(ti.pti_total_system, numer, denom))
    }
}

#[cfg(not(target_os = "macos"))]
mod cpu {
    /// Non-macOS builds (the referee only runs on macOS in practice): no CPU measurement.
    pub fn cpu_seconds(_pid: u32) -> Option<f64> {
        None
    }
}

// -----------------------------------------------------------------------------------------------------------------
// Arguments
// -----------------------------------------------------------------------------------------------------------------

struct Args {
    game: String,
    rust_name: String,
    config: String,
    specs: [String; 2],
    indices: Vec<i64>,
    limits_json: String,
    move_time_s: f64,
    init_time_s: f64,
    reuse: bool,
    host_cmd: Vec<String>,
    kill_grace_s: f64,
    ready_timeout_s: f64,
    stats: bool,
    /// Native-code games: every game starts a new process for each submission (Rust statics survive re-import).
    fresh_process: bool,
    /// The per-game seeds engine.py derived (HMAC subkeys of the seed key), read from stdin: there is no other
    /// seed source, so no seed is ever a function of a value a bot can see.
    seeds: std::collections::HashMap<i64, [u64; 5]>,
    /// Native-code games: per-side host commands from stdin; limits on the referee's clock.
    native: Option<NativeConfig>,
    pipe_allowance_s: f64,
    /// Rust hosts: the shard's temp root (engine.py creates it, under /var/tmp); per game and
    /// side the referee creates `<root>/<role>/g<g>` (the host's TMPDIR), deletes it after the game and the
    /// whole root when the shard ends.
    tmp_root: Option<std::path::PathBuf>,
}

struct NativeConfig {
    hosts: [Vec<String>; 2],
}

/// Seeds of one game: the true game, the seat views, each seat's bot, the action_probs sampler.
struct GameSeeds {
    engine: u64,
    view: u128,
    bots: [i128; 2],
    sample: i128,
}

/// The stdin payload: per-game seeds always, host commands for private-seed games. One read, before any bot exists.
fn read_stdin_config(private: bool) -> Result<(std::collections::HashMap<i64, [u64; 5]>, Option<NativeConfig>), String> {
    let mut text = String::new();
    std::io::Read::read_to_string(&mut std::io::stdin(), &mut text).map_err(|e| format!("stdin: {e}"))?;
    let v: Value = serde_json::from_str(&text).map_err(|e| format!("--seeds-stdin: stdin is not JSON: {e}"))?;
    let mut seeds = std::collections::HashMap::new();
    for (g, arr) in v.get("seeds").and_then(Value::as_object).ok_or("--seeds-stdin: no seeds")? {
        let g: i64 = g.parse().map_err(|_| format!("--seeds-stdin: bad game index {g:?}"))?;
        let xs: Vec<u64> = arr.as_array().map(|a| a.iter().filter_map(Value::as_u64).collect()).unwrap_or_default();
        let xs: [u64; 5] = xs.try_into().map_err(|_| format!("--seeds-stdin: game {g} needs 5 seeds"))?;
        seeds.insert(g, xs);
    }
    if seeds.is_empty() {
        return Err("--seeds-stdin: no seeds".into());
    }
    if !private {
        return Ok((seeds, None));
    }
    let host = |r: &str| -> Result<Vec<String>, String> {
        let h: Vec<String> = v.get("hosts").and_then(|h| h.get(r)).and_then(Value::as_array)
            .map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect()).unwrap_or_default();
        if h.is_empty() { Err(format!("--private-seeds: no host command for {r}")) } else { Ok(h) }
    };
    Ok((seeds, Some(NativeConfig { hosts: [host("a")?, host("b")?] })))
}

fn truthy(v: Option<&Value>) -> bool {
    match v {
        None | Some(Value::Null) => false,
        Some(Value::Bool(b)) => *b,
        Some(Value::Number(n)) => n.as_f64().map(|x| x != 0.0).unwrap_or(false),
        Some(Value::String(s)) => !s.is_empty(),
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
    }
}

fn parse_args() -> Result<Args, String> {
    let argv: Vec<String> = std::env::args().skip(1).collect();
    let mut kv = std::collections::HashMap::new();
    let mut flags = std::collections::HashSet::new();
    let mut i = 0;
    while i < argv.len() {
        let k = argv[i].strip_prefix("--").ok_or_else(|| format!("unexpected argument {:?}", argv[i]))?;
        if k == "stats" || k == "fresh-process" || k == "native" || k == "private-seeds" || k == "seeds-stdin" {
            flags.insert(k.to_string());
            i += 1;
            continue;
        }
        let v = argv.get(i + 1).ok_or_else(|| format!("--{k} needs a value"))?;
        kv.insert(k.to_string(), v.clone());
        i += 2;
    }
    let get = |k: &str| kv.get(k).cloned().ok_or_else(|| format!("missing --{k}"));
    let limits: Value = serde_json::from_str(&get("limits")?).map_err(|e| format!("--limits: {e}"))?;
    let num = |k: &str, d: f64| -> Result<f64, String> {
        match limits.get(k) {
            None | Some(Value::Null) => Ok(d),
            Some(v) => v
                .as_f64()
                .or_else(|| v.as_str().and_then(|s| s.trim().parse().ok()))
                .ok_or_else(|| format!("limits.{k} is not a number: {v}")),
        }
    };
    let indices: Vec<i64> = serde_json::from_str(&get("indices")?).map_err(|e| format!("--indices: {e}"))?;
    let host_cmd: Vec<String> = serde_json::from_str(&get("host")?).map_err(|e| format!("--host: {e}"))?;
    if host_cmd.is_empty() {
        return Err("--host is empty".into());
    }
    let fnum = |k: &str, d: f64| -> Result<f64, String> {
        kv.get(k).map(|s| s.parse::<f64>().map_err(|e| format!("--{k}: {e}"))).unwrap_or(Ok(d))
    };
    let private = flags.contains("native") || flags.contains("private-seeds");
    if !flags.contains("seeds-stdin") && !private {
        return Err("missing --seeds-stdin: the referee derives no seed of its own (engine.py sends them)".into());
    }
    let (seeds, native) = read_stdin_config(private)?;
    Ok(Args {
        game: get("game")?,
        rust_name: get("rust-name")?,
        config: kv.get("config").cloned().unwrap_or_default(),
        specs: [get("a")?, get("b")?],
        indices,
        limits_json: get("limits")?,
        move_time_s: num("move_time_s", 0.2)?,
        init_time_s: num("init_time_s", 5.0)?,
        reuse: truthy(limits.get("reuse_bots")),
        host_cmd,
        kill_grace_s: fnum("kill-grace", 2.0)?,
        ready_timeout_s: fnum("ready-timeout", 150.0)?,
        stats: flags.contains("stats"),
        fresh_process: flags.contains("fresh-process") || flags.contains("native"),
        seeds,
        native,
        pipe_allowance_s: fnum("pipe-allowance-ms", 5.0)? / 1000.0,
        tmp_root: kv.get("tmp-root").map(std::path::PathBuf::from),
    })
}

// -----------------------------------------------------------------------------------------------------------------
// The true game: benchpy's state wrapper, reproduced (explicit chance nodes resolved after every action with the
// same generator), so the referee's game is the game the Python referee would play.
// -----------------------------------------------------------------------------------------------------------------

struct Table<G: Game> {
    g: G,
    rng: SplitMix64,
}

impl<G: Game> Table<G> {
    fn new(seed: u64, config: &str) -> Result<Self, String> {
        let g = G::new_game(seed, config)?;
        let mut t = Table { g, rng: SplitMix64(mix(seed, 0xC0FF_EE00)) };
        t.resolve_chance();
        Ok(t)
    }

    fn resolve_chance(&mut self) {
        while self.g.turn() == Turn::Chance {
            let outcomes = self.g.chance_outcomes();
            if outcomes.is_empty() {
                break;
            }
            let total: f64 = outcomes.iter().map(|o| o.1).sum();
            let mut x = (self.rng.next_u64() >> 11) as f64 / (1u64 << 53) as f64 * total;
            let mut pick = outcomes[outcomes.len() - 1].0;
            for (a, p) in &outcomes {
                if x < *p {
                    pick = *a;
                    break;
                }
                x -= p;
            }
            if self.g.apply_action(pick).is_err() {
                break;
            }
        }
    }

    fn apply(&mut self, a: u32) -> Result<(), String> {
        self.g.apply_action(a)?;
        self.resolve_chance();
        Ok(())
    }

    fn state_json(&self) -> Result<String, String> {
        self.g.engine_state_json().ok_or_else(|| format!("{} has no engine_state_json", G::NAME))
    }
}

trait RefTable: Sized {
    const NAME: &'static str;
    fn create(seed: u64, config: &str) -> Result<Self, String>;
    fn probe(config: &str) -> Result<Vec<u8>, String>;
    fn turn(&self) -> Result<Option<usize>, String>;
    fn actions(&self) -> Result<(Vec<u32>, Vec<String>), String>;
    fn view(&self, seat: usize, seed: u64) -> Result<String, String>;
    fn apply_action(&mut self, action: u32) -> Result<(), String>;
    fn result(&self) -> Result<([f64; 2], [f64; 2]), String>;
    fn table_result(&self) -> Option<Value> { None }
}

impl<G: Game> RefTable for Table<G> {
    const NAME: &'static str = G::NAME;
    fn create(seed: u64, config: &str) -> Result<Self, String> {
        let t = Self::new(seed, config)?;
        if t.g.num_players() != 2 { return Err(format!("{} has {} players; the referee plays two", G::NAME, t.g.num_players())); }
        Ok(t)
    }
    fn probe(config: &str) -> Result<Vec<u8>, String> {
        let mut t = Self::new(PROBE_SEED, config)?;
        let mut rng = SplitMix64(PROBE_SEED ^ 0x0BAD_5EED);
        let mut states = vec![t.state_json()?];
        let mut actions = Vec::new();
        let mut legal = Vec::new();
        while actions.len() < PROBE_ACTIONS && !t.g.is_terminal() {
            legal.clear(); t.g.legal_actions(&mut legal);
            if legal.is_empty() { break; }
            let a = legal[rng.below(legal.len() as u64) as usize];
            t.apply(a)?; actions.push(a); states.push(t.state_json()?);
        }
        let mut s = format!("{{\"t\":\"probe\",\"seed\":{PROBE_SEED},\"config\":{},\"actions\":{}}}", js(config), js(&actions));
        for st in &states { s.push('\n'); s.push_str(st); }
        Ok(s.into_bytes())
    }
    fn turn(&self) -> Result<Option<usize>, String> { match self.g.turn() {
        Turn::Terminal => Ok(None), Turn::Seat(s) => Ok(Some(s)), Turn::Chance => Err(format!("{}: unresolved chance node", G::NAME)),
    }}
    fn actions(&self) -> Result<(Vec<u32>, Vec<String>), String> {
        let mut legal = Vec::new(); self.g.legal_actions(&mut legal);
        let names = legal.iter().map(|&a| self.g.action_name(a)).collect(); Ok((legal, names))
    }
    fn view(&self, seat: usize, seed: u64) -> Result<String, String> {
        self.g.seat_view(seat, seed).engine_state_json().ok_or_else(|| format!("{} has no engine_state_json", G::NAME))
    }
    fn apply_action(&mut self, action: u32) -> Result<(), String> { self.apply(action) }
    fn result(&self) -> Result<([f64; 2], [f64; 2]), String> {
        let r = self.g.returns(); Ok(([r[0], r[1]], [self.g.score_margin(0), self.g.score_margin(1)]))
    }
    fn table_result(&self) -> Option<Value> {
        self.g.table_result().map(|(winners, vp)| serde_json::json!({ "winners": winners, "vp": vp }))
    }
}

struct DuneTable { child: Child, input: Option<ChildStdin>, output: BufReader<ChildStdout>, state: Value }
impl DuneTable {
    fn request(&mut self, req: Value) -> Result<(), String> {
        let input = self.input.as_mut().ok_or("dune bridge stdin closed")?;
        writeln!(input, "{}", req).and_then(|_| input.flush()).map_err(|e| format!("dune bridge write: {e}"))?;
        let mut line = String::new();
        if self.output.read_line(&mut line).map_err(|e| format!("dune bridge read: {e}"))? == 0 { return Err("dune bridge exited without reply".into()); }
        let state: Value = serde_json::from_str(&line).map_err(|e| format!("dune bridge invalid JSON: {e}"))?;
        if let Some(error) = state.get("error") { return Err(format!("dune bridge: {error}")); }
        self.state = state;
        Ok(())
    }
}
impl Drop for DuneTable {
    fn drop(&mut self) { self.input.take(); let _ = self.child.kill(); let _ = self.child.wait(); }
}
impl RefTable for DuneTable {
    const NAME: &'static str = "dune_imperium";
    fn create(seed: u64, config: &str) -> Result<Self, String> {
        if !std::path::Path::new(config).is_absolute() { return Err("dune bridge --config must be an absolute path".into()); }
        let mut child = Command::new("node").arg(config).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().map_err(|e| format!("start dune bridge: {e}"))?;
        let input = child.stdin.take();
        let output = BufReader::new(child.stdout.take().ok_or("dune bridge stdout unavailable")?);
        let mut t = Self { child, input, output, state: Value::Null };
        t.request(serde_json::json!({"new": seed as u32}))?; Ok(t)
    }
    fn probe(_: &str) -> Result<Vec<u8>, String> { Ok(br#"{"t":"observation_probe","game":"dune_imperium"}"#.to_vec()) }
    fn turn(&self) -> Result<Option<usize>, String> {
        match self.state.get("terminal").and_then(Value::as_bool) {
            Some(true) => Ok(None), Some(false) => self.state.get("seat").and_then(Value::as_u64).filter(|s| *s < 2).map(|s| Some(s as usize)).ok_or_else(|| "dune bridge invalid seat".into()),
            None => Err("dune bridge missing terminal".into()),
        }
    }
    fn actions(&self) -> Result<(Vec<u32>, Vec<String>), String> {
        let actions = self.state.get("actions").and_then(Value::as_array).ok_or("dune bridge missing actions")?;
        let mut ids = Vec::new(); let mut names = Vec::new();
        for a in actions {
            let id = a.get("id").and_then(Value::as_u64).filter(|x| *x <= u32::MAX as u64).ok_or("dune bridge invalid action id")? as u32;
            if ids.contains(&id) { return Err("dune bridge duplicate action id".into()); }
            ids.push(id); names.push(a.get("actionString").and_then(Value::as_str).ok_or("dune bridge missing actionString")?.to_string());
        }
        Ok((ids, names))
    }
    fn view(&self, _: usize, _: u64) -> Result<String, String> {
        let v = self.state.get("observation").filter(|v| v.is_object()).ok_or("dune bridge missing observation")?; Ok(js(v))
    }
    fn apply_action(&mut self, action: u32) -> Result<(), String> { self.request(serde_json::json!({"action": action})) }
    fn result(&self) -> Result<([f64; 2], [f64; 2]), String> {
        let pair = |key: &str| -> Result<[f64; 2], String> {
            let a = self.state.get(key).and_then(Value::as_array).filter(|a| a.len() == 2).ok_or_else(|| format!("dune bridge invalid {key}"))?;
            Ok([a[0].as_f64().ok_or_else(|| format!("dune bridge invalid {key}"))?, a[1].as_f64().ok_or_else(|| format!("dune bridge invalid {key}"))?])
        };
        let r = pair("returns")?; let s = pair("scores")?; Ok((r, [s[0] - s[1], s[1] - s[0]]))
    }
    fn table_result(&self) -> Option<Value> { self.state.get("table_result").cloned() }
}

// -----------------------------------------------------------------------------------------------------------------
// Records (the match_worker JSON shapes, keys in the same order)
// -----------------------------------------------------------------------------------------------------------------

struct Fail {
    ftype: String,
    details: String,
    traceback: String,
}

impl Fail {
    fn new(ftype: &str, details: String) -> Fail {
        Fail { ftype: ftype.to_string(), details, traceback: String::new() }
    }

    /// A failure the host reported: {"ft", "msg", "tb"}.
    fn from_reply(v: &Value, init: bool) -> Fail {
        let s = |k: &str| v.get(k).and_then(Value::as_str).unwrap_or("").to_string();
        let ft = match s("ft").as_str() {
            t @ ("timeout" | "crash" | "illegal_action" | "malformed_action_probs") => t.to_string(),
            _ => "crash".to_string(),
        };
        let msg = s("msg");
        Fail { ftype: ft, details: if init { format!("Init failure: {msg}") } else { msg }, traceback: s("tb") }
    }

    fn json(&self, g: i64, seat: usize, spec: &str) -> String {
        format!(
            "{{\"game_idx\": {g}, \"player\": {seat}, \"spec\": {}, \"failure_type\": {}, \"details\": {}, \"traceback\": {}}}",
            js(spec),
            js(&self.ftype),
            js(&self.details),
            js(&self.traceback)
        )
    }
}

fn f(x: f64) -> String {
    js(&x)
}

// -----------------------------------------------------------------------------------------------------------------
// The shard
// -----------------------------------------------------------------------------------------------------------------

struct Side {
    role: &'static str,
    spec: String,
    trusted: bool,
    host: Option<Host>,
    /// reuse_bots: the seat whose kept Bot must be dropped before the next game (it failed).
    drop_seat: Option<usize>,
}

enum Reply {
    Ok(Value),
    /// The call ended without a usable reply; the host is gone. The failure is charged to that side.
    Lost(Fail),
}

#[derive(Default)]
struct Stats {
    decisions: [u64; 2],
    wall_s: [f64; 2],
    think_s: [f64; 2],
    build_s: f64,
    inits: [u64; 2],
    init_wall_s: [f64; 2],
    max_overhead_s: [f64; 2],
    /// Untrusted decisions by pipe overhead (referee wall minus the host's act time), upper bounds in OVERHEAD_MS.
    overhead_hist: [u64; 9],
    /// The host's user+system CPU seconds around act calls (None reads, e.g. a killed host, skip
    /// the move), the moves that produced a sample, and the largest per-move sample.
    cpu_s: [f64; 2],
    cpu_moves: [u64; 2],
    cpu_max_s: [f64; 2],
}

const OVERHEAD_MS: [f64; 8] = [0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0];

/// The two hosts' private temp directories for one game (`<tmp-root>/<role>/g<g>`): created before the inits,
/// deleted on every exit path of `play` (forfeit, crash, error), so nothing a bot wrote carries to the next game.
struct GameTmp {
    dirs: [Option<std::path::PathBuf>; 2],
}

impl GameTmp {
    fn new(a: &Args, g: i64) -> Result<GameTmp, String> {
        let dirs = match &a.tmp_root {
            Some(root) => {
                let mut ds: [Option<std::path::PathBuf>; 2] = [None, None];
                for (k, role) in ["a", "b"].iter().enumerate() {
                    let d = root.join(role).join(format!("g{g}"));
                    std::fs::create_dir_all(&d)
                        .map_err(|e| format!("cannot create the bot temp dir {}: {e}", d.display()))?;
                    ds[k] = Some(d);
                }
                ds
            }
            None => [None, None],
        };
        Ok(GameTmp { dirs })
    }

    /// Side k's directory, as a JSON value for the init frame ("null" when no temp root is given).
    fn dir_json(&self, k: usize) -> String {
        js(&self.dirs[k].as_ref().map(|p| p.display().to_string()))
    }
}

impl Drop for GameTmp {
    fn drop(&mut self) {
        for d in self.dirs.iter().flatten() {
            let _ = std::fs::remove_dir_all(d);
        }
    }
}

/// The shard's temp root: removed when the referee exits, on success or error.
struct TmpRoot(std::path::PathBuf);

impl Drop for TmpRoot {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

struct Shard<'a, G: RefTable> {
    a: &'a Args,
    sides: [Side; 2],
    restarts: u64,
    actions: Vec<u32>,
    stats: Stats,
    _g: std::marker::PhantomData<G>,
}

fn out_line(s: &str) -> Result<(), String> {
    let mut o = std::io::stdout().lock();
    o.write_all(s.as_bytes())
        .and_then(|_| o.write_all(b"\n"))
        .and_then(|_| o.flush())
        .map_err(|e| format!("stdout closed: {e}"))
}

impl<'a, G: RefTable> Shard<'a, G> {
    fn new(a: &'a Args) -> Self {
        let side = |k: usize| Side {
            role: if k == 0 { "a" } else { "b" },
            spec: a.specs[k].clone(),
            trusted: a.specs[k].starts_with("baseline:"),
            host: None,
            drop_seat: None,
        };
        Shard { a, sides: [side(0), side(1)], restarts: 0, actions: Vec::new(), stats: Stats::default(), _g: std::marker::PhantomData }
    }

    fn host_cmd(&self, k: usize) -> Vec<String> {
        let mut cmd = match &self.a.native {
            Some(n) => n.hosts[k].clone(),
            None => self.a.host_cmd.clone(),
        };
        cmd.extend([
            "--game".to_string(),
            self.a.game.clone(),
            "--spec".to_string(),
            self.sides[k].spec.clone(),
            "--role".to_string(),
            self.sides[k].role.to_string(),
            "--limits".to_string(),
            self.a.limits_json.clone(),
        ]);
        cmd
    }

    /// The build check: a short random game; every state as engine_state_json (first line: the actions).
    fn probe_frame(&self) -> Result<Vec<u8>, String> {
        G::probe(&self.a.config)
    }

    /// Start the missing hosts and wait until each is ready (a failure here is a referee failure: no bot code has
    /// run in the host yet).
    fn ensure_hosts(&mut self) -> Result<(), String> {
        let missing: Vec<usize> = (0..2).filter(|&k| self.sides[k].host.is_none()).collect();
        if missing.is_empty() {
            return Ok(());
        }
        let probe = self.probe_frame()?;
        let mut started = Vec::new();
        for &k in &missing {
            started.push((k, Host::spawn(&self.host_cmd(k))?));
        }
        let limit = Some(Duration::from_secs_f64(self.a.ready_timeout_s));
        for (k, mut h) in started {
            let what = format!("bot host for {} ({})", self.sides[k].role, self.sides[k].spec);
            let reply = match h.call(probe.clone(), limit) {
                Ok(r) => r,
                Err(CallError::Killed { elapsed_s }) => {
                    return Err(format!("{what} not ready after {elapsed_s:.0}s"));
                }
                Err(CallError::Died { why, code, tail }) => {
                    return Err(format!("{what} failed to start: {why} (exit code {code}). Stderr tail: {tail}"));
                }
            };
            let v: Value = serde_json::from_slice(&reply).map_err(|e| format!("{what}: unreadable ready message: {e}"))?;
            if v.get("t").and_then(Value::as_str) != Some("ready") {
                return Err(format!("{what}: expected a ready message, got {v}"));
            }
            match v.get("check").and_then(Value::as_str) {
                Some("ok") => {}
                other => {
                    return Err(format!(
                        "{what}: the referee and the installed benchpy disagree about {} ({}); rebuild both from \
                         the same sources (rust_games/build.sh, rust_games/referee/build.sh)",
                        G::NAME,
                        other.unwrap_or("no check result")
                    ))
                }
            }
            self.sides[k].host = Some(h);
        }
        Ok(())
    }

    /// One request to side k's host, between the match_worker markers for untrusted bots, with the referee's
    /// wall-clock kill limit. A lost untrusted host is charged to its side; a lost baseline host is a referee error.
    fn call(&mut self, k: usize, g: i64, soft_s: f64, frame: Vec<u8>, is_init: bool) -> Result<(Reply, f64), String> {
        let trusted = self.sides[k].trusted;
        let role = self.sides[k].role;
        let hard = hard_limit_s(soft_s);
        if !trusted {
            out_line(&format!("c {g} {role} {hard:.3}"))?;
        }
        let limit = if trusted { None } else { Some(Duration::from_secs_f64(hard + self.a.kill_grace_s)) };
        let t0 = Instant::now();
        let host = self.sides[k].host.as_mut().ok_or("internal: no host")?;
        let r = host.call(frame, limit);
        let wall = t0.elapsed().as_secs_f64();
        let r = match r {
            Ok(bytes) => match serde_json::from_slice::<Value>(&bytes) {
                Ok(v) => match v.get("t").and_then(Value::as_str) {
                    Some("fatal") if trusted => {
                        let msg = v.get("msg").and_then(Value::as_str).unwrap_or("");
                        let tb = v.get("tb").and_then(Value::as_str).unwrap_or("");
                        return Err(format!("baseline {} failed: {msg}\n{tb}", self.sides[k].spec));
                    }
                    Some("ok" | "fail" | "act") => Ok(v),
                    _ => Err(host.discard(format!("sent an unexpected reply {}", truncate(&v.to_string(), 200)))),
                },
                Err(e) => Err(host.discard(format!("sent an unreadable reply ({e})"))),
            },
            Err(e) => Err(e),
        };
        if !trusted {
            out_line("e")?;
        }
        match r {
            Ok(v) => Ok((Reply::Ok(v), wall)),
            Err(e) => {
                self.sides[k].host = None;
                self.restarts += 1;
                let fail = match e {
                    CallError::Killed { elapsed_s } => Fail::new(
                        "timeout",
                        format!("bot call ran {elapsed_s:.1}s (hard limit {hard:.1}s); bot process killed"),
                    ),
                    CallError::Died { why, code, tail } => {
                        if trusted {
                            return Err(format!(
                                "baseline {} process {why} (exit code {code}). Stderr tail: {tail}",
                                self.sides[k].spec
                            ));
                        }
                        let what = if is_init { "during a bot call (init)" } else { "during a bot call" };
                        Fail::new("crash", format!("bot process died {what}: {why} (exit code {code}). Stderr tail: {tail}"))
                    }
                };
                Ok((Reply::Lost(fail), wall))
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn emit(&self, g: i64, seat_of: [usize; 2], rets: [f64; 2], margins: [f64; 2], sa: f64, n: u64,
            fails: [Vec<String>; 2], init_s: [f64; 2], table_result: Option<&Value>) -> Result<(), String> {
        let mut rec = format!(
            "{{\"g\": {g}, \"ra\": {}, \"rb\": {}, \"ma\": {}, \"sa\": {}, \"n\": {n}, \"fa\": [{}], \"fb\": [{}], \"init_s\": [{}, {}]",
            f(rets[seat_of[0]]),
            f(rets[seat_of[1]]),
            f(margins[seat_of[0]]),
            f(sa),
            fails[0].join(", "),
            fails[1].join(", "),
            f(init_s[0]),
            f(init_s[1])
        );
        let _ = write!(rec, ", \"actions\": {:?}", self.actions);
        if let Some(result) = table_result {
            let _ = write!(rec, ", \"table_result\": {result}");
        }
        rec.push('}');
        out_line(&rec)
    }

    /// Side k loses game g (the Rust adapter's forfeit: returns +1/-1, margins +100/-100).
    fn forfeit(&mut self, g: i64, seat_of: [usize; 2], k: usize, fail: Fail, n: u64, init_s: [f64; 2]) -> Result<(), String> {
        let loser = seat_of[k];
        let mut rets = [1.0; 2];
        let mut margins = [100.0; 2];
        rets[loser] = -1.0;
        margins[loser] = -100.0;
        let mut fails: [Vec<String>; 2] = [Vec::new(), Vec::new()];
        fails[k].push(fail.json(g, loser, &self.sides[k].spec));
        if self.a.reuse {
            self.sides[k].drop_seat = Some(loser);
        }
        self.emit(g, seat_of, rets, margins, if k == 0 { 0.0 } else { 1.0 }, n, fails, init_s, None)
    }

    fn seeds(&self, g: i64) -> Result<GameSeeds, String> {
        let s = self.a.seeds.get(&g).ok_or_else(|| format!("--seeds-stdin: no seeds for game {g}"))?;
        Ok(GameSeeds {
            engine: s[0],
            view: s[1] as u128,
            bots: [s[2] as i128, s[3] as i128],
            sample: s[4] as i128,
        })
    }

    fn play(&mut self, g: i64) -> Result<(), String> {
        self.actions.clear();
        let sd = self.seeds(g)?;
        let native = self.a.native.is_some();
        let allow_ms = self.a.pipe_allowance_s * 1000.0;
        let seat_of: [usize; 2] = if g % 2 == 0 { [0, 1] } else { [1, 0] };
        let mut init_s = [0.0f64; 2];
        let mut init_fail: [Option<Fail>; 2] = [None, None];
        // Each host gets a fresh, private temp dir for this game (deleted when `play` returns).
        let game_tmp = GameTmp::new(self.a, g)?;

        // Native-code games: a new process for each submission every game, so nothing a compiled module keeps in
        // its statics carries over (baselines are trusted and keep theirs; reuse_bots asks for carry-over).
        if self.a.fresh_process && !self.a.reuse {
            for side in self.sides.iter_mut().filter(|s| !s.trusted) {
                if let Some(h) = side.host.take() {
                    h.shutdown(Duration::from_secs(2));
                }
            }
        }

        // Bots, A then B (as match_worker builds them); a kill or death during __init__ ends the game at once.
        for k in 0..2 {
            self.ensure_hosts()?;
            let seat = seat_of[k];
            let seed = sd.bots[seat];
            let drop = self.sides[k].drop_seat.take();
            let frame = format!(
                "{{\"t\":\"init\",\"g\":{g},\"seat\":{seat},\"seed\":{seed},\"gseed\":{},\"reuse\":{},\"drop\":{},\"tmpdir\":{}}}",
                sd.sample,
                self.a.reuse,
                drop.map(|s| s.to_string()).unwrap_or_else(|| "null".into()),
                game_tmp.dir_json(k)
            );
            let (reply, wall) = self.call(k, g, self.a.init_time_s, frame.into_bytes(), true)?;
            self.stats.inits[k] += 1;
            self.stats.init_wall_s[k] += wall;
            match reply {
                Reply::Lost(fail) => return self.forfeit(g, seat_of, k, fail, 0, init_s),
                Reply::Ok(v) => {
                    init_s[k] = v.get("init_s").and_then(Value::as_f64).unwrap_or(0.0);
                    match v.get("t").and_then(Value::as_str) {
                        Some("ok") if native && !self.sides[k].trusted && wall - self.a.pipe_allowance_s > self.a.init_time_s => {
                            init_fail[k] = Some(Fail::new("timeout", format!(
                                "Init failure: Bot __init__ took {wall:.2}s by the referee's clock (limit {:?}s + {allow_ms:.0} ms pipe allowance)",
                                self.a.init_time_s)));
                        }
                        Some("ok") => {}
                        Some("fail") => init_fail[k] = Some(Fail::from_reply(&v, true)),
                        _ => init_fail[k] = Some(Fail::new("crash", "Init failure: unexpected reply from the bot process".into())),
                    }
                }
            }
        }
        for k in 0..2 {
            if let Some(fail) = init_fail[k].take() {
                return self.forfeit(g, seat_of, k, fail, 0, init_s);
            }
        }

        // The game.
        let mut t = G::create(sd.engine, &self.a.config)?;
        let mut view_rng = PyRandom::new(sd.view);
        let mt = self.a.move_time_s;
        let mt_js = f(mt);
        let mut n: u64 = 0;
        loop {
            let seat = match t.turn()? { Some(s) if s < 2 => s, Some(s) => return Err(format!("{}: invalid seat {s}", G::NAME)), None => break };
            let k = if seat == seat_of[0] { 0 } else { 1 };
            let tb = Instant::now();
            let (legal, names) = t.actions()?;
            if legal.is_empty() { return Err(format!("Non-terminal {} state has no legal actions for seat {seat}", self.a.game)); }
            let vseed = view_rng.getrandbits64();
            let state = t.view(seat, vseed)?;
            let mut frame = String::with_capacity(state.len() + 64 * names.len() + 128);
            let _ = write!(
                frame,
                "{{\"t\":\"act\",\"g\":{g},\"p\":{seat},\"mt\":{mt_js},\"rs\":{},\"legal\":{},\"names\":{}}}\n",
                mix(vseed, 0x5EA7),
                js(&legal),
                js(&names)
            );
            frame.push_str(&state);
            self.stats.build_s += tb.elapsed().as_secs_f64();

            let cpu0 = self.sides[k].host.as_ref().and_then(|h| h.cpu_seconds());
            let (reply, wall) = self.call(k, g, mt, frame.into_bytes(), false)?;
            if let (Some(c0), Some(c1)) = (cpu0, self.sides[k].host.as_ref().and_then(|h| h.cpu_seconds())) {
                // Only a call that produced a reply counts: a killed or died host reads as None afterwards.
                let d = (c1 - c0).max(0.0);
                self.stats.cpu_s[k] += d;
                self.stats.cpu_moves[k] += 1;
                self.stats.cpu_max_s[k] = self.stats.cpu_max_s[k].max(d);
            }
            let v = match reply {
                Reply::Lost(fail) => return self.forfeit(g, seat_of, k, fail, n, init_s),
                Reply::Ok(v) => v,
            };
            match v.get("t").and_then(Value::as_str) {
                Some("act") => {}
                Some("fail") => return self.forfeit(g, seat_of, k, Fail::from_reply(&v, false), n, init_s),
                _ => {
                    let fail = Fail::new("crash", "unexpected reply from the bot process".into());
                    return self.forfeit(g, seat_of, k, fail, n, init_s);
                }
            }
            let dt = v.get("dt").and_then(Value::as_f64).unwrap_or(0.0);
            self.stats.decisions[k] += 1;
            self.stats.wall_s[k] += wall;
            self.stats.think_s[k] += dt;
            self.stats.max_overhead_s[k] = self.stats.max_overhead_s[k].max(wall - dt);
            if !self.sides[k].trusted {
                let ms = (wall - dt) * 1000.0;
                let b = OVERHEAD_MS.iter().position(|&x| ms <= x).unwrap_or(OVERHEAD_MS.len());
                self.stats.overhead_hist[b] += 1;
            }
            // Native-code games: the referee's own clock (the host's report could be forged by native code).
            if native && !self.sides[k].trusted && wall - self.a.pipe_allowance_s > mt {
                let fail = Fail::new("timeout", format!(
                    "Decision took {wall:.4}s by the referee's clock (limit {mt:?}s + {allow_ms:.0} ms pipe allowance)"));
                return self.forfeit(g, seat_of, k, fail, n, init_s);
            }
            // The host checks both already (same messages as match_worker); the referee does not trust it.
            if !self.sides[k].trusted && dt > mt {
                let fail = Fail::new("timeout", format!("Decision time {dt:.4}s exceeded limit {mt:?}s"));
                return self.forfeit(g, seat_of, k, fail, n, init_s);
            }
            let action = match v.get("a").and_then(Value::as_u64).filter(|&a| a <= u32::MAX as u64) {
                Some(a) if legal.contains(&(a as u32)) => a as u32,
                _ => {
                    let shown: Vec<u32> = legal.iter().copied().take(50).collect();
                    let fail = Fail::new(
                        "illegal_action",
                        format!("Action {} is not legal (legal: {})", v.get("a").map(|x| x.to_string()).unwrap_or_default(), js(&shown)),
                    );
                    return self.forfeit(g, seat_of, k, fail, n, init_s);
                }
            };
            t.apply_action(action).map_err(|e| format!("{}: engine refused legal action {action}: {e}", G::NAME))?;
            self.actions.push(action);
            n += 1;
        }

        let (rets, margins) = t.result()?;
        let outcome = if rets[0] > rets[1] {
            [1.0, 0.0]
        } else if rets[1] > rets[0] {
            [0.0, 1.0]
        } else {
            [0.5, 0.5]
        };
        self.emit(g, seat_of, rets, margins, outcome[seat_of[0]], n,
                  [Vec::new(), Vec::new()], init_s, t.table_result().as_ref())
    }

    fn run(&mut self) -> Result<(), String> {
        let started = Instant::now();
        self.ensure_hosts()?;
        let a = self.a;
        for &g in &a.indices {
            self.play(g)?;
        }
        for side in self.sides.iter_mut() {
            if let Some(h) = side.host.take() {
                h.shutdown(Duration::from_secs(2));
            }
        }
        out_line(&format!("{{\"done\": true, \"restarts\": {}}}", self.restarts))?;
        if self.a.stats {
            let s = &self.stats;
            let cpu_mean = |k: usize| if s.cpu_moves[k] > 0 { s.cpu_s[k] / s.cpu_moves[k] as f64 } else { 0.0 };
            eprintln!(
                "referee_stats {{\"games\": {}, \"elapsed_s\": {:.4}, \"decisions\": [{}, {}], \"wall_s\": [{:.6}, {:.6}], \
                 \"think_s\": [{:.6}, {:.6}], \"cpu_s\": [{:.6}, {:.6}], \"cpu_mean_s\": [{:.6}, {:.6}], \
                 \"cpu_max_s\": [{:.6}, {:.6}], \"cpu_moves\": [{}, {}], \"build_s\": {:.6}, \"inits\": [{}, {}], \
                 \"init_wall_s\": [{:.6}, {:.6}], \"max_overhead_s\": [{:.6}, {:.6}], \
                 \"overhead_ms_le\": {{\"bounds\": {}, \"counts\": {}}}, \"restarts\": {}}}",
                self.a.indices.len(),
                started.elapsed().as_secs_f64(),
                s.decisions[0],
                s.decisions[1],
                s.wall_s[0],
                s.wall_s[1],
                s.think_s[0],
                s.think_s[1],
                s.cpu_s[0],
                s.cpu_s[1],
                cpu_mean(0),
                cpu_mean(1),
                s.cpu_max_s[0],
                s.cpu_max_s[1],
                s.cpu_moves[0],
                s.cpu_moves[1],
                s.build_s,
                s.inits[0],
                s.inits[1],
                s.init_wall_s[0],
                s.init_wall_s[1],
                s.max_overhead_s[0],
                s.max_overhead_s[1],
                js(&OVERHEAD_MS.to_vec()),
                js(&s.overhead_hist.to_vec()),
                self.restarts
            );
        }
        Ok(())
    }
}

fn truncate(s: &str, n: usize) -> String {
    s.chars().take(n).collect()
}

/// Consumes the shared registry (`benchgame::each_rust_game!`, benchgame/src/registry.rs) — the same single
/// list benchpy expands, so every Rust game is registered in exactly one place. The Python class name and
/// the optional class macro in each item are benchpy-only and are matched and ignored here.
macro_rules! referee_games {
    ($($name:literal => $pyname:ident : $ty:ty $(=> $class:ident)?),* $(,)?) => {
        fn dispatch(a: &Args) -> Result<(), String> {
            match a.rust_name.as_str() {
                $( $name => Shard::<Table<$ty>>::new(a).run(), )*
                "dune_imperium" => Shard::<DuneTable>::new(a).run(),
                other => Err(format!(
                    "unknown Rust game {other:?} (the referee has {:?}; register it in benchgame's each_rust_game!)",
                    [$($name),*]
                )),
            }
        }
    };
}

benchgame::each_rust_game!(referee_games);

fn main() {
    let code = match parse_args() {
        Ok(a) => {
            let guard = a.tmp_root.clone().map(TmpRoot);   // the temp root is removed on success and error alike
            let r = dispatch(&a);
            drop(guard);
            match r {
                Ok(()) => 0,
                Err(e) => {
                    eprintln!("referee: {e}");
                    2
                }
            }
        }
        Err(e) => {
            eprintln!("referee: {e}");
            2
        }
    };
    std::process::exit(code);
}
