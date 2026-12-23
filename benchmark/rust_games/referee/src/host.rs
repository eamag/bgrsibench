//! One bot side in its own process (`harness/bot_host.py`), driven over the child's stdin/stdout with
//! length-prefixed frames: a 4-byte big-endian length, then the payload (UTF-8 JSON; see main.rs).
//!
//! Three threads per host keep the referee from ever blocking on a bot: a writer (requests), a reader (replies,
//! handed over a channel so the referee can wait with a deadline) and a drain for the host's stderr (the bot's own
//! prints), of which the last few KB are kept for failure reports.

use std::io::{ErrorKind, Read, Write};
use std::os::unix::process::ExitStatusExt;
use std::process::{Child, ChildStderr, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{channel, Receiver, RecvTimeoutError, Sender};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

/// Largest reply accepted from a host (replies are a few hundred bytes).
pub const MAX_REPLY: usize = 1 << 20;
const ERR_RING: usize = 8192;

enum Event {
    Frame(Vec<u8>),
    Closed(String),
}

pub enum CallError {
    /// No reply within the wall-clock limit: the process was killed.
    Killed { elapsed_s: f64 },
    /// The process closed its channel, sent garbage or exited before replying (it has been reaped).
    Died { why: String, code: String, tail: String },
}

pub struct Host {
    child: Child,
    reaped: bool,
    to_host: Option<Sender<Vec<u8>>>,
    from_host: Receiver<Event>,
    err: Arc<Mutex<Vec<u8>>>,
    err_done: Arc<AtomicBool>,
}

fn writer(mut w: ChildStdin, rx: Receiver<Vec<u8>>) {
    for frame in rx {
        let len = (frame.len() as u32).to_be_bytes();
        if w.write_all(&len).and_then(|_| w.write_all(&frame)).and_then(|_| w.flush()).is_err() {
            break;
        }
    }
    // Dropping `w` closes the host's stdin: end of input tells it to exit.
}

fn reader(mut r: ChildStdout, tx: Sender<Event>) {
    loop {
        let mut len = [0u8; 4];
        if let Err(e) = r.read_exact(&mut len) {
            let why = if e.kind() == ErrorKind::UnexpectedEof { "closed its channel".to_string() } else { format!("read error: {e}") };
            let _ = tx.send(Event::Closed(why));
            return;
        }
        let n = u32::from_be_bytes(len) as usize;
        if n > MAX_REPLY {
            let _ = tx.send(Event::Closed(format!("sent an oversized reply ({n} bytes)")));
            return;
        }
        let mut buf = vec![0u8; n];
        if let Err(e) = r.read_exact(&mut buf) {
            let _ = tx.send(Event::Closed(format!("broke off a reply ({e})")));
            return;
        }
        if tx.send(Event::Frame(buf)).is_err() {
            return;
        }
    }
}

fn drain(mut r: ChildStderr, ring: Arc<Mutex<Vec<u8>>>, done: Arc<AtomicBool>) {
    let mut buf = [0u8; 8192];
    loop {
        match r.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => {
                let mut g = ring.lock().unwrap_or_else(|p| p.into_inner());
                g.extend_from_slice(&buf[..n]);
                if g.len() > ERR_RING {
                    let cut = g.len() - ERR_RING;
                    g.drain(..cut);
                }
            }
            Err(e) if e.kind() == ErrorKind::Interrupted => continue,
            Err(_) => break,
        }
    }
    done.store(true, Ordering::SeqCst);
}

impl Host {
    /// Start `cmd` (the host command line) with piped stdin/stdout/stderr. It inherits the referee's environment,
    /// working directory, process group and sandbox.
    pub fn spawn(cmd: &[String]) -> Result<Host, String> {
        let (prog, args) = cmd.split_first().ok_or("empty bot host command")?;
        let mut child = Command::new(prog)
            .args(args)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .map_err(|e| format!("cannot start the bot host {prog:?}: {e}"))?;
        let stdin = child.stdin.take().ok_or("no stdin pipe")?;
        let stdout = child.stdout.take().ok_or("no stdout pipe")?;
        let stderr = child.stderr.take().ok_or("no stderr pipe")?;
        let (tx_req, rx_req) = channel::<Vec<u8>>();
        let (tx_ev, rx_ev) = channel::<Event>();
        let err = Arc::new(Mutex::new(Vec::new()));
        let err_done = Arc::new(AtomicBool::new(false));
        thread::spawn(move || writer(stdin, rx_req));
        thread::spawn(move || reader(stdout, tx_ev));
        let (e2, d2) = (err.clone(), err_done.clone());
        thread::spawn(move || drain(stderr, e2, d2));
        Ok(Host { child, reaped: false, to_host: Some(tx_req), from_host: rx_ev, err, err_done })
    }

