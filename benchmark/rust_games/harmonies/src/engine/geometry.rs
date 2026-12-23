use crate::cards::AxialCoord;
use crate::types::{BoardSide, HexDir};
use serde::{Deserialize, Serialize};

pub const MAX_HEXES: usize = 25;
pub const SIDE_A_HEXES: usize = 23;
pub const SIDE_B_HEXES: usize = 25;
pub const INVALID_HEX: u8 = 0xFF;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct HexCoord {
    pub col: u8,
    pub row: u8,
}

pub struct SideAGeometry;

impl SideAGeometry {
    pub const HEX_COUNT: usize = SIDE_A_HEXES;

    pub const COORDS: [HexCoord; SIDE_A_HEXES] = [
        HexCoord { col: 0, row: 0 }, // 0
        HexCoord { col: 0, row: 1 }, // 1
        HexCoord { col: 0, row: 2 }, // 2
        HexCoord { col: 0, row: 3 }, // 3
        HexCoord { col: 0, row: 4 }, // 4
        HexCoord { col: 1, row: 0 }, // 5
        HexCoord { col: 1, row: 1 }, // 6
        HexCoord { col: 1, row: 2 }, // 7
        HexCoord { col: 1, row: 3 }, // 8
        HexCoord { col: 2, row: 0 }, // 9
        HexCoord { col: 2, row: 1 }, // 10
        HexCoord { col: 2, row: 2 }, // 11
        HexCoord { col: 2, row: 3 }, // 12
        HexCoord { col: 2, row: 4 }, // 13
        HexCoord { col: 3, row: 0 }, // 14
        HexCoord { col: 3, row: 1 }, // 15
        HexCoord { col: 3, row: 2 }, // 16
        HexCoord { col: 3, row: 3 }, // 17
        HexCoord { col: 4, row: 0 }, // 18
        HexCoord { col: 4, row: 1 }, // 19
        HexCoord { col: 4, row: 2 }, // 20
        HexCoord { col: 4, row: 3 }, // 21
        HexCoord { col: 4, row: 4 }, // 22
    ];

    pub const NEIGHBORS: [[u8; 6]; SIDE_A_HEXES] = [
        [5, 1, INVALID_HEX, INVALID_HEX, INVALID_HEX, INVALID_HEX],
        [6, 2, INVALID_HEX, INVALID_HEX, 0, 5],
        [7, 3, INVALID_HEX, INVALID_HEX, 1, 6],
        [8, 4, INVALID_HEX, INVALID_HEX, 2, 7],
        [INVALID_HEX, INVALID_HEX, INVALID_HEX, INVALID_HEX, 3, 8],
        [10, 6, 1, 0, INVALID_HEX, 9],
        [11, 7, 2, 1, 5, 10],
        [12, 8, 3, 2, 6, 11],
        [13, INVALID_HEX, 4, 3, 7, 12],
        [14, 10, 5, INVALID_HEX, INVALID_HEX, INVALID_HEX],
        [15, 11, 6, 5, 9, 14],
        [16, 12, 7, 6, 10, 15],
        [17, 13, 8, 7, 11, 16],
        [INVALID_HEX, INVALID_HEX, INVALID_HEX, 8, 12, 17],
        [19, 15, 10, 9, INVALID_HEX, 18],
        [20, 16, 11, 10, 14, 19],
        [21, 17, 12, 11, 15, 20],
        [22, INVALID_HEX, 13, 12, 16, 21],
        [INVALID_HEX, 19, 14, INVALID_HEX, INVALID_HEX, INVALID_HEX],
        [INVALID_HEX, 20, 15, 14, 18, INVALID_HEX],
        [INVALID_HEX, 21, 16, 15, 19, INVALID_HEX],
        [INVALID_HEX, 22, 17, 16, 20, INVALID_HEX],
        [INVALID_HEX, INVALID_HEX, INVALID_HEX, 17, 21, INVALID_HEX],
    ];

