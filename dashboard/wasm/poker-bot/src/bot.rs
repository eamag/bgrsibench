//! Port of the bot's bot.py. Names and constants follow the original.

use crate::pk::cards::NH;
use crate::pk::river::Model;
use crate::pk::runtime::{Engine, Hand};
use crate::pk::tree::Act;
use crate::pk::{STRATEGY, TABLES};
use arena_sdk::Rng;
use serde::Deserialize;

const STACK: i32 = 200;
const DMAX: i32 = 10_000;
const WIDTH: usize = 2 * DMAX as usize + 1;

const FOLD: Move = (0, 0);
const CALL: Move = (1, 0);
const RAISE: u8 = 2;

/// Kind (fold, call or check, raise) and the raise's target.
pub type Move = (u8, i32);

#[derive(Deserialize)]
struct LastHand {
    hand_number: i32,
    button: usize,
    delta: [i32; 2],
    showdown: bool,
}

#[derive(Deserialize)]
struct Obs {
    hand_number: i32,
    max_hands: i32,
    button: usize,
    sb: i32,
    bb: i32,
    ante: i32,
    hole_card_ids: Vec<u8>,
    board_ids: Vec<u8>,
    stacks: [i32; 2],
    street_bets: [i32; 2],
    total_commits: [i32; 2],
    pot: i32,
    to_call: i32,
    cum_chips: [i32; 2],
    action_history: Vec<[u32; 3]>,
    last_hand: Option<LastHand>,
}

#[derive(Clone, Copy, PartialEq)]
enum Stat {
    Bet,
    BigBet,
    OpenRaise,
    ThreeBet,
    PfBig,
    PfFold,
    PostFold,
    PostReraise,
}

/// How often an equilibrium-like player (the bot's own self-play) does each thing.
fn base(stat: Stat) -> f64 {
    match stat {
        Stat::Bet => 0.36,
        Stat::BigBet => 0.12,
        Stat::OpenRaise => 0.48,
        Stat::ThreeBet => 0.29,
        Stat::PfBig => 0.028,
        Stat::PfFold => 0.43,
        Stat::PostFold => 0.46,
        Stat::PostReraise => 0.10,
    }
}

/// (times possible, times done) for each habit of the opponent.
#[derive(Default)]
struct OppStats([(u32, u32); 8]);

impl OppStats {
    fn add(&mut self, stat: Stat, hit: bool) {
        let c = &mut self.0[stat as usize];
        c.0 += 1;
        c.1 += u32::from(hit);
    }

    fn n(&self, stat: Stat) -> f64 {
        f64::from(self.0[stat as usize].0)
    }

    fn rate(&self, stat: Stat, prior: f64, strength: f64) -> f64 {
        let (n, k) = self.0[stat as usize];
        (f64::from(k) + prior * strength) / (f64::from(n) + strength)
    }

    /// 0 for an ordinary opponent, rising to 1 when this habit is far from the baseline.
    fn deviation(&self, stat: Stat) -> f64 {
        let base = base(stat);
        let x = self.rate(stat, base, 8.0);
        let scale = base.min(1.0 - base);
        (((x - base).abs() / scale - 0.2) / 0.45).clamp(0.0, 1.0)
    }
}

