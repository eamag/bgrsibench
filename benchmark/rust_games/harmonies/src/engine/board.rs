use crate::geometry::{get_board_hex_count, get_board_mask, MAX_HEXES};
use crate::types::{BoardSide, TokenColor};
use serde::{Deserialize, Serialize};

/// Packed 16-bit representation of a single hex stack:
/// - Bits [1:0]   : height (0..=3)
/// - Bits [4:2]   : bottom token color (TokenColor, 0..=6)
/// - Bits [7:5]   : middle token color (TokenColor, 0..=6)
/// - Bits [10:8]  : top token color    (TokenColor, 0..=6)
/// - Bit  [11]    : has_animal_cube (1 bit)
/// - Bits [15:12] : reserved
#[derive(Clone, Copy, PartialEq, Eq, Default, Hash, Serialize, Deserialize)]
#[repr(transparent)]
pub struct HexStack(pub u16);

impl HexStack {
    #[inline(always)]
    pub const fn empty() -> Self {
        Self(0)
    }

    #[inline(always)]
    pub fn height(self) -> u8 {
        (self.0 & 0x03) as u8
    }

    #[inline(always)]
    pub fn has_cube(self) -> bool {
        (self.0 & (1 << 11)) != 0
    }

    #[inline(always)]
    pub fn bottom(self) -> TokenColor {
        match (self.0 >> 2) & 0x07 {
            1 => TokenColor::Blue,
            2 => TokenColor::Grey,
            3 => TokenColor::Brown,
            4 => TokenColor::Green,
            5 => TokenColor::Yellow,
            6 => TokenColor::Red,
            _ => TokenColor::None,
        }
    }

    #[inline(always)]
    pub fn middle(self) -> TokenColor {
        match (self.0 >> 5) & 0x07 {
            1 => TokenColor::Blue,
            2 => TokenColor::Grey,
            3 => TokenColor::Brown,
            4 => TokenColor::Green,
            5 => TokenColor::Yellow,
            6 => TokenColor::Red,
            _ => TokenColor::None,
        }
    }

    #[inline(always)]
    pub fn top(self) -> TokenColor {
        match self.height() {
            1 => self.bottom(),
            2 => self.middle(),
            3 => match (self.0 >> 8) & 0x07 {
                1 => TokenColor::Blue,
                2 => TokenColor::Grey,
                3 => TokenColor::Brown,
                4 => TokenColor::Green,
                5 => TokenColor::Yellow,
                6 => TokenColor::Red,
                _ => TokenColor::None,
            },
            _ => TokenColor::None,
        }
    }

    #[inline(always)]
    pub fn can_place_token(self, token: TokenColor) -> bool {
        if self.has_cube() || self.height() >= 3 || token.is_none() {
            return false;
        }

        let h = self.height();
        if h == 0 {
            // Any token can be placed on an empty hex
            return true;
        }

        let top_color = self.top();

        // Terminal tokens: Green (canopy), Yellow (field), Blue (water), and Red (building)
        // Note: Red on ground (h=1) can accept a 2nd red token to form [Red, Red] building.
        // A height 2 building ([Brown, Red], [Grey, Red], [Red, Red]) is terminal.
        match token {
            TokenColor::None => false,
            TokenColor::Blue => false,   // Water cannot be stacked on any token
            TokenColor::Yellow => false, // Field cannot be stacked on any token
            TokenColor::Green => {
                // Green can only be placed on Brown trunks (h=1 or h=2)
                top_color == TokenColor::Brown
            }
            TokenColor::Brown => {
                // Brown trunk can only be stacked on another Brown trunk if h=1
                h == 1 && top_color == TokenColor::Brown
            }
            TokenColor::Grey => {
                // Grey mountain can only be stacked on Grey (h=1 or h=2)
                top_color == TokenColor::Grey
            }
            TokenColor::Red => {
                // Red can be stacked on height 1 Brown, Grey, or Red to form a building (h=2)
                h == 1 && matches!(top_color, TokenColor::Brown | TokenColor::Grey | TokenColor::Red)
            }
        }
    }

    #[inline(always)]
    pub fn push(self, token: TokenColor) -> Self {
        debug_assert!(self.can_place_token(token));
        let h = self.height();
        let shift = 2 + (h * 3);
        let color_bits = (token as u16) & 0x07;
        let new_val = (self.0 & !(0x07 << shift) & !0x03) | (color_bits << shift) | ((h + 1) as u16);
        Self(new_val)
    }

    #[inline(always)]
    pub fn set_cube(self) -> Self {
        debug_assert!(!self.has_cube());
        Self(self.0 | (1 << 11))
    }
}

impl std::fmt::Debug for HexStack {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "HexStack(h={}, top={:?}, cube={})",
            self.height(),
            self.top(),
            self.has_cube()
        )
    }
}

/// Player board holding 23 or 25 hexes with bitboards for zero-allocation queries.
#[derive(Clone, Copy, PartialEq, Eq, Default, Debug, Serialize, Deserialize)]
pub struct PlayerBoard {
    pub side: BoardSide,
    pub stacks: [HexStack; MAX_HEXES],
    pub occupied_mask: u32,
    pub cube_mask: u32,
    pub top_blue: u32,
    pub top_grey: u32,
    pub top_brown: u32,
    pub top_green: u32,
    pub top_yellow: u32,
    pub top_red: u32,
    pub height_1: u32,
    pub height_2: u32,
    pub height_3: u32,
}