    pub const NEIGHBOR_MASKS: [u32; SIDE_A_HEXES] = {
        let mut masks = [0u32; SIDE_A_HEXES];
        let mut i = 0;
        while i < SIDE_A_HEXES {
            let mut mask = 0u32;
            let mut d = 0;
            while d < 6 {
                let n = Self::NEIGHBORS[i][d];
                if n != INVALID_HEX {
                    mask |= 1 << n;
                }
                d += 1;
            }
            masks[i] = mask;
            i += 1;
        }
        masks
    };
}

pub struct SideBGeometry;

impl SideBGeometry {
    pub const HEX_COUNT: usize = SIDE_B_HEXES;

    pub const COORDS: [HexCoord; SIDE_B_HEXES] = [
        HexCoord { col: 0, row: 0 },
        HexCoord { col: 0, row: 1 },
        HexCoord { col: 0, row: 2 },
        HexCoord { col: 0, row: 3 },
        HexCoord { col: 1, row: 0 },
        HexCoord { col: 1, row: 1 },
        HexCoord { col: 1, row: 2 },
        HexCoord { col: 2, row: 0 },
        HexCoord { col: 2, row: 1 },
        HexCoord { col: 2, row: 2 },
        HexCoord { col: 2, row: 3 },
        HexCoord { col: 3, row: 0 },
        HexCoord { col: 3, row: 1 },
        HexCoord { col: 3, row: 2 },
        HexCoord { col: 4, row: 0 },
        HexCoord { col: 4, row: 1 },
        HexCoord { col: 4, row: 2 },
        HexCoord { col: 4, row: 3 },
        HexCoord { col: 5, row: 0 },
        HexCoord { col: 5, row: 1 },
        HexCoord { col: 5, row: 2 },
        HexCoord { col: 6, row: 0 },
        HexCoord { col: 6, row: 1 },
        HexCoord { col: 6, row: 2 },
        HexCoord { col: 6, row: 3 },
    ];

    pub const NEIGHBORS: [[u8; 6]; SIDE_B_HEXES] = [
        [4, 1, INVALID_HEX, INVALID_HEX, INVALID_HEX, INVALID_HEX],
        [5, 2, INVALID_HEX, INVALID_HEX, 0, 4],
        [6, 3, INVALID_HEX, INVALID_HEX, 1, 5],
        [INVALID_HEX, INVALID_HEX, INVALID_HEX, INVALID_HEX, 2, 6],
        [8, 5, 1, 0, INVALID_HEX, 7],
        [9, 6, 2, 1, 4, 8],
        [10, INVALID_HEX, 3, 2, 5, 9],
        [11, 8, 4, INVALID_HEX, INVALID_HEX, INVALID_HEX],
        [12, 9, 5, 4, 7, 11],
        [13, 10, 6, 5, 8, 12],
        [INVALID_HEX, INVALID_HEX, INVALID_HEX, 6, 9, 13],
        [15, 12, 8, 7, INVALID_HEX, 14],
        [16, 13, 9, 8, 11, 15],
        [17, INVALID_HEX, 10, 9, 12, 16],
        [18, 15, 11, INVALID_HEX, INVALID_HEX, INVALID_HEX],
        [19, 16, 12, 11, 14, 18],
        [20, 17, 13, 12, 15, 19],
        [INVALID_HEX, INVALID_HEX, INVALID_HEX, 13, 16, 20],
        [22, 19, 15, 14, INVALID_HEX, 21],
        [23, 20, 16, 15, 18, 22],
        [24, INVALID_HEX, 17, 16, 19, 23],
        [INVALID_HEX, 22, 18, INVALID_HEX, INVALID_HEX, INVALID_HEX],
        [INVALID_HEX, 23, 19, 18, 21, INVALID_HEX],
        [INVALID_HEX, 24, 20, 19, 22, INVALID_HEX],
        [INVALID_HEX, INVALID_HEX, INVALID_HEX, 20, 23, INVALID_HEX],
    ];