/// `[h * WIDTH + d + DMAX]`: probability of winning with h hands left and a lead of d chips, assuming
/// typical per-hand swings. A player far enough ahead folds out and wins: the bot always does, the
/// opponent only with `locks`.
fn win_table(max_hands: usize, locks: bool) -> Vec<f64> {
    const OUTCOMES: [(usize, f64); 7] =
        [(1, 0.25), (2, 0.20), (6, 0.25), (15, 0.17), (40, 0.08), (100, 0.03), (200, 0.02)];
    let mut table = vec![0.0; (max_hands + 1) * WIDTH];
    for (i, v) in table[..WIDTH].iter_mut().enumerate() {
        *v = match i.cmp(&(DMAX as usize)) {
            std::cmp::Ordering::Greater => 1.0,
            std::cmp::Ordering::Equal => 0.5,
            std::cmp::Ordering::Less => 0.0,
        };
    }
    for h in 1..=max_hands {
        let (done, rest) = table.split_at_mut(h * WIDTH);
        let prev = &done[(h - 1) * WIDTH..];
        let cost = 1.5 * h as f64;
        for (i, v) in rest[..WIDTH].iter_mut().enumerate() {
            let d = i as f64 - f64::from(DMAX);
            *v = if d > cost + 0.5 {
                1.0
            } else if locks && d < -cost - 0.5 {
                0.0
            } else {
                OUTCOMES
                    .iter()
                    .map(|&(x, p)| {
                        let up = prev.get(i + x).copied().unwrap_or(1.0);
                        let down = if i >= x { prev[i - x] } else { 0.0 };
                        0.5 * p * (up + down)
                    })
                    .sum()
            };
        }
    }
    table
}

/// The hand's betting state before an action.
#[derive(Clone, Copy)]
struct State {
    street: u8,
    to_act: usize,
    to_call: i32,
    pot: i32,
    cap: i32,
    min_to: i32,
    max_sbet: i32,
}

pub enum Choice {
    /// Settled without looking at the hand: the bot is folding out a won match.
    Lock(u32),
    /// Weighted options, to be sampled.
    Mix(Vec<(Move, f64)>),
}

pub struct Bot {
    me: usize,
    rng: Rng,
    engine: Engine,
    stats: OppStats,
    /// Without and with an opponent who folds out a won match.
    tables: [Vec<f64>; 2],
    table_hands: i32,
    /// Chance the opponent folds out a winning lead.
    p_lock: f64,
    opp_could_lock: bool,
    hand_no: Option<i32>,
    hand: Option<Hand>,
    n_done: usize,
    button: usize,
    /// Street and opponent's chips at our last bet or raise, while it awaits an answer.
    pending: Option<(u8, i32)>,
    cum_start: i32,
}

impl Bot {
    pub fn new(me: usize, seed: u64) -> Self {
        Bot {
            me,
            rng: Rng(seed),
            engine: Engine::load(TABLES, STRATEGY).expect("the bot's own tables"),
            stats: OppStats::default(),
            tables: [Vec::new(), Vec::new()],
            table_hands: -1,
            p_lock: 0.4,
            opp_could_lock: false,
            hand_no: None,
            hand: None,
            n_done: 0,
            button: 0,
            pending: None,
            cum_start: 0,
        }
    }

    /// `time_left`: milliseconds the bot may still spend on this decision.
    pub fn act(&mut self, view: &str, legal: &[u32], time_left: &dyn Fn() -> f64) -> u32 {
        if legal.len() == 1 {
            return legal[0];
        }
        let hand_seed = self.rng.next_u64() >> 2;
        match self.choose(view, legal, hand_seed, time_left) {
            Choice::Lock(action) => action,
            Choice::Mix(options) => {
                let action = to_action(self.sample(&options), legal);
                self.commit(view, action);
                action
            }
        }
    }

    /// Remembers our own bet or raise, to learn from the answer to it.
    pub fn commit(&mut self, view: &str, action: u32) {
        let o: Obs = serde_json::from_str(view).expect("a poker observation");
        if action < 2 {
            self.pending = None;
        } else if self.pending.is_none() {
            let street = self.state().street;
            self.pending = Some((street, o.total_commits[1 - self.me]));
        }
    }

