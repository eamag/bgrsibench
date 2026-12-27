<script lang="ts">
  import {
    ChessQueen,
    Dice5,
    Trees,
    Spade,
    Landmark,
    TrainFront,
    Shell,
    Grid2x2,
    Fish,
    Mountain,
    Dices,
    Swords,
    Crown,
    Diamond,
    Hexagon,
    Mail,
    Gem,
    Layers,
    Box,
    Banknote,
    Gavel,
    Puzzle,
    Flag,
    Dice1,
    Virus,
    ChessPawn,
    PiggyBank,
    Bomb,
    Circle,
    CircleDot
  } from '@lucide/svelte';
  let { id, small = false }: { id: string; small?: boolean } = $props();
  const games = {
    // --- Canonical 23 fast-only catalog ---
    // Rust (4)
    harmonies: [Mountain, '#2e7d52', '#e6f5ec'],
    dune: [Crown, '#96690c', '#f8f1da'],
    lotr_duel: [Swords, '#8c1f28', '#f9e9e9'],
    poker: [Spade, '#15803d', '#e6f7ec'],
    // OpenSpiel (12)
    cantstop: [Dice5, '#bd531c', '#fff0e6'],
    chess: [ChessQueen, '#1e293b', '#e2e8f0'],
    backgammon: [Dices, '#3d3b8f', '#e9eaf8'],
    amazons: [ChessQueen, '#6844e8', '#f0ebff'],
    clobber: [Grid2x2, '#117d77', '#dff7f0'],
    havannah: [Hexagon, '#0e7490', '#e0f4fa'],
    ewn: [Box, '#5a6b2f', '#eff4e3'],
    gin_rummy: [Diamond, '#a83240', '#f9e9eb'],
    breakthrough: [ChessPawn, '#3f4656', '#e8ebf0'],
    pentago: [Circle, '#7c3aed', '#f3eeff'],
    oware: [CircleDot, '#b45309', '#fef3e2'],
    pig: [PiggyBank, '#db2777', '#fce7f3'],
    // TAG (9)
    sushigo: [Fish, '#b62c64', '#feebf3'],
    seasaltpaper: [Shell, '#1569b2', '#e6f3fd'],
    coltexpress: [TrainFront, '#865538', '#f6eee7'],
    pentegrammai: [Landmark, '#6740c5', '#f2eeff'],
    diamant: [Gem, '#a21caf', '#f8e6fb'],
    dominion: [Layers, '#4b5563', '#eceef1'],
    loveletter: [Mail, '#d1335e', '#fcebf0'],
    virus: [Virus, '#c02630', '#fcebec'],
    explodingkittens: [Bomb, '#dc2626', '#fee2e2'],
    // --- Historical archived IDs ---
    amazons8: [ChessQueen, '#6844e8', '#f0ebff'],
    clobber88: [Grid2x2, '#117d77', '#dff7f0'],
    rs_harmonies: [Mountain, '#2e7d52', '#e6f5ec'],
    rs_harmonies2: [Trees, '#397636', '#e8f6df'],
    os_cantstop: [Dice5, '#bd531c', '#fff0e6'],
    tag_cantstop: [Dice5, '#bd531c', '#fff0e6'],
    tag_coltexpress: [TrainFront, '#865538', '#f6eee7'],
    tag_seasaltpaper: [Shell, '#1569b2', '#e6f3fd'],
    tag_sushigo: [Fish, '#b62c64', '#feebf3'],
    tag_pentegrammai: [Landmark, '#6740c5', '#f2eeff'],
    rs_lotr_duel: [Swords, '#8c1f28', '#f9e9e9'],
    rs_dune_imperium: [Crown, '#96690c', '#f8f1da'],
    rs_dune_native: [Crown, '#96690c', '#f8f1da'],
    havannah6: [Hexagon, '#0e7490', '#e0f4fa'],
    tag_loveletter: [Mail, '#d1335e', '#fcebf0'],
    tag_diamant: [Gem, '#a21caf', '#f8e6fb'],
    tag_dominion: [Layers, '#4b5563', '#eceef1'],
    tag_monopolydeal: [Banknote, '#1d7a3a', '#e7f6eb'],
    nv_bidding_m: [Gavel, '#713f12', '#f5ece1'],
    nv_placement_m: [Puzzle, '#6b4fa0', '#f0ebf9'],
    nv_race_m: [Flag, '#5b8c2a', '#f0f6e4'],
    nv_dice_m: [Dice1, '#1e3a8a', '#e4eaf8'],
    tag_virus: [Virus, '#c02630', '#fcebec'],
    breakthrough5: [ChessPawn, '#3f4656', '#e8ebf0']
  } as const;
  let [Icon, color, background] = $derived(games[id as keyof typeof games] ?? games.clobber88);
</script>

<span class:small style:--mark={color} style:--mark-tint={background}>
  {#if id === 'clobber88' || id === 'clobber'}
    <svg
      viewBox="0 0 20 20"
      width={small ? 16 : 22}
      height={small ? 16 : 22}
      fill="currentColor"
      aria-hidden="true"
    >
      <circle cx="5" cy="5" r="3.5" /><circle cx="15" cy="15" r="3.5" />
      <g fill="none" stroke="currentColor" stroke-width="2">
        <circle cx="15" cy="5" r="3" /><circle cx="5" cy="15" r="3" />
      </g>
    </svg>
  {:else}
    <Icon size={small ? 17 : 23} strokeWidth={2} />
  {/if}
</span>

<style>
  span {
    color: light-dark(var(--mark), color-mix(in srgb, var(--mark) 50%, white));
    background: light-dark(var(--mark-tint), color-mix(in srgb, var(--mark) 30%, #1a1a24));
    display: inline-grid;
    place-items: center;
    border-radius: 10px;
    width: 41px;
    height: 41px;
    flex-shrink: 0;
  }
  .small {
    background: none;
    width: 17px;
    height: 17px;
  }
</style>
