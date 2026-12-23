//! Static tables derived once from the engine's own rules: how many tokens a stack still needs to become a
//! given (top colour, height), and every placement of every animal card's habitat on a board.

use std::collections::HashMap;
use std::sync::OnceLock;

use harmonies::board::{HexStack, PlayerBoard};
use harmonies::cards::{AxialCoord, BASE_CARDS};
use harmonies::geometry::{axial_to_hex, get_board_hex_count, hex_to_axial, INVALID_HEX, MAX_HEXES};
use harmonies::rules::ORIENTATIONS;
use harmonies::types::{BoardSide, TokenColor};

/// Every (top colour, height) a legal stack can have; the index is a "kind".
pub const KINDS: [(TokenColor, u8); N_KINDS] = [
    (TokenColor::Blue, 1),
    (TokenColor::Grey, 1),
    (TokenColor::Grey, 2),
    (TokenColor::Grey, 3),
    (TokenColor::Brown, 1),
    (TokenColor::Brown, 2),
    (TokenColor::Green, 1),
    (TokenColor::Green, 2),
    (TokenColor::Green, 3),
    (TokenColor::Yellow, 1),
    (TokenColor::Red, 1),
    (TokenColor::Red, 2),
];
pub const N_KINDS: usize = 12;

pub const COLORS: [TokenColor; 6] = [
    TokenColor::Blue,
    TokenColor::Grey,
    TokenColor::Brown,
    TokenColor::Green,
    TokenColor::Yellow,
    TokenColor::Red,
];

pub fn kind_of(color: TokenColor, height: u8) -> Option<usize> {
    KINDS.iter().position(|&(c, h)| c == color && h == height)
}

/// "Cannot be reached" for one space. Sums of up to 4 entries stay below 0x400, so any sum >= IMP is impossible.
pub const IMP: u16 = 0x100;
/// Entries per hex in a [`MissTable`]: kinds 0..12 for an ordinary habitat space, 16..28 for the cube space.
pub const ROW: usize = 32;
pub const DEST: usize = 16;
/// Index of an always-zero entry (pads habitats of fewer than 4 spaces).
pub const SENTINEL: u16 = (MAX_HEXES * ROW) as u16;
pub const TABLE_LEN: usize = (MAX_HEXES + 1) * ROW;

/// The stack value without the cube bit and without stale colour bits above its height.
#[inline(always)]
pub fn stack_code(st: HexStack) -> usize {
    const HMASK: [u16; 4] = [0, 0x1F, 0xFF, 0x7FF];
    (st.0 & HMASK[(st.0 & 3) as usize]) as usize
}

/// Fewest tokens (by the engine's `can_place_token`/`push`) that turn `st` into each kind; u8::MAX if never.
fn miss_row(st: HexStack) -> [u8; N_KINDS] {
    fn dfs(st: HexStack, depth: u8, best: &mut [u8; N_KINDS]) {
        if st.height() > 0 {
            if let Some(k) = kind_of(st.top(), st.height()) {
                best[k] = best[k].min(depth);
            }
        }
        for c in COLORS {
            if st.can_place_token(c) {
                dfs(st.push(c), depth + 1, best);
            }
        }
    }
    let mut best = [u8::MAX; N_KINDS];
    dfs(st, 0, &mut best);
    best
}

pub struct StackTables {
    /// stack_code -> row pair index
    class_of: Vec<u16>,
    /// [no cube, cube] rows of ROW entries each
    rows: Vec<[[u16; ROW]; 2]>,
}

pub fn stack_tables() -> &'static StackTables {
    static T: OnceLock<StackTables> = OnceLock::new();
    T.get_or_init(|| {
        let mut class_of = vec![0u16; 1 << 11];
        let mut rows: Vec<[[u16; ROW]; 2]> = Vec::new();
        let mut seen: HashMap<[u8; N_KINDS], u16> = HashMap::new();
        for code in 0..(1usize << 11) {
            let st = HexStack(code as u16);
            if stack_code(st) != code {
                continue; // filled below from the canonical code
            }
            let m = miss_row(st);
            let id = *seen.entry(m).or_insert_with(|| {
                let mut free = [IMP; ROW];
                let mut cubed = [IMP; ROW];
                for k in 0..N_KINDS {
                    let v = if m[k] == u8::MAX { IMP } else { m[k] as u16 };
                    free[k] = v;
                    free[DEST + k] = v;
                    // A space holding a cube still counts for a habitat as it is, but takes no more tokens and
                    // cannot take the new cube.
                    cubed[k] = if v == 0 { 0 } else { IMP };
                }
                rows.push([free, cubed]);
                (rows.len() - 1) as u16
            });
            class_of[code] = id;
        }
        for code in 0..(1usize << 11) {
            let c = stack_code(HexStack(code as u16));
            class_of[code] = class_of[c];
        }
        StackTables { class_of, rows }
    })
}

