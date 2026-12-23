// "Learn to play": one continuous guided game. Each step is a coach card anchored to something
// on the table, and most steps ask the learner to do the thing being explained. What the pouch
// and the deck reveal is scripted, so every lesson lands on a board that shows it.
//
// Spaces are numbered down the columns of the Side A board:
//   column 0: 0-4, column 1: 5-8, column 2: 9-13, column 3: 14-17, column 4: 18-22.

import { Act, type Color } from '../engine';
import type { ScoreKey } from '../game/theme';
import type { PositionSpec, StackSpec } from './position';

export type ChapterId = 'goal' | 'tokens' | 'animals' | 'trees' | 'build' | 'flow' | 'end';

export const CHAPTERS: { id: ChapterId; title: string }[] = [
  { id: 'goal', title: 'The goal' },
  { id: 'tokens', title: 'Take and place tokens' },
  { id: 'animals', title: 'Animals' },
  { id: 'trees', title: 'Stacking: trees' },
  { id: 'build', title: 'Mountains and buildings' },
  { id: 'flow', title: 'Water and turn order' },
  { id: 'end', title: 'The end of the game' }
];

/** What the coach points at: a `data-coach` id, or a space of the learner's board. */
export type Anchor = string | { hex: number };

interface StepBase {
  chapter: ChapterId;
  title: string;
  /** `**bold**`; `{Yellow}`, `{Brown+Green}` or `{Blue+cube}` draw the tokens. */
  body: string;
  anchors?: Anchor[];
  /** Full table state; every chapter starts with one so chapters can be replayed. */
  position?: PositionSpec;
  /** Short line above the title, e.g. "A little later…". */
  intro?: string;
  /** Preferred side of the anchors for the coach card. */
  side?: 'left' | 'right' | 'above' | 'below';
  /** Show on the board where this kind of points comes from. */
  scoreFocus?: ScoreKey;
  /** After the action: what the card points at and its title while the praise is shown. */
  doneAnchors?: Anchor[];
  doneTitle?: string;
}

/** A step where the learner acts. */
interface ActStep {
  /** Shown when they click something else. */
  hint: string;
  /** Shown once they did it; without praise the tutorial moves on by itself. */
  praise?: string;
}

export type Step =
  | (StepBase & { kind: 'explain' })
  | (StepBase & ActStep & { kind: 'draft'; slot: number })
  | (StepBase &
      ActStep & {
        kind: 'place';
        tokens: { color: Color; hex: number }[];
        ordered?: boolean;
      })
  | (StepBase & ActStep & { kind: 'card'; slot: number })
  | (StepBase & ActStep & { kind: 'cube'; spot: number; hex: number })
  | (StepBase & ActStep & { kind: 'end' })
  | (StepBase & { kind: 'rival'; actions: number[] })
  | (StepBase & { kind: 'finish' });

// ---- The scripted game ----

const cube = (...layers: Color[]): StackSpec => ({ layers, cube: true });

const MARKET_1 = ['Ladybug', 'Fennec Fox', 'Alligator', 'Bee', 'Peacock'];
const MARKET_2 = ['Squirrel', 'Meerkat', 'Alligator', 'Bee', 'Peacock'];
const MARKET_3 = ['Frog', 'Meerkat', 'Alligator', 'Bee', 'Peacock'];

const DEPOTS_1: Color[][] = [
  ['Yellow', 'Yellow', 'Green'],
  ['Blue', 'Grey', 'Brown'],
  ['Red', 'Blue', 'Blue'],
  ['Grey', 'Grey', 'Yellow'],
  ['Brown', 'Green', 'Red']
];

const OPENING: PositionSpec = {
  depots: DEPOTS_1,
  market: MARKET_1,
  me: {},
  rival: {},
  myCards: [],
  rivalCards: [],
  round: 1
};

const ME_2: Record<number, StackSpec> = {
  6: cube('Yellow'),
  7: cube('Yellow'),
  11: ['Green']
};
const RIVAL_2: Record<number, StackSpec> = {
  11: cube('Grey'),
  16: ['Grey'],
  21: ['Yellow']
};