    pub fn choose(
        &mut self,
        view: &str,
        legal: &[u32],
        hand_seed: u64,
        time_left: &dyn Fn() -> f64,
    ) -> Choice {
        let o: Obs = serde_json::from_str(view).expect("a poker observation");
        let me = self.me;
        let to_call = o.to_call;

        // Lock the match: if folding out from here still leaves us ahead, do that.
        let committed = o.total_commits[me];
        let give_up = if to_call > 0 { committed } else { 0 };
        if o.cum_chips[me] - give_up - self.future_cost(&o) > 0 {
            return Choice::Lock(u32::from(!(to_call > 0 && legal.contains(&0))));
        }

        self.sync(&o, hand_seed);
        let util = self.utility(&o);
        let u = |x: i32| util[(x.clamp(-STACK, STACK) + STACK) as usize];
        let st = self.state();
        let opp = 1 - me;
        let opp_allin = o.stacks[opp] == 0;
        let last_hand = o.hand_number + 1 >= o.max_hands;
        let lead = o.cum_chips[me];

        if opp_allin && to_call > 0 && st.street < 3 {
            let eq = self.equity(None, 6000);
            let risk = STACK.min(committed + to_call);
            let mut call = eq * u(risk) + (1.0 - eq) * u(-risk) > u(-committed);
            // Against a habitual shover, wait for a real hand while there is time left.
            let s = &self.stats;
            let frequent = st.street == 0
                && s.n(Stat::PfBig) >= 3.0
                && s.rate(Stat::PfBig, 0.05, 4.0) > 0.5;
            if frequent && o.max_hands - o.hand_number > 3 && eq < 0.47 {
                call = false;
            }
            return only(if call { CALL } else { FOLD });
        }
        if last_hand && lead - committed < 0 && st.street < 3 {
            // Folding loses the match: put maximum pressure on.
            let shove = legal.contains(&(st.cap as u32 + 1))
                && (st.street == 0 || lead + o.total_commits[opp] <= 0);
            return only(if shove { (RAISE, st.cap) } else { CALL });
        }
        if st.street == 3 {
            if let Some(options) = self.river(&o, &util, time_left) {
                return Choice::Mix(options);
            }
        }
        Choice::Mix(self.early(&o, &u, &st))
    }

    // ---------------------------------------------------------------- helpers

    fn hand(&self) -> &Hand {
        self.hand.as_ref().expect("a hand in progress")
    }

    fn state(&self) -> State {
        let s = &self.hand().real;
        State {
            street: s.street,
            to_act: s.to_act as usize,
            to_call: s.to_call(),
            pot: s.pot(),
            cap: s.cap(),
            min_to: s.max_sbet() + s.min_raise,
            max_sbet: s.max_sbet(),
        }
    }

    fn equity(&mut self, range: Option<&[f32]>, samples: usize) -> f64 {
        let hand = self.hand.as_mut().expect("a hand in progress");
        let own = hand.ranges[1 - hand.my_pos as usize].clone();
        f64::from(hand.equity(&self.engine, range.unwrap_or(&own), samples))
    }

    /// Chips we lose by folding every hand after this one.
    fn future_cost(&self, o: &Obs) -> i32 {
        (o.hand_number + 1..o.max_hands)
            .map(|k| o.ante + if k as usize % 2 == self.me { o.sb } else { o.bb })
            .sum()
    }

    /// `[x + 200]`: value of finishing this hand having won x chips.
    fn utility(&mut self, o: &Obs) -> Vec<f64> {
        if self.table_hands != o.max_hands {
            self.tables = [false, true].map(|locks| win_table(o.max_hands as usize, locks));
            self.table_hands = o.max_hands;
        }
        let after = (o.max_hands - o.hand_number - 1).max(0) as usize;
        let d = o.cum_chips[self.me];
        let value = |lead: i32| {
            let i = after * WIDTH + (lead + DMAX).clamp(0, 2 * DMAX) as usize;
            (1.0 - self.p_lock) * self.tables[0][i] + self.p_lock * self.tables[1][i]
        };
        let even = value(d);
        // Temper the match value with chip value: opponents do not always respond to the score.
        let slope = ((value(d + 40) - value(d - 40)) / 80.0).max(2e-4);
        (-STACK..=STACK)
            .map(|x| {
                let u = value(d + x) - even;
                if after > 0 {
                    0.75 * u + 0.25 * slope * f64::from(x)
                } else {
                    u
                }
            })
            .collect()
    }

