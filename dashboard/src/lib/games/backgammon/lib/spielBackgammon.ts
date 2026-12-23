/**
 * The parts of OpenSpiel's backgammon (open_spiel/games/backgammon/backgammon.cc, default parameters) that
 * the arena referee shows a bot: observation string, action ids and action names. Checked against pyspiel in
 * spielBackgammon.test.ts, so quirks are kept on purpose.
 *
 * X (seat 0) moves from point 0 towards 23, O (seat 1) from 23 towards 0.
 */

export const X = 0;
export const O = 1;
export const CHANCE = -1;
export const BAR = 100;
export const PASS = -1;

/** `from` is 0..23, BAR or PASS; `die` is -1 for a pass. */
export type CheckerMove = { from: number; die: number };

export const CHANCE_DICE: readonly (readonly [number, number])[] = [
  [1, 2], [2, 1], [1, 3], [3, 1], [1, 4], [4, 1], [1, 5], [5, 1], [1, 6], [6, 1], [2, 3], [3, 2],
  [2, 4], [4, 2], [2, 5], [5, 2], [2, 6], [6, 2], [3, 4], [4, 3], [3, 5], [5, 3], [3, 6], [6, 3],
  [4, 5], [5, 4], [4, 6], [6, 4], [5, 6], [6, 5], [1, 1], [2, 2], [3, 3], [4, 4], [5, 5], [6, 6]
]; // prettier-ignore

const OFF = 101;
const CHECKERS = 15;
const MAX_TURNS = 500;

export class SpielBackgammon {
  points: [number[], number[]] = [Array(24).fill(0), Array(24).fill(0)];
  bar = [0, 0];
  off = [0, 0];
  /** Seat to move, or CHANCE. */
  player = CHANCE;
  previousPlayer = CHANCE;
  /** -1 until the opening roll. */
  turns = -1;
  extraTurn = false;
  /** Sorted low to high; a used die is stored as value + 6. */
  dice: number[] = [];
  history: number[] = [];

  constructor() {
    for (const [point, count] of [
      [0, 2],
      [11, 5],
      [16, 3],
      [18, 5]
    ]) {
      this.points[X][point] = count;
      this.points[O][23 - point] = count;
    }
  }

  clone(): SpielBackgammon {
    const copy = new SpielBackgammon();
    copy.points = [this.points[X].slice(), this.points[O].slice()];
    copy.bar = this.bar.slice();
    copy.off = this.off.slice();
    copy.player = this.player;
    copy.previousPlayer = this.previousPlayer;
    copy.turns = this.turns;
    copy.extraTurn = this.extraTurn;
    copy.dice = this.dice.slice();
    copy.history = this.history.slice();
    return copy;
  }

  isTerminal(): boolean {
    return this.turns > MAX_TURNS || this.off[X] === CHECKERS || this.off[O] === CHECKERS;
  }

  apply(action: number): void {
    this.history.push(action);
    if (this.player === CHANCE) {
      const [a, b] = CHANCE_DICE[action];
      this.dice = a < b ? [a, b] : [b, a];
      if (this.turns === -1) {
        this.player = action % 2 === 0 ? X : O;
        this.turns = 0;
      } else {
        this.player = 1 - this.previousPlayer;
      }
      return;
    }

    for (const move of this.decode(action)) this.move(move);
    if (!this.extraTurn) this.turns++;
    this.previousPlayer = this.player;

    // A double grants a second action only if this one used both dice.
    if (!this.extraTurn && this.dice[0] === this.dice[1] && this.dice[0] > 6) {
      this.dice = this.dice.map((die) => die - 6);
      this.extraTurn = true;
    } else {
      this.player = CHANCE;
      this.dice = [];
      this.extraTurn = false;
    }
  }