    pub const NEIGHBOR_MASKS: [u32; SIDE_B_HEXES] = {
        let mut masks = [0u32; SIDE_B_HEXES];
        let mut i = 0;
        while i < SIDE_B_HEXES {
            let mut mask = 0u32;
            let mut d = 0;
            while d < 6 {
                let n = Self::NEIGHBORS[i][d];
                if n != INVALID_HEX {
                    mask |= 1 << n;
                }
                d += 1;
            }
            masks[i] = mask;
            i += 1;
        }
        masks
    };
}

#[inline(always)]
pub fn hex_to_axial(side: BoardSide, hex: u8) -> AxialCoord {
    let h = hex as usize;
    let coord = match side {
        BoardSide::SideA => SideAGeometry::COORDS[h],
        BoardSide::SideB | BoardSide::WideRoute => SideBGeometry::COORDS[h],
    };
    let q = coord.col as i8;
    let r = (coord.row as i8) - (q >> 1);
    AxialCoord::new(q, r)
}

#[inline(always)]
pub fn axial_to_hex(side: BoardSide, q: i8, r: i8) -> u8 {
    let col = q;
    let row = r + (col >> 1);
    if col < 0 || row < 0 {
        return INVALID_HEX;
    }
    match side {
        BoardSide::SideA => match col {
            0 => if row < 5 { row as u8 } else { INVALID_HEX },
            1 => if row < 4 { 5 + row as u8 } else { INVALID_HEX },
            2 => if row < 5 { 9 + row as u8 } else { INVALID_HEX },
            3 => if row < 4 { 14 + row as u8 } else { INVALID_HEX },
            4 => if row < 5 { 18 + row as u8 } else { INVALID_HEX },
            _ => INVALID_HEX,
        },
        BoardSide::SideB | BoardSide::WideRoute => match col {
            0 => if row < 4 { row as u8 } else { INVALID_HEX },
            1 => if row < 3 { 4 + row as u8 } else { INVALID_HEX },
            2 => if row < 4 { 7 + row as u8 } else { INVALID_HEX },
            3 => if row < 3 { 11 + row as u8 } else { INVALID_HEX },
            4 => if row < 4 { 14 + row as u8 } else { INVALID_HEX },
            5 => if row < 3 { 18 + row as u8 } else { INVALID_HEX },
            6 => if row < 4 { 21 + row as u8 } else { INVALID_HEX },
            _ => INVALID_HEX,
        },
    }
}

#[inline(always)]
pub fn get_neighbor(side: BoardSide, hex: u8, dir: HexDir) -> u8 {
    let d = dir as usize;
    let h = hex as usize;
    match side {
        BoardSide::SideA => {
            if h < SIDE_A_HEXES {
                SideAGeometry::NEIGHBORS[h][d]
            } else {
                INVALID_HEX
            }
        }
        BoardSide::SideB | BoardSide::WideRoute => {
            if h < SIDE_B_HEXES {
                SideBGeometry::NEIGHBORS[h][d]
            } else {
                INVALID_HEX
            }
        }
    }
}

#[inline(always)]
pub fn get_neighbor_mask(side: BoardSide, hex: u8) -> u32 {
    let h = hex as usize;
    match side {
        BoardSide::SideA => {
            if h < SIDE_A_HEXES {
                SideAGeometry::NEIGHBOR_MASKS[h]
            } else {
                0
            }
        }
        BoardSide::SideB | BoardSide::WideRoute => {
            if h < SIDE_B_HEXES {
                SideBGeometry::NEIGHBOR_MASKS[h]
            } else {
                0
            }
        }
    }
}

#[inline(always)]
pub fn get_board_hex_count(side: BoardSide) -> usize {
    match side {
        BoardSide::SideA => SIDE_A_HEXES,
        BoardSide::SideB | BoardSide::WideRoute => SIDE_B_HEXES,
    }
}

#[inline(always)]
pub fn get_board_mask(side: BoardSide) -> u32 {
    match side {
        BoardSide::SideA => (1 << SIDE_A_HEXES) - 1,
        BoardSide::SideB | BoardSide::WideRoute => (1 << SIDE_B_HEXES) - 1,
    }
}