    fn sample(&mut self, options: &[(Move, f64)]) -> Move {
        let total: f64 = options.iter().map(|o| o.1).sum();
        if total <= 0.0 {
            return CALL;
        }
        let best = options.iter().map(|o| o.1).fold(0.0, f64::max);
        let kept: Vec<_> =
            options.iter().filter(|o| o.1 >= 0.07 * total || o.1 == best).collect();
        let unit = (self.rng.next_u64() >> 11) as f64 / (1u64 << 53) as f64;
        let mut r = unit * kept.iter().map(|o| o.1).sum::<f64>();
        for (mv, p) in &kept {
            r -= p;
            if r <= 0.0 {
                return *mv;
            }
        }
        kept[kept.len() - 1].0
    }

    // ---------------------------------------------------------------- opponent tracking

    /// Uses the public summary of finished hands for actions we never saw.
    fn finish_previous(&mut self, o: &Obs) {
        let me = self.me;
        let cum = o.cum_chips[me];
        let last = o.last_hand.as_ref().filter(|lh| Some(lh.hand_number) != self.hand_no);
        if let Some((street, opp_commit)) = self.pending.take() {
            let end = cum - last.map_or(0, |lh| lh.delta[me]);
            let folded = end - self.cum_start == opp_commit;
            self.stats.add(if street == 0 { Stat::PfFold } else { Stat::PostFold }, folded);
            if street > 0 {
                self.stats.add(Stat::PostReraise, false);
            }
        }
        if let Some(lh) = last {
            // The opponent was on the button and we never got to act: they folded preflop.
            if lh.button != me && !lh.showdown && lh.delta[me] == o.sb {
                self.stats.add(Stat::OpenRaise, false);
                self.stats.add(Stat::PfBig, false);
            }
        }
    }

    fn record(&mut self, (kind, to): Move, st: &State) {
        let raised = kind == RAISE;
        let calls = kind == CALL.0 && st.to_call > 0;
        if self.opp_could_lock && st.street == 0 && (raised || calls) {
            self.p_lock = 0.0; // Ahead enough to fold out, yet still playing.
        }
        let frac = if raised { bet_fraction(to, st) } else { 0.0 };
        if let Some((street, _)) = self.pending.take() {
            self.stats.add(if street == 0 { Stat::PfFold } else { Stat::PostFold }, kind == FOLD.0);
            if street > 0 {
                self.stats.add(Stat::PostReraise, raised);
            }
        }
        if st.street == 0 {
            self.stats.add(Stat::PfBig, raised && to >= 40);
            self.stats
                .add(if st.max_sbet <= 2 { Stat::OpenRaise } else { Stat::ThreeBet }, raised);
        } else if st.to_call == 0 {
            self.stats.add(Stat::Bet, raised);
            self.stats.add(Stat::BigBet, raised && frac >= 0.9);
        }
    }

    /// Empirical "top X% of the range" likelihood for an opponent's bet or raise, and its weight.
    fn likelihood(&self, (kind, to): Move, st: &State) -> (f32, Option<Vec<f32>>) {
        if kind != RAISE {
            return (0.0, None);
        }
        let s = &self.stats;
        let jam = f64::from(to) >= 0.9 * f64::from(st.cap) && to >= 60;
        let (x, mut lam);
        if st.street == 0 {
            if to >= 40 {
                x = s.rate(Stat::PfBig, 0.05, 8.0);
                lam = if jam { 0.85 } else { 0.4 };
            } else {
                let stat = if st.max_sbet <= 2 { Stat::OpenRaise } else { Stat::ThreeBet };
                x = s.rate(stat, base(stat), 8.0);
                lam = 0.6 * s.deviation(stat);
            }
        } else if st.to_call == 0 {
            if bet_fraction(to, st) >= 0.9 {
                x = s.rate(Stat::BigBet, 0.2, 8.0);
                // Most players under-bluff their big bets.
                lam = (0.6 * s.deviation(Stat::BigBet)).max(0.15);
            } else {
                x = s.rate(Stat::Bet, base(Stat::Bet), 8.0);
                lam = 0.6 * s.deviation(Stat::Bet);
            }
        } else {
            x = s.rate(Stat::PostReraise, 0.12, 8.0);
            lam = (0.6 * s.deviation(Stat::PostReraise)).max(0.15);
        }
        if jam && st.street > 0 {
            lam = lam.max(0.45);
        }
        let x = x.clamp(0.02, 1.0);
        let like = self
            .percentiles(st.to_act)
            .into_iter()
            .map(|q| {
                let mut like = ((q - (1.0 - x)) / 0.08 + 0.5).clamp(0.0, 1.0);
                if st.street > 0 {
                    like += 0.2 * ((0.3 * x - q) / 0.05 + 0.5).clamp(0.0, 1.0);
                }
                like.clamp(0.03, 1.0) as f32
            })
            .collect();
        (lam as f32, Some(like))
    }