    /// Send one request and wait for its reply, at most `limit` (None: no limit). On a timeout the process is
    /// killed; on a closed channel it is reaped. Either way the host is unusable afterwards.
    pub fn call(&mut self, frame: Vec<u8>, limit: Option<Duration>) -> Result<Vec<u8>, CallError> {
        let t0 = Instant::now();
        if let Some(tx) = &self.to_host {
            let _ = tx.send(frame); // a dead writer shows up as a closed channel below
        }
        let ev = match limit {
            Some(d) => match self.from_host.recv_timeout(d) {
                Ok(ev) => ev,
                Err(RecvTimeoutError::Timeout) => {
                    self.kill();
                    return Err(CallError::Killed { elapsed_s: t0.elapsed().as_secs_f64() });
                }
                Err(RecvTimeoutError::Disconnected) => Event::Closed("closed its channel".to_string()),
            },
            None => self.from_host.recv().unwrap_or_else(|_| Event::Closed("closed its channel".to_string())),
        };
        match ev {
            Event::Frame(f) => Ok(f),
            Event::Closed(why) => Err(self.reap(why)),
        }
    }

    /// The host misbehaved (unreadable reply): kill it and report it like a death.
    pub fn discard(&mut self, why: String) -> CallError {
        self.kill();
        let (code, tail) = (self.code_string(), self.tail(1500));
        CallError::Died { why, code, tail }
    }

    fn reap(&mut self, why: String) -> CallError {
        // The channel closed: the process is exiting (or closed the channel itself). Give it a moment, then kill.
        let deadline = Instant::now() + Duration::from_secs(2);
        while Instant::now() < deadline {
            match self.child.try_wait() {
                Ok(Some(_)) => {
                    self.reaped = true;
                    break;
                }
                Ok(None) => thread::sleep(Duration::from_millis(5)),
                Err(_) => break,
            }
        }
        if !self.reaped {
            self.kill();
        }
        // Let the stderr drain pick up the last words (a traceback, a panic message).
        let deadline = Instant::now() + Duration::from_millis(300);
        while !self.err_done.load(Ordering::SeqCst) && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(5));
        }
        CallError::Died { why, code: self.code_string(), tail: self.tail(1500) }
    }

    fn code_string(&mut self) -> String {
        match self.child.try_wait() {
            Ok(Some(st)) => match (st.code(), st.signal()) {
                (Some(c), _) => c.to_string(),
                (None, Some(s)) => format!("-{s}"), // as Python's Popen.returncode
                _ => "?".to_string(),
            },
            _ => "?".to_string(),
        }
    }

    /// The last `n` characters the host wrote to stderr.
    pub fn tail(&self, n: usize) -> String {
        let g = self.err.lock().unwrap_or_else(|p| p.into_inner());
        let s = String::from_utf8_lossy(&g).into_owned();
        let count = s.chars().count();
        if count <= n {
            s
        } else {
            s.chars().skip(count - n).collect()
        }
    }

    /// The process's own user+system CPU seconds so far, or None once it has been reaped.
    pub fn cpu_seconds(&self) -> Option<f64> {
        crate::cpu::cpu_seconds(self.child.id())
    }

    pub fn kill(&mut self) {
        if !self.reaped {
            let _ = self.child.kill();
            let _ = self.child.wait();
            self.reaped = true;
        }
        self.to_host = None;
    }

    /// End of shard: close its input (the host exits on end of input), wait up to `grace`, then kill.
    pub fn shutdown(mut self, grace: Duration) {
        self.to_host = None;
        let deadline = Instant::now() + grace;
        while Instant::now() < deadline {
            match self.child.try_wait() {
                Ok(Some(_)) => {
                    self.reaped = true;
                    return;
                }
                Ok(None) => thread::sleep(Duration::from_millis(5)),
                Err(_) => break,
            }
        }
        self.kill();
    }
}

impl Drop for Host {
    fn drop(&mut self) {
        self.kill();
    }
}