  /** The two checker moves packed into an action id, for the dice now on the board. */
  decode(action: number): CheckerMove[] {
    const highFirst = action < 676;
    const code = highFirst ? action : action - 676;
    const [low, high] = this.dieValues();
    return [code % 26, Math.floor(code / 26)].map((digit, i) =>
      digit === 25
        ? { from: PASS, die: -1 }
        : { from: digit === 24 ? BAR : digit, die: (i === 0) === highFirst ? high : low }
    );
  }

  private encode(moves: CheckerMove[]): number {
    const digit = (move?: CheckerMove) =>
      !move || move.from === PASS ? 25 : move.from === BAR ? 24 : move.from;
    const highFirst = moves.length > 0 && moves[0].die === this.dieValues()[1];
    return digit(moves[1]) * 26 + digit(moves[0]) + (highFirst ? 0 : 676);
  }

  private dieValues(): [number, number] {
    const [a, b] = this.dice.map((die) => (die > 6 ? die - 6 : die));
    return a < b ? [a, b] : [b, a];
  }

  private destination(player: number, from: number, die: number): number {
    if (from === BAR) return player === X ? die - 1 : 24 - die;
    const to = player === X ? from + die : from - die;
    return to > 23 || to < 0 ? OFF : to;
  }

  private move({ from, die }: CheckerMove): void {
    if (from < 0) return;
    const player = this.player;
    if (from === BAR) this.bar[player]--;
    else this.points[player][from]--;
    const to = this.destination(player, from, die);
    const used = this.dice.indexOf(die);
    if (used >= 0) this.dice[used] += 6;
    if (to === OFF) {
      this.off[player]++;
      return;
    }
    this.points[player][to]++;
    const opponent = 1 - player;
    if (this.points[opponent][to] === 1) {
      this.points[opponent][to]--;
      this.bar[opponent]++;
    }
  }

  private checkerMoves(): CheckerMove[] {
    const player = this.player;
    const mine = this.points[player];
    const theirs = this.points[1 - player];
    const dice = [...new Set(this.dice.filter((die) => die >= 1 && die <= 6))];
    const moves: CheckerMove[] = [];

    if (this.bar[player] > 0) {
      for (const die of dice) {
        if (theirs[this.destination(player, BAR, die)] <= 1) moves.push({ from: BAR, die });
      }
    } else {
      const inHome = (point: number) => (player === X ? point >= 18 : point <= 5);
      const allHome = mine.every((count, point) => !count || inHome(point));
      // The home checker with the longest way to go.
      const furthest =
        player === X
          ? mine.findIndex((count, point) => count > 0 && point >= 18)
          : mine.findLastIndex((count, point) => count > 0 && point <= 5);
      for (let from = 0; from < 24; from++) {
        if (!mine[from]) continue;
        for (const die of dice) {
          const to = this.destination(player, from, die);
          if (to !== OFF) {
            if (theirs[to] <= 1) moves.push({ from, die });
          } else if (allHome) {
            const exact = player === X ? from + die === 24 : from - die === -1;
            if (exact || from === furthest) moves.push({ from, die });
          }
        }
      }
    }
    return moves.sort((a, b) => a.from * 6 + a.die - (b.from * 6 + b.die));
  }

  /** Sorted ids, as OpenSpiel returns them. Empty at chance and terminal nodes. */
  legalActions(): number[] {
    if (this.player === CHANCE || this.isTerminal()) return [];
    const sequences: CheckerMove[][] = [];
    let longest = 0;
    const visit = (state: SpielBackgammon, played: CheckerMove[]) => {
      const next = played.length < 2 ? state.checkerMoves() : [];
      if (!next.length) {
        sequences.push(played);
        longest = Math.max(longest, played.length);
        return;
      }
      for (const move of next) {
        const after = state.clone();
        after.move(move);
        visit(after, [...played, move]);
      }
    };
    visit(this, []);

    if (longest === 0) return [this.encode([])];
    let usable = sequences.filter((moves) => moves.length === longest);
    if (longest === 1) {
      // Only one die can be played: it has to be the larger one if that is possible.
      const die = Math.max(...usable.map((moves) => moves[0].die));
      usable = usable.filter((moves) => moves[0].die === die);
    }
    return usable.map((moves) => this.encode(moves)).sort((a, b) => a - b);
  }