    /// Where each holding stands in the player's range, 0 (worst) to 1.
    fn percentiles(&self, pos: usize) -> Vec<f64> {
        let hand = self.hand();
        let strength = hand.strength(&self.engine);
        let weights = &hand.ranges[pos];
        let mut order: Vec<usize> = (0..NH).collect();
        order.sort_by(|&a, &b| strength[a].total_cmp(&strength[b]));
        let mut q = vec![0.0; NH];
        let mut sum = 0.0;
        for &i in &order {
            let w = f64::from(weights[i]);
            sum += w;
            q[i] = sum - 0.5 * w;
        }
        q.iter_mut().for_each(|v| *v /= sum.max(1e-9));
        q
    }

    fn sync(&mut self, o: &Obs, hand_seed: u64) {
        let me = self.me;
        if self.hand_no != Some(o.hand_number) {
            if self.hand_no.is_some() || o.last_hand.is_some() {
                self.finish_previous(o);
            }
            self.hand_no = Some(o.hand_number);
            self.button = o.button;
            self.cum_start = o.cum_chips[me];
            let my_pos = u8::from(o.button != me);
            let (a, b) = (o.hole_card_ids[0], o.hole_card_ids[1]);
            self.hand = Some(Hand::new(&self.engine, my_pos, a, b, hand_seed));
            self.n_done = 0;
            let opp_cost: i32 = (o.hand_number..o.max_hands)
                .map(|k| if k as usize % 2 == me { o.bb } else { o.sb })
                .sum();
            self.opp_could_lock = -self.cum_start > opp_cost;
        }
        for &[street, seat, action] in &o.action_history[self.n_done..] {
            if street > 0 {
                self.set_board(&o.board_ids[..street as usize + 2]);
            }
            let mv = match action {
                0 => FOLD,
                1 => CALL,
                a => (RAISE, a as i32 - 1),
            };
            let (mut lam, mut like) = (0.0, None);
            if seat as usize != me {
                let st = self.state();
                self.record(mv, &st);
                (lam, like) = self.likelihood(mv, &st);
            }
            let act = match mv {
                FOLD => Act::Fold,
                CALL => Act::Call,
                (_, to) => Act::Raise(to),
            };
            let hand = self.hand.as_mut().expect("a hand in progress");
            hand.observe(&self.engine, act, lam, like.as_deref());
        }
        self.n_done = o.action_history.len();
        if !o.board_ids.is_empty() {
            self.set_board(&o.board_ids);
        }
    }

    fn set_board(&mut self, board: &[u8]) {
        self.hand.as_mut().expect("a hand in progress").set_board(&self.engine, board);
    }

    // ---------------------------------------------------------------- decisions

