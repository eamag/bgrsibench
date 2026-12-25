// BoardGameGeek page for each game with public results, keyed by results game id.
// Add an entry when a new game with a real-world counterpart appears in the results.
export const bggLinks: Record<string, string> = {
  amazons8: 'https://boardgamegeek.com/boardgame/2125/amazons',
  backgammon: 'https://boardgamegeek.com/boardgame/2397/backgammon',
  breakthrough5: 'https://boardgamegeek.com/boardgame/3825/breakthrough',
  chess: 'https://boardgamegeek.com/boardgame/171/chess',
  clobber88: 'https://boardgamegeek.com/boardgame/23864/clobber',
  ewn: 'https://boardgamegeek.com/boardgame/18699/einstein-wurfelt-nicht',
  gin_rummy: 'https://boardgamegeek.com/boardgame/25574/gin-rummy',
  havannah6: 'https://boardgamegeek.com/boardgame/2759/havannah',
  os_cantstop: 'https://boardgamegeek.com/boardgame/41/cant-stop',
  poker: 'https://boardgamegeek.com/boardgame/1115/poker',
  rs_dune_imperium: 'https://boardgamegeek.com/boardgame/316554/dune-imperium',
  rs_dune_native: 'https://boardgamegeek.com/boardgame/316554/dune-imperium',
  rs_harmonies: 'https://boardgamegeek.com/boardgame/414317/harmonies',
  rs_lotr_duel:
    'https://boardgamegeek.com/boardgame/421006/the-lord-of-the-rings-duel-for-middle-earth',
  tag_cantstop: 'https://boardgamegeek.com/boardgame/41/cant-stop',
  tag_coltexpress: 'https://boardgamegeek.com/boardgame/158899/colt-express',
  tag_diamant: 'https://boardgamegeek.com/boardgame/15512/diamant',
  tag_dominion: 'https://boardgamegeek.com/boardgame/36218/dominion',
  tag_loveletter: 'https://boardgamegeek.com/boardgame/129622/love-letter',
  tag_monopolydeal: 'https://boardgamegeek.com/boardgame/40398/monopoly-deal-card-game',
  tag_pentegrammai: 'https://boardgamegeek.com/boardgame/1295/pente',
  tag_seasaltpaper: 'https://boardgamegeek.com/boardgame/367220/sea-salt-and-paper',
  tag_sushigo: 'https://boardgamegeek.com/boardgame/133473/sushi-go',
  tag_virus: 'https://boardgamegeek.com/boardgame/180020/virus'
};

export function bggFor(id: string): string | null {
  return bggLinks[id] ?? null;
}

// The original novel_games (nv_*) were invented for this benchmark, so they have no
// BoardGameGeek page of their own; each is a variant of a published game, and we link
// the parent instead. Keyed by game family — any size suffix (nv_dice_s/m/l) matches.
export const bggVariants: Record<string, { parent: string; url: string; note: string }> = {
  nv_bidding: {
    parent: "Liar's Dice",
    url: 'https://boardgamegeek.com/boardgame/45/liars-dice',
    note: 'Original benchmark game — hidden cards, escalating public bids on their total sum, and challenge showdowns.'
  },
  nv_dice: {
    parent: 'Pig',
    url: 'https://boardgamegeek.com/boardgame/161130/pig',
    note: 'Original benchmark game — push-your-luck dice: roll to build a turn total, bust on a 1, then bank or raid the opponent’s vault.'
  },
  nv_placement: {
    parent: 'Go',
    url: 'https://boardgamegeek.com/boardgame/188/go',
    note: 'Original benchmark game — alternating stone placement with komi, scored by connected groups, 2×2 control and line majorities.'
  },
  nv_race: {
    parent: 'Breakthrough',
    url: 'https://boardgamegeek.com/boardgame/3825/breakthrough',
    note: 'Original benchmark game — pawn race-and-capture: forward steps, diagonal captures, lateral slides; first to bank two runners wins.'
  }
};

export function variantFor(id: string): { parent: string; url: string; note: string } | null {
  for (const [family, variant] of Object.entries(bggVariants)) {
    if (id === family || id.startsWith(family + '_')) return variant;
  }
  return null;
}