/// Tokens each space of one board still needs per kind (see [`ROW`]); built in ~40 ns.
#[derive(Clone)]
pub struct MissTable(pub [u16; TABLE_LEN]);

impl MissTable {
    pub fn new(board: &PlayerBoard) -> Self {
        let st = stack_tables();
        let mut t = MissTable([0u16; TABLE_LEN]);
        let n = board.hex_count();
        for h in 0..n {
            let s = board.stacks[h];
            let row = &st.rows[st.class_of[stack_code(s)] as usize][s.has_cube() as usize];
            t.0[h * ROW..(h + 1) * ROW].copy_from_slice(row);
        }
        for h in n..MAX_HEXES {
            t.0[h * ROW..(h + 1) * ROW].fill(IMP);
        }
        t
    }

    /// Tokens missing at entry `idx` (0..=3, or >= IMP).
    #[inline(always)]
    pub fn at(&self, idx: u16) -> u16 {
        self.0[idx as usize]
    }
}

/// One way to lay a card's habitat on the board: cube space `anchor`, rotation `orient`, and the table index of
/// each habitat space (`hex * ROW + [DEST if cube space] + kind`; the cube space first; SENTINEL pads to 4).
#[derive(Clone, Copy, Debug)]
pub struct Place {
    pub idx: [u16; 4],
    pub anchor: u8,
    pub orient: u8,
    pub n: u8,
}

impl Place {
    /// (hex, kind, is cube space) of habitat space i < n.
    #[inline]
    pub fn space(&self, i: usize) -> (u8, usize, bool) {
        let x = self.idx[i] as usize;
        ((x / ROW) as u8, x % DEST, x % ROW >= DEST)
    }
}

/// The placements of one card that share a cube space (same `dest` entry), as a range of `SideTables::places`.
#[derive(Clone, Copy, Debug)]
pub struct Group {
    pub dest: u16,
    pub anchor: u8,
    pub start: u32,
    pub end: u32,
}

pub struct SideTables {
    pub places: Vec<Place>,
    /// card id -> range in `places` (index 0 unused)
    pub range: [(u32, u32); 33],
    pub groups: Vec<Group>,
    /// card id -> range in `groups`
    pub grange: [(u32, u32); 33],
}

impl SideTables {
    #[inline(always)]
    pub fn card(&self, card_id: u8) -> &[Place] {
        let (a, b) = self.range[(card_id as usize).min(32)];
        &self.places[a as usize..b as usize]
    }

    #[inline(always)]
    pub fn card_groups(&self, card_id: u8) -> &[Group] {
        let (a, b) = self.grange[(card_id as usize).min(32)];
        &self.groups[a as usize..b as usize]
    }
}