    fn river(
        &mut self,
        o: &Obs,
        util: &[f64],
        time_left: &dyn Fn() -> f64,
    ) -> Option<Vec<(Move, f64)>> {
        let to_call = o.to_call;
        if to_call > 0 && f64::from(to_call) >= 1.5 * f64::from(o.pot - to_call) {
            // A huge overbet: real opponents value-bet far wider than equilibrium, so do not fold a
            // near-nut hand to it (unless folding is what protects the match).
            let lead = f64::from(o.cum_chips[self.me]);
            if self.strong_against_value() && lead < 1.5 * f64::from(o.max_hands - o.hand_number) {
                return Some(vec![(CALL, 1.0)]);
            }
        }
        let s = &self.stats;
        let n = s.n(Stat::PostFold) + s.n(Stat::Bet);
        let model = Model {
            kappa: (0.65 * n / (n + 18.0)
                * s.deviation(Stat::PostFold).max(s.deviation(Stat::Bet))) as f32,
            fold: s.rate(Stat::PostFold, base(Stat::PostFold), 5.0) as f32,
            bet: s.rate(Stat::Bet, base(Stat::Bet), 6.0) as f32,
            raise: s.rate(Stat::PostReraise, base(Stat::PostReraise), 8.0) as f32,
        };
        let util: Vec<f32> = util.iter().map(|&u| u as f32).collect();
        let budget = time_left().max(8.0) as f32;
        let (options, _) = self.hand().river(&util, &model, budget)?;
        Some(options.into_iter().map(|(a, p)| (code(a), f64::from(p))).collect())
    }

    fn strong_against_value(&mut self) -> bool {
        let opp_pos = usize::from(self.button == self.me);
        let x = self.stats.rate(Stat::BigBet, 0.15, 8.0).max(0.15);
        let w: Vec<f32> = self
            .percentiles(opp_pos)
            .into_iter()
            .zip(&self.hand().ranges[opp_pos])
            .map(|(q, &w)| {
                (f64::from(w) * ((q - (1.0 - x)) / 0.05 + 0.5).clamp(0.02, 1.0)) as f32
            })
            .collect();
        self.equity(Some(&w), 2000) > 0.8
    }

    fn early(&mut self, o: &Obs, u: &dyn Fn(i32) -> f64, st: &State) -> Vec<(Move, f64)> {
        let blueprint = self.hand().blueprint(&self.engine);
        let eq = self.equity(None, 3000);
        let Some(blueprint) = blueprint else {
            return vec![(self.heuristic(eq, o.to_call, st), 1.0)];
        };
        let mut probs = Probs(blueprint.into_iter().map(|(a, p)| (code(a), f64::from(p))).collect());
        let s = &self.stats;
        let (to_call, preflop) = (o.to_call, st.street == 0);
        let committed = o.total_commits[self.me];
        let key = if preflop { Stat::PfFold } else { Stat::PostFold };
        let n_fold = s.n(key);
        let fold_rate = s.rate(key, base(key), 6.0);
        let conf = n_fold / (n_fold + 6.0);
        let mut raises: Vec<Move> = probs.raises();
        raises.retain(|r| r.1 < st.cap);
        raises.sort_unstable();
        let smallest = raises.first().copied();
        let bigger = raises.get(raises.len() / 2).copied();

        let opening = preflop && st.max_sbet <= 2;
        let unbet = opening || to_call == 0;
        // Over-folders: bluff them. Calling stations: value bet only.
        if let (true, Some(smallest), true) = (unbet, smallest, fold_rate > 0.6) {
            let w = conf * ((fold_rate - 0.57) * 2.8).min(0.85);
            probs.shift(FOLD, smallest, w);
            probs.shift(CALL, smallest, w);
        } else if fold_rate < 0.28 && n_fold >= 6.0 {
            let w = conf * ((0.34 - fold_rate) * 4.0).min(0.9);
            let strong = if preflop { 0.62 } else { 0.66 };
            if eq < 0.5 {
                for r in probs.raises() {
                    probs.shift(r, CALL, w);
                }
            } else if let (true, Some(smallest), Some(bigger)) = (eq > strong, smallest, bigger) {
                probs.shift(CALL, bigger, w);
                probs.shift(smallest, bigger, w);
            }
        }

        if to_call > 0 && !opening {
            let new_total = STACK.min(committed + to_call);
            let need = f64::from(to_call) / f64::from(st.pot + to_call);
            // Adapt to opponents who bet far more or far less than usual.
            let stat = if !preflop {
                Stat::Bet
            } else if o.street_bets[self.me] <= 2 {
                Stat::OpenRaise
            } else {
                Stat::ThreeBet
            };
            let prior = base(stat);
            let aggr = s.rate(stat, prior, 8.0);
            let high = (prior * 1.6).min(0.88);
            if aggr > high && eq > need + 0.1 {
                probs.shift(FOLD, CALL, ((aggr - high) * 6.0).min(1.0));
            } else if aggr < prior * 0.5 && eq < need + 0.05 && s.n(stat) >= 8.0 {
                probs.shift(CALL, FOLD, 0.6);
            }
            // Large calls must also make sense for winning the match.
            if new_total >= 50 {
                let e = eq * if st.street == 2 { 1.0 } else { 0.95 };
                let call_value = e * u(new_total) + (1.0 - e) * u(-new_total);
                let swing = (u(new_total) - u(-new_total)).max(1e-6);
                if call_value < u(-committed) - 0.06 * swing {
                    probs.shift(CALL, FOLD, 0.85);
                }
            }
        }

        // Protect a lead or chase a deficit late in the match.
        let remaining = o.max_hands - o.hand_number;
        let lead = o.cum_chips[self.me];
        let safe = if remaining > 12 { 20.0 } else { 0.0 };
        if f64::from(lead) > (0.6 * f64::from(remaining)).max(safe) {
            for r in probs.raises() {
                if r.1 >= 40 && eq < 0.72 {
                    probs.shift(r, CALL, 0.8);
                }
            }
        }
        if remaining <= 6 && lead < -8 * remaining && preflop && eq > 0.53 {
            return vec![(if st.cap > st.max_sbet { (RAISE, st.cap) } else { CALL }, 1.0)];
        }
        probs.0.retain(|o| o.1 > 0.0);
        probs.0
    }