  /** ActionToString: points are numbered from the mover's side, 24 down to Off. */
  actionName(action: number): string {
    const player = this.player;
    const [first, second] = this.decode(action).map((move) => {
      const start = move.from === BAR ? 25 : player === O ? move.from + 1 : 24 - move.from;
      let end = move.die;
      let hit = false;
      if (end !== PASS) {
        end = start - move.die;
        if (end <= 0) end = -2;
        else hit = this.points[1 - player][player === O ? end - 1 : 24 - end] === 1;
      }
      return { start, end, hit, pass: move.die === -1 };
    });
    const at = (point: number) =>
      point === 25 ? 'Bar' : point === -2 ? 'Off' : point === PASS ? 'Pass' : String(point);
    const star = (hit: boolean) => (hit ? '*' : '');
    const doubleHit = first.hit && second.hit && first.end === second.end;

    if (first.start === second.start && first.end === second.end) {
      if (second.pass) return 'Pass';
      return `${action} - ${at(first.start)}/${at(first.end)}${star(first.hit)}(2)`;
    }
    const swap =
      (first.start < second.start ||
        (first.start === second.start && first.end < second.end) ||
        first.pass) &&
      !second.pass;
    const [a, b] = swap ? [second, first] : [first, second];
    if (a.end === b.start) {
      return `${action} - ${at(a.start)}/${at(a.end)}${star(a.hit)}/${at(b.end)}${star(b.hit)}`;
    }
    const tail = b.pass ? at(b.end) : `${at(b.start)}/${at(b.end)}`;
    // As upstream: a second hit on the same point is not starred, for whichever move is printed last.
    return `${action} - ${at(a.start)}/${at(a.end)}${star(a.hit)} ${tail}${star(b.hit && !doubleHit)}`;
  }

  /** ObservationString, which is also the referee's info state for this game. */
  toString(): string {
    const rows = [
      '+------|------+',
      ...Array(5).fill('|......|......|'),
      '|      |      |',
      ...Array(5).fill('|......|......|'),
      '+------|------+'
    ].map((row: string) => row.split(''));

    for (let point = 0; point < 24; point++) {
      const owner = this.points[X][point] > 0 ? X : O;
      const count = this.points[owner][point];
      if (!count) continue;
      const bottom = point < 12;
      const start = bottom ? 11 : 1;
      const step = bottom ? -1 : 1;
      const column = bottom
        ? point >= 6
          ? 12 - point
          : 13 - point
        : point < 18
          ? point - 11
          : point - 10;
      for (let i = 0; i < Math.min(5, count); i++) {
        rows[start + i * step][column] = owner === X ? 'x' : 'o';
      }
      if (count >= 10) {
        // Two digits, reading downwards.
        rows[bottom ? start + step : start][column] = '1';
        rows[bottom ? start : start + step][column] = String(count % 10);
      } else if (count > 5) {
        rows[start][column] = String(count);
      }
    }

    const turn = this.player === X ? 'x' : this.player === O ? 'o' : '*';
    const dice = this.dice.map((die) => (die > 6 ? `${die - 6}u` : String(die))).join('');
    const bar = 'x'.repeat(this.bar[X]) + 'o'.repeat(this.bar[O]);
    return (
      rows.map((row) => row.join('')).join('\n') +
      `\nTurn: ${turn}\nPrevious player: ${this.previousPlayer}\nExtra turn: ${this.extraTurn ? 1 : 0}` +
      `\nDice: ${dice}\nBar:${bar ? ' ' : ''}${bar}\nScores, X: ${this.off[X]}, O: ${this.off[O]}\n`
    );
  }
}
