use serde::{Deserialize, Serialize};

#[repr(u8)]
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Default, Serialize, Deserialize)]
pub enum TokenColor {
    #[default]
    None = 0,
    Blue = 1,   // Water / River
    Grey = 2,   // Mountain
    Brown = 3,  // Tree Trunk / Soil
    Green = 4,  // Tree Canopy / Foliage
    Yellow = 5, // Field
    Red = 6,    // Building
}

impl TokenColor {
    #[inline(always)]
    pub fn is_none(self) -> bool {
        matches!(self, TokenColor::None)
    }

    #[inline(always)]
    pub fn is_some(self) -> bool {
        !self.is_none()
    }
}

#[repr(u8)]
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Default, Serialize, Deserialize)]
pub enum BoardSide {
    #[default]
    SideA = 0,     // River scoring (longest winding river)
    SideB = 1,     // Island scoring (isolated zones)
    WideRoute = 2, // Side B geometry with river scoring
}

#[repr(u8)]
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum HexDir {
    East = 0,
    NorthEast = 1,
    NorthWest = 2,
    West = 3,
    SouthWest = 4,
    SouthEast = 5,
}

impl HexDir {
    pub const ALL: [HexDir; 6] = [
        HexDir::East,
        HexDir::NorthEast,
        HexDir::NorthWest,
        HexDir::West,
        HexDir::SouthWest,
        HexDir::SouthEast,
    ];

    #[inline(always)]
    pub fn rotate_cw(self, steps: u8) -> Self {
        let idx = (self as u8 + steps) % 6;
        match idx {
            0 => HexDir::East,
            1 => HexDir::NorthEast,
            2 => HexDir::NorthWest,
            3 => HexDir::West,
            4 => HexDir::SouthWest,
            _ => HexDir::SouthEast,
        }
    }
}
