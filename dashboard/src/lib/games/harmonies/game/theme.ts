// Everything that is "skin" rather than rules: names, colours, card art. A reskin of the game
// (other audience, other world) replaces this file and the art components, nothing else.

import type { CardDef, Color } from '../engine';

export interface TokenSkin {
  /** What a token of this colour is called on its own. */
  token: string;
  /** The landscape it builds. */
  landscape: string;
  top: string;
  side: string;
  edge: string;
  mark: string;
}

export const TOKENS: Record<Color, TokenSkin> = {
  Blue: {
    token: 'water',
    landscape: 'Water',
    top: '#2e86a8',
    side: '#1d5f7c',
    edge: '#174b63',
    mark: '#a9dcea'
  },
  Grey: {
    token: 'rock',
    landscape: 'Mountains',
    top: '#777b82',
    side: '#52565c',
    edge: '#3f4348',
    mark: '#cfd2d6'
  },
  Brown: {
    token: 'trunk',
    landscape: 'Trees',
    top: '#74392b',
    side: '#50241a',
    edge: '#3c1a12',
    mark: '#8f4c3b'
  },
  Green: {
    token: 'leaves',
    landscape: 'Trees',
    top: '#8aab37',
    side: '#5e7c22',
    edge: '#496318',
    mark: '#d3e58d'
  },
  Yellow: {
    token: 'field',
    landscape: 'Fields',
    top: '#f6b526',
    side: '#d08a12',
    edge: '#a9690a',
    mark: '#ffe59a'
  },
  Red: {
    token: 'building',
    landscape: 'Buildings',
    top: '#c8244f',
    side: '#941739',
    edge: '#73102b',
    mark: '#f58aa5'
  }
};

export const CUBE = {
  top: '#f7a655',
  left: '#de6f2b',
  right: '#b9541b',
  mark: '#8f3d10'
};

export const GAME = {
  title: 'Harmonies',
  tagline: 'Build landscapes. Welcome animals.',
  cube: 'animal cube',
  card: 'animal card',
  you: 'You',
  opponent: 'Rival'
};

export const RIVALS = [
  { name: 'Fern', color: '#b23a5c' },
  { name: 'Reed', color: '#3f7d5a' },
  { name: 'Briar', color: '#c98a1b' }
];

export function playerName(
  seat: number,
  numPlayers: number,
  human: number | null = 0,
  names?: (string | null | undefined)[] | null,
  game = GAME,
  rivals = RIVALS
): string {
  if (human !== null && human !== -1 && seat === human) return game.you;
  if (names && names[seat]) return names[seat]!;
  if (human === null || human === -1) {
    if (seat === 0) return 'Player 1';
    return rivals[seat - 1]?.name ?? `Player ${seat + 1}`;
  }
  if (numPlayers <= 2) return game.opponent;
  const h = human ?? 0;
  const rivalIndex = seat > h ? seat - 1 : seat;
  return rivals[rivalIndex]?.name ?? `Rival ${rivalIndex + 1}`;
}

export function playerColor(
  seat: number,
  numPlayers: number,
  human: number | null = 0,
  rivals = RIVALS
): string {
  if (human === null || human === -1) {
    if (seat === 0) return 'var(--teal, #1f6b75)';
    return rivals[seat - 1]?.color ?? '#b23a5c';
  }
  if (seat === human) return 'var(--teal, #1f6b75)';
  const rivalIndex = seat > human ? seat - 1 : seat;
  return rivals[rivalIndex]?.color ?? '#b23a5c';
}

/** The six scoring rows of the score pad, in the order of the official score sheet. */
export const SCORE_ROWS = [
  { key: 'trees', label: 'Trees', color: 'Green' },
  { key: 'mountains', label: 'Mountains', color: 'Grey' },
  { key: 'fields', label: 'Fields', color: 'Yellow' },
  { key: 'buildings', label: 'Buildings', color: 'Red' },
  { key: 'water', label: 'Water', color: 'Blue' },
  { key: 'cards', label: 'Animals', color: null }
] as const;

export type ScoreKey = (typeof SCORE_ROWS)[number]['key'];

// ---- Card art ----
// Pictures are built from an emoji on a painted scene until real illustrations exist.

const EMOJI: [RegExp, string][] = [
  [/fennec|fox/i, '🦊'],
  [/croc|allig|gator/i, '🐊'],
  [/bee/i, '🐝'],
  [/lizard|gecko|chameleon/i, '🦎'],
  [/hedgehog|echidna|porcupine/i, '🦔'],
  [/shrew|mouse/i, '🐭'],
  [/squirrel|chipmunk/i, '🐿️'],
  [/raccoon/i, '🦝'],
  [/bear/i, '🐻'],
  [/wolf|coyote/i, '🐺'],
  [/boar|pig|warthog/i, '🐗'],
  [/rabbit|bunny|hare/i, '🐇'],
  [/bat/i, '🦇'],
  [/eagle|vulture|hawk|falcon|condor/i, '🦅'],
  [/owl/i, '🦉'],
  [/parrot|macaw|toucan/i, '🦜'],
  [/peacock/i, '🦚'],
  [/flamingo/i, '🦩'],
  [/duck|mallard/i, '🦆'],
  [/swan|goose/i, '🦢'],
  [/penguin/i, '🐧'],
  [/kingfisher|kookaburra|bird|crow|raven|heron|stork/i, '🐦'],
  [/frog|toad/i, '🐸'],
  [/otter/i, '🦦'],
  [/beaver/i, '🦫'],
  [/fish|salmon|koi/i, '🐟'],
  [/stingray|manta/i, '🐠'],
  [/turtle|tortoise/i, '🐢'],
  [/snake|viper/i, '🐍'],
  [/llama|alpaca/i, '🦙'],
  [/goat|ibex|chamois/i, '🐐'],
  [/ram|sheep|mouflon/i, '🐏'],
  [/deer|stag|elk/i, '🦌'],
  [/monkey|macaque|baboon|ape/i, '🐒'],
  [/koala/i, '🐨'],
  [/panda/i, '🐼'],
  [/panther|leopard|jaguar/i, '🐆'],
  [/tiger/i, '🐅'],
  [/lion/i, '🦁'],
  [/lynx|cat/i, '🐈'],
  [/meerkat|marmot|mongoose|weasel|ferret|badger/i, '🦡'],
  [/ladybug|lady bug|beetle/i, '🐞'],
  [/butterfly/i, '🦋'],
  [/dragonfly|insect/i, '🪰'],
  [/snail/i, '🐌'],
  [/spider/i, '🕷️'],
  [/kangaroo/i, '🦘'],
  [/sloth/i, '🦥'],
  [/skunk/i, '🦨'],
  [/seal|sea lion/i, '🦭'],
  [/crab/i, '🦀']
];

const SKIES: Record<Color, [string, string]> = {
  Blue: ['#a9dfe6', '#e4f4e6'],
  Grey: ['#f2c98d', '#fbe9c8'],
  Brown: ['#e9c79a', '#f8e8c9'],
  Green: ['#cfe5a2', '#f5f2cb'],
  Yellow: ['#ffd27a', '#fff0c0'],
  Red: ['#f4b6ad', '#fde3cc']
};

export interface CardArt {
  emoji: string;
  sky: [string, string];
}

export function cardArt(card: CardDef): CardArt {
  const dest = card.pattern.find((p) => p.is_cube_dest) ?? card.pattern[0];
  const emoji = EMOJI.find(([pattern]) => pattern.test(card.name))?.[1] ?? '🐾';
  return { emoji, sky: SKIES[dest.color] };
}