fn build_side(side: BoardSide) -> SideTables {
    let n_hex = get_board_hex_count(side) as u8;
    let mut places = Vec::new();
    let mut range = [(0u32, 0u32); 33];
    for card in BASE_CARDS.iter() {
        let start = places.len() as u32;
        let mut seen: Vec<(u8, [u16; 4])> = Vec::new();
        for anchor in 0..n_hex {
            let dest = hex_to_axial(side, anchor);
            'orient: for o in 0..ORIENTATIONS {
                let mut idx = [SENTINEL; 4];
                let mut has_dest = false;
                for (i, req) in card.pattern.iter().enumerate() {
                    let off: AxialCoord = req.offset.orient(o);
                    let hex = axial_to_hex(side, dest.q + off.q, dest.r + off.r);
                    if hex == INVALID_HEX {
                        continue 'orient;
                    }
                    let Some(k) = kind_of(req.color, req.height) else { continue 'orient };
                    let is_dest = hex == anchor;
                    has_dest |= is_dest;
                    idx[i] = (hex as usize * ROW + if is_dest { DEST } else { 0 } + k) as u16;
                }
                assert!(has_dest, "card {} has no space at its cube offset", card.id);
                let d = (0..card.pattern.len()).find(|&i| idx[i] as usize / ROW == anchor as usize).unwrap();
                idx.swap(0, d);
                let mut key = idx;
                key.sort_unstable();
                if seen.contains(&(anchor, key)) {
                    continue; // a rotation that lands on the same spaces with the same requirements
                }
                seen.push((anchor, key));
                places.push(Place { idx, anchor, orient: o, n: card.pattern.len() as u8 });
            }
        }
        range[card.id as usize] = (start, places.len() as u32);
    }
    assert!(places.iter().all(|p| p.idx.iter().all(|&i| (i as usize) < TABLE_LEN)));
    let mut groups: Vec<Group> = Vec::new();
    let mut grange = [(0u32, 0u32); 33];
    for id in 1..=32usize {
        let (a, b) = range[id];
        let start = groups.len() as u32;
        for i in a..b {
            let p = &places[i as usize];
            let extend = groups.len() as u32 > start && groups.last().map(|g| g.anchor) == Some(p.anchor);
            if extend {
                groups.last_mut().unwrap().end = i + 1;
            } else {
                groups.push(Group { dest: p.idx[0], anchor: p.anchor, start: i, end: i + 1 });
            }
        }
        grange[id] = (start, groups.len() as u32);
    }
    SideTables { places, range, groups, grange }
}

pub fn side_tables(side: BoardSide) -> &'static SideTables {
    static A: OnceLock<SideTables> = OnceLock::new();
    static B: OnceLock<SideTables> = OnceLock::new();
    match side {
        BoardSide::SideA => A.get_or_init(|| build_side(BoardSide::SideA)),
        BoardSide::SideB | BoardSide::WideRoute => B.get_or_init(|| build_side(BoardSide::SideB)),
    }
}

/// Result of scanning every placement of one card on one board.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Scan {
    /// Cube spaces with a complete habitat right now (bit per hex).
    pub ready: u32,
    /// Complete placements (anchor x rotation).
    pub n_ready: u16,
    /// Fewest tokens missing over the incomplete but possible placements (IMP if none).
    pub next_min: u16,
    pub n_next: u16,
}

impl Scan {
    /// Fewest tokens missing over all placements (0 = a cube can go now); None if no placement is possible.
    #[inline]
    pub fn min_missing(&self) -> Option<u16> {
        if self.n_ready > 0 {
            Some(0)
        } else if self.next_min < IMP {
            Some(self.next_min)
        } else {
            None
        }
    }

    #[inline]
    pub fn at_min(&self) -> u16 {
        if self.n_ready > 0 {
            self.n_ready
        } else {
            self.n_next
        }
    }

    #[inline]
    pub fn next_missing(&self) -> Option<u16> {
        (self.next_min < IMP).then_some(self.next_min)
    }
}

/// Every placement of card `card_id` on the board of `t`. Cube spaces that can never take this card's cube (wrong
/// stack or a cube already there) are skipped with one lookup for all their rotations.
#[inline]
pub fn scan(t: &MissTable, tabs: &SideTables, card_id: u8) -> Scan {
    let t = &t.0;
    let mut ready = 0u32;
    let mut n_ready = 0u16;
    let mut next_min = IMP;
    let mut n_next = 0u16;
    for g in tabs.card_groups(card_id) {
        // SAFETY: every idx is < TABLE_LEN (asserted when the tables are built).
        let d = unsafe { *t.get_unchecked(g.dest as usize) };
        if d >= IMP {
            continue;
        }
        for p in &tabs.places[g.start as usize..g.end as usize] {
            let s = d + unsafe {
                *t.get_unchecked(p.idx[1] as usize)
                    + *t.get_unchecked(p.idx[2] as usize)
                    + *t.get_unchecked(p.idx[3] as usize)
            };
            if s == 0 {
                ready |= 1 << g.anchor;
                n_ready += 1;
            } else if s < next_min {
                next_min = s;
                n_next = 1;
            } else if s == next_min {
                n_next += 1;
            }
        }
    }
    if next_min >= IMP {
        n_next = 0;
        next_min = IMP;
    }
    Scan { ready, n_ready, next_min, n_next }
}