    /// Off the blueprint's tree: play by equity.
    fn heuristic(&mut self, eq: f64, to_call: i32, st: &State) -> Move {
        let size = |frac: f64| {
            let extra = (frac * f64::from(st.pot + to_call)).round_ties_even() as i32;
            (RAISE, st.cap.min(st.min_to.max(st.max_sbet + extra)))
        };
        let can_raise = st.cap > st.max_sbet;
        if to_call == 0 {
            if eq > 0.72 && can_raise {
                return size(0.75);
            }
            if eq > 0.6 && can_raise && self.rng.next_u64() >> 63 == 0 {
                return size(0.5);
            }
            return CALL;
        }
        if eq > 0.85 && can_raise {
            return size(1.0);
        }
        if eq > f64::from(to_call) / f64::from(st.pot + to_call) + 0.1 {
            CALL
        } else {
            FOLD
        }
    }
}

/// The blueprint's options in order, with their probabilities.
struct Probs(Vec<(Move, f64)>);

impl Probs {
    fn raises(&self) -> Vec<Move> {
        self.0.iter().map(|o| o.0).filter(|m| m.0 == RAISE).collect()
    }

    /// Moves a fraction of one option's probability to another.
    fn shift(&mut self, from: Move, to: Move, frac: f64) {
        let Some(source) = self.0.iter_mut().find(|o| o.0 == from) else { return };
        let amount = source.1 * frac;
        if amount <= 0.0 {
            return;
        }
        source.1 -= amount;
        match self.0.iter_mut().find(|o| o.0 == to) {
            Some(target) => target.1 += amount,
            None => self.0.push((to, amount)),
        }
    }
}

fn only(mv: Move) -> Choice {
    Choice::Mix(vec![(mv, 1.0)])
}

fn code(a: Act) -> Move {
    match a {
        Act::Fold => FOLD,
        Act::Call => CALL,
        Act::Raise(to) => (RAISE, to),
    }
}

/// Size of a bet or raise relative to the pot after calling.
fn bet_fraction(to: i32, st: &State) -> f64 {
    f64::from(to - st.max_sbet) / f64::from((st.pot + st.to_call).max(1))
}

pub fn to_action((kind, to): Move, legal: &[u32]) -> u32 {
    match (kind, to) {
        FOLD => u32::from(!legal.contains(&0)),
        CALL => 1,
        _ => {
            let a = to + 1;
            let raises = legal.iter().copied().filter(|&x| x >= 2);
            raises.min_by_key(|&x| (x as i32 - a).abs()).unwrap_or(1)
        }
    }
}