const ME_3: Record<number, StackSpec> = {
  ...ME_2,
  15: ['Brown', 'Brown', 'Green']
};
const RIVAL_3: Record<number, StackSpec> = {
  ...RIVAL_2,
  16: cube('Grey'),
  6: ['Yellow'],
  7: ['Yellow'],
  12: ['Grey']
};

const ME_4: Record<number, StackSpec> = {
  ...ME_3,
  16: ['Grey'],
  12: ['Grey', 'Red']
};
const RIVAL_4: Record<number, StackSpec> = {
  ...RIVAL_3,
  5: ['Red'],
  0: ['Blue'],
  1: ['Blue']
};

const ME_5: Record<number, StackSpec> = {
  ...ME_4,
  10: cube('Blue'),
  9: ['Blue'],
  17: ['Grey']
};

export const STEPS: Step[] = [
  // ---------- The goal ----------
  {
    chapter: 'goal',
    kind: 'explain',
    position: OPENING,
    title: 'Welcome to Harmonies',
    body: 'This is your board. You will cover it with a landscape of wooden tokens, and animals will come to live in it.\n\nLandscapes and animals both score points. The fastest way to learn is to play, so let’s play a few turns together.',
    anchors: ['my-board'],
    side: 'left'
  },
  {
    chapter: 'goal',
    kind: 'explain',
    title: 'The central board',
    body: 'Each of these 5 spaces holds 3 tokens drawn from the pouch.\n\nOn your turn you take **all 3 tokens of one space** and place them on your board. That is the one thing you must do every turn.',
    anchors: ['central']
  },

  // ---------- Take and place tokens ----------
  {
    chapter: 'tokens',
    kind: 'draft',
    position: OPENING,
    slot: 0,
    title: 'Take three tokens',
    body: 'Take the space with two fields {Yellow}{Yellow} and one tree top {Green}.',
    hint: 'Click the glowing space at the top of the central board.',
    anchors: ['depot-0']
  },
  {
    chapter: 'tokens',
    kind: 'place',
    tokens: [
      { color: 'Yellow', hex: 6 },
      { color: 'Yellow', hex: 7 },
      { color: 'Green', hex: 11 }
    ],
    title: 'Place them on your board',
    body: 'The tokens are in your hand, on the left of your board. A token can always go on an **empty space**.\n\nPut the two {Yellow} on the glowing spaces, then the {Green} beside them.',
    hint: 'Click a glowing space on your board. You can pick another token from your hand first.',
    doneTitle: 'Your first points',
    praise:
      'Two or more {Yellow} that touch make a **field**: 5 points. A {Green} on its own is a small **tree**: 1 point.\n\nThe score sheet is always up to date. Point at a row to see on your board where its points come from.',
    doneAnchors: ['score']
  },

  // ---------- Animals ----------
  {
    chapter: 'animals',
    kind: 'explain',
    position: {
      ...OPENING,
      depots: [[], ...DEPOTS_1.slice(1)],
      me: { 6: ['Yellow'], 7: ['Yellow'], 11: ['Green'] },
      tokensDrafted: true
    },
    title: 'Animal cards',
    body: 'Every card shows a **habitat** at the bottom: a small pattern of tokens. Build that pattern anywhere on your board, turned any way you like, and an animal moves in.\n\nThe numbers down the side are the points the card can earn.',
    anchors: ['market'],
    side: 'below'
  },
  {
    chapter: 'animals',
    kind: 'card',
    slot: 0,
    title: 'Take the Ladybug',
    body: 'The ladybug lives on a {Yellow} next to a {Green}. You have just built exactly that!\n\nOnce per turn you may take one animal card. Take the **Ladybug**.',
    hint: 'Click the Ladybug, the first card of the row.',
    anchors: ['market-0'],
    side: 'below'
  },
  {
    chapter: 'animals',
    kind: 'explain',
    title: 'Cubes are animals',
    body: 'The card now sits beside your board, loaded with **animal cubes**.\n\nEach cube you move onto your board uncovers a number, from the bottom up. The card is worth the highest number uncovered: 2, then 5, 8, 12 and finally 17.',
    anchors: ['my-card-0']
  },
  {
    chapter: 'animals',
    kind: 'cube',
    spot: 0,
    hex: 6,
    title: 'Welcome a ladybug',
    body: 'The pattern shows the cube on the {Yellow}: that is where the animal goes.\n\nClick your glowing **Ladybug** card, then the glowing field.',
    hint: 'Click the Ladybug card beside your board, then the glowing field.',
    side: 'below'
  },
  {
    chapter: 'animals',
    kind: 'cube',
    spot: 0,
    hex: 7,
    title: 'And another one',
    body: 'One token can be part of several habitats. The same {Green} also completes the pattern with your other {Yellow}.\n\nPlace a second cube: card, then field.',
    hint: 'Click the Ladybug card, then the other field.',
    side: 'below',
    doneTitle: 'Two ladybugs',
    praise:
      'Your card is now worth 5 points.\n\nCubes stay where they are for the rest of the game, and **nothing can be stacked on a space that holds a cube**.',
    doneAnchors: ['my-card-0']
  },
  {
    chapter: 'animals',
    kind: 'end',
    title: 'End your turn',
    body: 'All three tokens are placed, so your turn can end. The empty space of the central board and the card row are then refilled.',
    hint: 'Click End turn, at the bottom right.',
    anchors: ['end-turn'],
    side: 'above'
  },
  {
    chapter: 'animals',
    kind: 'rival',
    // Takes grey, grey, yellow; builds the Fennec Fox's line of three and settles one.
    actions: [
      Act.draft(3),
      Act.place(0, 11),
      Act.place(1, 16),
      Act.place(2, 21),
      Act.card(1),
      Act.cube(0, 11),
      Act.end
    ],
    title: 'Your rival’s turn',
    body: 'Your rival plays the same way on a board of their own. You never touch each other’s boards: you only compete for the tokens and the cards in the middle.',
    anchors: ['rival'],
    side: 'left'
  },

  // ---------- Trees ----------
  {
    chapter: 'trees',
    kind: 'explain',
    position: {
      depots: [
        ['Brown', 'Brown', 'Green'],
        DEPOTS_1[1],
        DEPOTS_1[2],
        ['Yellow', 'Yellow', 'Grey'],
        DEPOTS_1[4]
      ],
      market: MARKET_2,
      me: ME_2,
      rival: RIVAL_2,
      myCards: [{ name: 'Ladybug', placed: 2 }],
      rivalCards: [{ name: 'Fennec Fox', placed: 1 }],
      round: 2
    },
    title: 'Landscapes grow upwards',
    body: 'Some tokens can be **stacked** on others, up to 3 high. Tall stacks earn far more points than flat ones, and they save space: your board only has 23 spaces.',
    anchors: ['my-board'],
    side: 'left'
  },
  {
    chapter: 'trees',
    kind: 'draft',
    slot: 0,
    title: 'Wood for a tree',
    body: 'Take {Brown}{Brown}{Green}: everything you need for a tall tree.',
    hint: 'Click the glowing space at the top of the central board.',
    anchors: ['depot-0']
  },
  {
    chapter: 'trees',
    kind: 'place',
    ordered: true,
    tokens: [
      { color: 'Brown', hex: 15 },
      { color: 'Brown', hex: 15 },
      { color: 'Green', hex: 15 }
    ],
    title: 'Grow a tree',
    body: 'A tree is {Green} on top of one or two {Brown} trunks. Stack all three tokens on the glowing space: trunk, trunk, tree top.',
    hint: 'Click the glowing space three times: trunk, trunk, then the tree top.',
    doneTitle: 'A tall tree',
    praise:
      'Trees score by height: {Green} 1 point, {Brown+Green} 3 points, {Brown+Brown+Green} **7 points**.\n\nTrunks without a tree top score nothing, so finish your trees.',
    doneAnchors: [{ hex: 15 }],
    scoreFocus: 'trees'
  },
  {
    chapter: 'trees',
    kind: 'end',
    title: 'End your turn',
    body: 'Nothing else to do this turn.',
    hint: 'Click End turn, at the bottom right.',
    anchors: ['end-turn'],
    side: 'above'
  },
  {
    chapter: 'trees',
    kind: 'rival',
    // Yellow, yellow, grey: a field, a mountain, and a second fox.
    actions: [
      Act.draft(3),
      Act.place(0, 6),
      Act.place(1, 7),
      Act.place(2, 12),
      Act.cube(0, 16),
      Act.end
    ],
    title: 'Your rival’s turn',
    body: 'Your rival welcomes a second fennec fox. Keep an eye on what they collect: you may want to take a card or a token before they do.',
    anchors: ['rival'],
    side: 'left'
  },

  // ---------- Mountains and buildings ----------
  {
    chapter: 'build',
    kind: 'draft',
    position: {
      depots: [
        ['Green', 'Yellow', 'Blue'],
        ['Grey', 'Grey', 'Red'],
        DEPOTS_1[2],
        ['Brown', 'Yellow', 'Green'],
        DEPOTS_1[4]
      ],
      market: MARKET_2,
      me: ME_3,
      rival: RIVAL_3,
      myCards: [{ name: 'Ladybug', placed: 2 }],
      rivalCards: [{ name: 'Fennec Fox', placed: 2 }],
      round: 3
    },
    slot: 1,
    title: 'Rock and bricks',
    body: 'Now for the other two stacks. Take {Grey}{Grey}{Red}.',
    hint: 'Click the glowing space of the central board.',
    anchors: ['depot-1']
  },
  {
    chapter: 'build',
    kind: 'place',
    ordered: true,
    tokens: [
      { color: 'Grey', hex: 16 },
      { color: 'Grey', hex: 12 },
      { color: 'Red', hex: 12 }
    ],
    title: 'A mountain and a building',
    body: 'Put one {Grey} on each glowing space. Then place the {Red} **on top of** the second one: a {Red} standing on a {Grey}, a {Brown} or another {Red} is a **building**.',
    hint: 'Click the glowing space. The red token goes on top of the second grey one.',
    doneTitle: 'Your first building',
    praise:
      'A building scores **5 points** if the spaces around it show at least **3 different colours**. This one sees {Yellow}, {Green} and {Grey}.',
    doneAnchors: [{ hex: 12 }],
    scoreFocus: 'buildings'
  },
  {
    chapter: 'build',
    kind: 'explain',
    title: 'A lonely mountain',
    body: '{Grey} tokens are mountains. Like trees they score by height: 1, 3 or 7 points.\n\nBut a mountain only scores if it **touches another mountain**. This one stands alone, so for now it is worth 0. We will fix that next turn.',
    anchors: [{ hex: 16 }],
    scoreFocus: 'mountains'
  },
  {
    chapter: 'build',
    kind: 'end',
    title: 'End your turn',
    body: 'On to the last kind of token.',
    hint: 'Click End turn, at the bottom right.',
    anchors: ['end-turn'],
    side: 'above'
  },
  {
    chapter: 'build',
    kind: 'rival',
    actions: [Act.draft(2), Act.place(0, 5), Act.place(1, 0), Act.place(2, 1), Act.end],
    title: 'Your rival’s turn',
    body: 'Your rival starts a river.',
    anchors: ['rival'],
    side: 'left'
  },

  // ---------- Water and turn order ----------
  {
    chapter: 'flow',
    kind: 'explain',
    position: {
      depots: [
        ['Blue', 'Blue', 'Grey'],
        ['Yellow', 'Green', 'Brown'],
        ['Grey', 'Red', 'Yellow'],
        ['Brown', 'Yellow', 'Green'],
        DEPOTS_1[4]
      ],
      market: MARKET_3,
      me: ME_4,
      rival: RIVAL_4,
      myCards: [{ name: 'Ladybug', placed: 2 }],
      rivalCards: [{ name: 'Fennec Fox', placed: 2 }],
      round: 4
    },
    title: 'In any order',
    body: 'A turn is made of three things, done **in any order**:\n\n• take and place 3 tokens (always)\n• take 1 animal card (if you want)\n• place animal cubes (as many as you can)\n\nSo you can take an animal first, then build its home.',
    anchors: ['market'],
    side: 'below'
  },
  {
    chapter: 'flow',
    kind: 'card',
    slot: 0,
    title: 'Take the Frog',
    body: 'The frog lives on {Blue} water next to a small tree {Green}. You have the tree already. Take the **Frog** before your tokens.',
    hint: 'Click the Frog, the first card of the row.',
    anchors: ['market-0'],
    side: 'below'
  },
  {
    chapter: 'flow',
    kind: 'draft',
    slot: 0,
    title: 'Now the water',
    body: 'Take {Blue}{Blue}{Grey}.',
    hint: 'Click the glowing space at the top of the central board.',
    anchors: ['depot-0']
  },
  {
    chapter: 'flow',
    kind: 'place',
    tokens: [
      { color: 'Blue', hex: 10 },
      { color: 'Blue', hex: 9 },
      { color: 'Grey', hex: 17 }
    ],
    title: 'A river and a mountain range',
    body: '{Blue} and {Yellow} always lie flat: nothing goes on top of them.\n\nPlace the two {Blue} in a row starting beside your small tree, and the {Grey} next to your lonely mountain.',
    hint: 'Click a glowing space. Pick the other token in your hand to see where it goes.',
    doneTitle: 'Everything scores',
    praise:
      'Your two mountains touch, so both score now.\n\nAnd {Blue} tokens in a row form a **river**. Only your longest river counts: 2 tokens score 2 points, then 5, 8, 11 and 15 for six, plus 4 for each one more.',
    doneAnchors: ['score'],
    scoreFocus: 'water'
  },
  {
    chapter: 'flow',
    kind: 'cube',
    spot: 1,
    hex: 10,
    title: 'The frog moves in',
    body: 'Your new water touches the small tree: the frog’s habitat is ready. Click the **Frog** card, then the glowing water.',
    hint: 'Click the Frog card beside your board, then the glowing water.',
    side: 'below',
    doneTitle: 'Two cards on the go',
    praise:
      'You can hold up to **4 animal cards** at a time. When the last cube leaves a card, the card is finished and frees its spot.\n\nA card that never loses a cube scores nothing, but costs nothing either.',
    doneAnchors: ['my-cards']
  },

  // ---------- The end ----------
  {
    chapter: 'end',
    kind: 'explain',
    position: {
      depots: [
        [],
        ['Yellow', 'Green', 'Brown'],
        ['Grey', 'Red', 'Yellow'],
        ['Brown', 'Yellow', 'Green'],
        DEPOTS_1[4]
      ],
      market: [null, ...MARKET_3.slice(1)],
      me: ME_5,
      rival: RIVAL_4,
      myCards: [
        { name: 'Ladybug', placed: 2 },
        { name: 'Frog', placed: 1 }
      ],
      rivalCards: [{ name: 'Fennec Fox', placed: 2 }],
      round: 4,
      tokensDrafted: true,
      cardTaken: true
    },
    title: 'When does it end?',
    body: 'The game ends when a player finishes a turn with **2 or fewer empty spaces** on their board, or when the pouch runs out of tokens.\n\nThe round is always completed, so everyone plays the same number of turns.',
    anchors: ['my-board'],
    side: 'left'
  },
  {
    chapter: 'end',
    kind: 'explain',
    title: 'Counting up',
    body: 'Then everything is added up: trees, mountains, fields, buildings, your longest river and your animals.\n\nThe most points wins. On a tie, the player who placed more animal cubes wins.',
    anchors: ['score'],
    side: 'left'
  },
  {
    chapter: 'end',
    kind: 'finish',
    title: 'You know how to play!',
    body: 'Three tips for your first game:\n\n**Stack high.** Space runs out faster than you think.\n**Share tokens.** One tree can serve several animals.\n**Plan the cube.** It blocks its space for good.'
  }
];