impl PlayerBoard {
    pub fn new(side: BoardSide) -> Self {
        Self {
            side,
            stacks: [HexStack::empty(); MAX_HEXES],
            occupied_mask: 0,
            cube_mask: 0,
            top_blue: 0,
            top_grey: 0,
            top_brown: 0,
            top_green: 0,
            top_yellow: 0,
            top_red: 0,
            height_1: 0,
            height_2: 0,
            height_3: 0,
        }
    }

    #[inline(always)]
    pub fn hex_count(&self) -> usize {
        get_board_hex_count(self.side)
    }

    #[inline(always)]
    pub fn board_mask(&self) -> u32 {
        get_board_mask(self.side)
    }

    #[inline(always)]
    pub fn empty_spaces_count(&self) -> u32 {
        let empty_mask = self.board_mask() & !self.occupied_mask;
        empty_mask.count_ones()
    }

    #[inline(always)]
    pub fn can_place_token(&self, hex: u8, token: TokenColor) -> bool {
        let idx = hex as usize;
        if idx >= self.hex_count() {
            return false;
        }
        self.stacks[idx].can_place_token(token)
    }

    pub fn place_token(&mut self, hex: u8, token: TokenColor) {
        let idx = hex as usize;
        debug_assert!(self.can_place_token(hex, token));

        let bit = 1u32 << idx;
        let old_stack = self.stacks[idx];
        let old_top = old_stack.top();
        let old_h = old_stack.height();

        // Clear previous top bitboard
        match old_top {
            TokenColor::Blue => self.top_blue &= !bit,
            TokenColor::Grey => self.top_grey &= !bit,
            TokenColor::Brown => self.top_brown &= !bit,
            TokenColor::Green => self.top_green &= !bit,
            TokenColor::Yellow => self.top_yellow &= !bit,
            TokenColor::Red => self.top_red &= !bit,
            TokenColor::None => {}
        }

        // Clear previous height bitboard
        match old_h {
            1 => self.height_1 &= !bit,
            2 => self.height_2 &= !bit,
            3 => self.height_3 &= !bit,
            _ => {}
        }

        let new_stack = old_stack.push(token);
        self.stacks[idx] = new_stack;
        let new_h = new_stack.height();

        // Set occupied mask
        self.occupied_mask |= bit;

        // Set new top bitboard
        match token {
            TokenColor::Blue => self.top_blue |= bit,
            TokenColor::Grey => self.top_grey |= bit,
            TokenColor::Brown => self.top_brown |= bit,
            TokenColor::Green => self.top_green |= bit,
            TokenColor::Yellow => self.top_yellow |= bit,
            TokenColor::Red => self.top_red |= bit,
            TokenColor::None => {}
        }

        // Set new height bitboard
        match new_h {
            1 => self.height_1 |= bit,
            2 => self.height_2 |= bit,
            3 => self.height_3 |= bit,
            _ => {}
        }
    }

    /// Recomputes every bitboard from `stacks`. Used after loading a state whose stacks were
    /// edited directly (tutorial positions, saved games).
    pub fn rebuild_masks(&mut self) {
        self.occupied_mask = 0;
        self.cube_mask = 0;
        self.top_blue = 0;
        self.top_grey = 0;
        self.top_brown = 0;
        self.top_green = 0;
        self.top_yellow = 0;
        self.top_red = 0;
        self.height_1 = 0;
        self.height_2 = 0;
        self.height_3 = 0;
        for idx in 0..self.hex_count() {
            let stack = self.stacks[idx];
            let bit = 1u32 << idx;
            if stack.height() == 0 {
                self.stacks[idx] = HexStack::empty();
                continue;
            }
            self.occupied_mask |= bit;
            if stack.has_cube() {
                self.cube_mask |= bit;
            }
            match stack.top() {
                TokenColor::Blue => self.top_blue |= bit,
                TokenColor::Grey => self.top_grey |= bit,
                TokenColor::Brown => self.top_brown |= bit,
                TokenColor::Green => self.top_green |= bit,
                TokenColor::Yellow => self.top_yellow |= bit,
                TokenColor::Red => self.top_red |= bit,
                TokenColor::None => {}
            }
            match stack.height() {
                1 => self.height_1 |= bit,
                2 => self.height_2 |= bit,
                _ => self.height_3 |= bit,
            }
        }
    }

    #[inline(always)]
    pub fn can_place_cube(&self, hex: u8) -> bool {
        let idx = hex as usize;
        if idx >= self.hex_count() {
            return false;
        }
        let stack = self.stacks[idx];
        !stack.has_cube() && stack.height() > 0
    }

    pub fn place_cube(&mut self, hex: u8) {
        let idx = hex as usize;
        debug_assert!(self.can_place_cube(hex));
        self.stacks[idx] = self.stacks[idx].set_cube();
        self.cube_mask |= 1u32 << idx;
    }
}
