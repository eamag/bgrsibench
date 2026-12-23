use serde::{Deserialize, Serialize};

pub const ACTION_SPACE_SIZE: usize = 221;

/// Factored discrete action representation for Harmonies
#[derive(Clone, Copy, PartialEq, Eq, Debug, Serialize, Deserialize)]
pub enum Action {
    /// Draft the 3 tokens from central depot slot 0..4 (Action IDs: 0..=4)
    DraftTokens(u8),
    /// Place token currently in pending drafted slot (0..2) onto hex (0..29) (Action IDs: 5..=94)
    PlaceToken { slot: u8, hex: u8 },
    /// Draft animal card from market slot 0..4 (Action IDs: 95..=99)
    PickAnimalCard(u8),
    /// Place animal cube from active hand card slot 0..3 onto hex 0..29 (Action IDs: 100..=219)
    PlaceCube { card_slot: u8, hex: u8 },
    /// Conclude turn (Action ID: 220)
    EndTurn,
}

impl Action {
    #[inline]
    pub fn to_id(self) -> usize {
        match self {
            Action::DraftTokens(slot) => {
                debug_assert!(slot < 5);
                slot as usize
            }
            Action::PlaceToken { slot, hex } => {
                debug_assert!(slot < 3 && hex < 30);
                5 + (slot as usize * 30) + hex as usize
            }
            Action::PickAnimalCard(slot) => {
                debug_assert!(slot < 5);
                95 + slot as usize
            }
            Action::PlaceCube { card_slot, hex } => {
                debug_assert!(card_slot < 4 && hex < 30);
                100 + (card_slot as usize * 30) + hex as usize
            }
            Action::EndTurn => 220,
        }
    }

    #[inline]
    pub fn from_id(id: usize) -> Option<Self> {
        match id {
            0..=4 => Some(Action::DraftTokens(id as u8)),
            5..=94 => {
                let offset = id - 5;
                Some(Action::PlaceToken {
                    slot: (offset / 30) as u8,
                    hex: (offset % 30) as u8,
                })
            }
            95..=99 => Some(Action::PickAnimalCard((id - 95) as u8)),
            100..=219 => {
                let offset = id - 100;
                Some(Action::PlaceCube {
                    card_slot: (offset / 30) as u8,
                    hex: (offset % 30) as u8,
                })
            }
            220 => Some(Action::EndTurn),
            _ => None,
        }
    }
}

/// 256-bit bitmask representing legal actions in the discrete action space
#[derive(Clone, Copy, PartialEq, Eq, Default, Debug, Serialize, Deserialize)]
pub struct ActionMask(pub [u64; 4]);

impl ActionMask {
    #[inline(always)]
    pub fn new() -> Self {
        Self([0u64; 4])
    }

    #[inline(always)]
    pub fn is_empty(&self) -> bool {
        self.0[0] == 0 && self.0[1] == 0 && self.0[2] == 0 && self.0[3] == 0
    }

    #[inline(always)]
    pub fn set(&mut self, action_id: usize) {
        if action_id < ACTION_SPACE_SIZE {
            self.0[action_id / 64] |= 1u64 << (action_id % 64);
        }
    }

    #[inline(always)]
    pub fn clear(&mut self, action_id: usize) {
        if action_id < ACTION_SPACE_SIZE {
            self.0[action_id / 64] &= !(1u64 << (action_id % 64));
        }
    }

    #[inline(always)]
    pub fn is_set(&self, action_id: usize) -> bool {
        if action_id < ACTION_SPACE_SIZE {
            (self.0[action_id / 64] & (1u64 << (action_id % 64))) != 0
        } else {
            false
        }
    }

    #[inline(always)]
    pub fn count_ones(&self) -> u32 {
        self.0[0].count_ones() + self.0[1].count_ones() + self.0[2].count_ones() + self.0[3].count_ones()
    }

    pub fn to_vec(&self) -> Vec<usize> {
        let mut actions = Vec::with_capacity(self.count_ones() as usize);
        for id in 0..ACTION_SPACE_SIZE {
            if self.is_set(id) {
                actions.push(id);
            }
        }
        actions
    }
}
