use crate::types::TokenColor;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct AxialCoord {
    pub q: i8,
    pub r: i8,
}

impl AxialCoord {
    pub const fn new(q: i8, r: i8) -> Self {
        Self { q, r }
    }

    /// Rotate 60 degrees clockwise around (0, 0) in axial coordinates.
    /// In cube coordinates (q, r, s): (q, r, s) -> (-s, -q, -r) = (q + r, -q).
    pub const fn rotate_60_cw(self) -> Self {
        Self {
            q: self.q + self.r,
            r: -self.q,
        }
    }

    pub fn rotate(self, steps: u8) -> Self {
        let mut cur = self;
        for _ in 0..(steps % 6) {
            cur = cur.rotate_60_cw();
        }
        cur
    }

    /// Mirror image across the q axis: cube (x, y, z) -> (x, z, y).
    pub const fn mirror(self) -> Self {
        Self {
            q: self.q,
            r: -self.q - self.r,
        }
    }

    /// One of the 12 orientations of a habitat: 0..6 are rotations, 6..12 the mirrored ones.
    pub fn orient(self, orientation: u8) -> Self {
        if orientation >= 6 {
            self.mirror().rotate(orientation - 6)
        } else {
            self.rotate(orientation)
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct PatternHex {
    pub offset: AxialCoord, // Relative to cube destination (0, 0)
    pub color: TokenColor,
    pub height: u8,         // 1, 2, or 3
    pub is_cube_dest: bool,
}

#[derive(Clone, Copy, Debug, Serialize)]
pub struct AnimalCard {
    pub id: u8,
    pub name: &'static str,
    pub cubes: u8,
    pub points_track: &'static [u16],
    pub pattern: &'static [PatternHex],
}

/// The 32 animal cards of the base game, in the order of the official digital edition
/// (BoardGameArena material ids 1..=32). Patterns are axial offsets from the cube space on a
/// flat-top grid; `height` is the full height of the stack and `color` its top token.
pub static BASE_CARDS: [AnimalCard; 32] = [
    AnimalCard {
        id: 1,
        name: "Alligator",
        cubes: 3,
        points_track: &[4, 9, 15],
        pattern: &[
            PatternHex { offset: AxialCoord::new(2, 0), color: TokenColor::Green, height: 3, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Blue, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Blue, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 2,
        name: "Stingray",
        cubes: 3,
        points_track: &[4, 10, 16],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Grey, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Grey, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Blue, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 3,
        name: "Fish",
        cubes: 4,
        points_track: &[3, 6, 10, 16],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Grey, height: 3, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Blue, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 4,
        name: "Otter",
        cubes: 3,
        points_track: &[5, 10, 16],
        pattern: &[
            PatternHex { offset: AxialCoord::new(2, 0), color: TokenColor::Green, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Green, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Blue, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 5,
        name: "Frog",
        cubes: 5,
        points_track: &[2, 4, 6, 10, 15],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Green, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Blue, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 6,
        name: "Duck",
        cubes: 4,
        points_track: &[2, 4, 8, 13],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Red, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Blue, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 7,
        name: "Flamingo",
        cubes: 3,
        points_track: &[4, 10, 16],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Blue, height: 1, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 8,
        name: "Gecko",
        cubes: 3,
        points_track: &[5, 10, 16],
        pattern: &[
            PatternHex { offset: AxialCoord::new(2, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Red, height: 2, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 9,
        name: "Shrew",
        cubes: 3,
        points_track: &[5, 10, 17],
        pattern: &[
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Red, height: 2, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(-1, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 10,
        name: "Peacock",
        cubes: 3,
        points_track: &[5, 10, 17],
        pattern: &[
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Blue, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Red, height: 2, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(-1, 0), color: TokenColor::Blue, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 11,
        name: "Squirrel",
        cubes: 3,
        points_track: &[4, 9, 15],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Green, height: 3, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Red, height: 2, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 12,
        name: "Hedgehog",
        cubes: 2,
        points_track: &[5, 12],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Green, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Red, height: 2, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Green, height: 2, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 13,
        name: "Bee",
        cubes: 2,
        points_track: &[8, 18],
        pattern: &[
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Green, height: 2, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(-1, 1), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(-1, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 14,
        name: "Bear",
        cubes: 2,
        points_track: &[5, 11],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Grey, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Green, height: 1, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Grey, height: 2, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 15,
        name: "Rabbit",
        cubes: 3,
        points_track: &[5, 10, 17],
        pattern: &[
            PatternHex { offset: AxialCoord::new(2, 0), color: TokenColor::Red, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Green, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Green, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 16,
        name: "Macaw",
        cubes: 3,
        points_track: &[4, 9, 14],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Blue, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Green, height: 2, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Blue, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 17,
        name: "Warthog",
        cubes: 3,
        points_track: &[4, 8, 13],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Red, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Green, height: 2, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 18,
        name: "Koala",
        cubes: 4,
        points_track: &[3, 6, 10, 15],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Green, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Green, height: 2, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 19,
        name: "Wolf",
        cubes: 3,
        points_track: &[4, 10, 16],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Green, height: 3, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 20,
        name: "Kookaburra",
        cubes: 3,
        points_track: &[5, 11, 18],
        pattern: &[
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Blue, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Green, height: 3, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(-1, 0), color: TokenColor::Blue, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 21,
        name: "Penguin",
        cubes: 3,
        points_track: &[4, 10, 16],
        pattern: &[
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Blue, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Grey, height: 1, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(-1, 0), color: TokenColor::Blue, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 22,
        name: "Bat",
        cubes: 4,
        points_track: &[3, 6, 10, 15],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Green, height: 3, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Grey, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 23,
        name: "Fennec Fox",
        cubes: 3,
        points_track: &[4, 9, 16],
        pattern: &[
            PatternHex { offset: AxialCoord::new(2, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Grey, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Grey, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 24,
        name: "Macaque",
        cubes: 2,
        points_track: &[5, 11],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Blue, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Grey, height: 2, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Blue, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 25,
        name: "Vulture",
        cubes: 2,
        points_track: &[5, 11],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Grey, height: 3, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 26,
        name: "Meerkat",
        cubes: 4,
        points_track: &[2, 5, 9, 14],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Grey, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 27,
        name: "Crow",
        cubes: 2,
        points_track: &[4, 9],
        pattern: &[
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Red, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(-1, 0), color: TokenColor::Red, height: 2, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 28,
        name: "Llama",
        cubes: 2,
        points_track: &[5, 12],
        pattern: &[
            PatternHex { offset: AxialCoord::new(2, 0), color: TokenColor::Grey, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 29,
        name: "Arctic Fox",
        cubes: 3,
        points_track: &[5, 10, 17],
        pattern: &[
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Green, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(-1, 0), color: TokenColor::Green, height: 2, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 30,
        name: "Raccoon",
        cubes: 2,
        points_track: &[6, 12],
        pattern: &[
            PatternHex { offset: AxialCoord::new(0, 1), color: TokenColor::Blue, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: true },
            PatternHex { offset: AxialCoord::new(-1, 1), color: TokenColor::Blue, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(-1, 0), color: TokenColor::Blue, height: 1, is_cube_dest: false },
        ],
    },
    AnimalCard {
        id: 31,
        name: "Ladybug",
        cubes: 5,
        points_track: &[2, 5, 8, 12, 17],
        pattern: &[
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Green, height: 1, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: true },
        ],
    },
    AnimalCard {
        id: 32,
        name: "Panther",
        cubes: 2,
        points_track: &[5, 11],
        pattern: &[
            PatternHex { offset: AxialCoord::new(2, 0), color: TokenColor::Green, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(1, 0), color: TokenColor::Green, height: 2, is_cube_dest: false },
            PatternHex { offset: AxialCoord::new(0, 0), color: TokenColor::Yellow, height: 1, is_cube_dest: true },
        ],
    },
];

pub fn get_card(id: u8) -> Option<&'static AnimalCard> {
    if id >= 1 && id <= 32 {
        Some(&BASE_CARDS[(id - 1) as usize])
    } else {
        None
    }
}
